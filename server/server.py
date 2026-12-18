"""MCP server for one style-assignment run. stdio only.

Two ways to start it:
- run.py sets STYLE_AGENT_JOB (path to a JSON file): template, docx, out_dir. The agent never
  passes a path, so these tools cannot open anything else, such as an answer key.
- As a Claude Code plugin, without STYLE_AGENT_JOB. The agent passes the template, the Word file
  and a new output folder to start_run, and the run uses those until finish_run.
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

sys.path.insert(0, str(Path(__file__).parent))
import checks  # noqa: E402
import docx_facts  # noqa: E402
import indesign  # noqa: E402

FIXED_JOB = "STYLE_AGENT_JOB" in os.environ
JOB = json.loads(Path(os.environ["STYLE_AGENT_JOB"]).read_text(encoding="utf-8")) if FIXED_JOB else {}
OUT = Path(JOB["out_dir"]) if FIXED_JOB else None
USE_IMAGES = bool(JOB.get("allow_page_images", True))
STATE = {}

server = MCPServer("style-agent")


def log(event, **data):
    if OUT is None:
        return
    OUT.mkdir(parents=True, exist_ok=True)
    row = {"at": datetime.now().isoformat(timespec="seconds"), "event": event, **data}
    with (OUT / "log.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def doc_args():
    if "doc_id" not in STATE:
        raise ToolError("Call start_run first.")
    return {"doc_id": STATE["doc_id"], "doc_path": STATE["doc_path"], "story_id": STATE["story_id"]}


def snapshot_env():
    env = indesign.call("env")
    (OUT / "environment.json").write_text(json.dumps(env, ensure_ascii=False, indent=1), encoding="utf-8")
    return env


def _set_job(template, word, out_dir, page_images):
    """Plugin use: take the files from the agent, check them, and fix them for this run."""
    global OUT, USE_IMAGES
    if FIXED_JOB:
        if template or word or out_dir:
            raise ToolError("This run's files are already set. Call start_run without arguments.")
        return
    if not (template and word and out_dir):
        raise ToolError("Pass template (.indd or .idml), word (.docx) and out_dir (a folder that does not exist yet).")
    t, w, o = (Path(x).expanduser().resolve() for x in (template, word, out_dir))
    for path, kinds in ((t, (".indd", ".idml")), (w, (".docx",))):
        if not path.is_file() or path.suffix.lower() not in kinds:
            raise ToolError(f"Not a {' or '.join(kinds)} file: {path}")
    if o.exists():
        raise ToolError(f"The output folder already exists: {o}. Use a new folder for every run.")
    JOB.clear()
    JOB.update(template=str(t), docx=str(w), out_dir=str(o), doc=w.stem, allow_page_images=page_images)
    OUT, USE_IMAGES = o, page_images


@server.tool()
def start_run(template: str = "", word: str = "", out_dir: str = "", page_images: bool = True) -> dict:
    """Check the import settings, copy the template, place the Word file. Call once, first.
    In a run started by run.py, call it without arguments. Otherwise pass the InDesign template
    (.indd or .idml), the Word file (.docx) and a new output folder; page_images=false keeps
    page images out of the run. The template and the Word file are not changed."""
    if "doc_id" in STATE:
        raise ToolError("This run has already started.")
    _set_job(template, word, out_dir, page_images)
    OUT.mkdir(parents=True, exist_ok=True)
    env = snapshot_env()
    if env["remove_formatting"] is not False:
        log("stopped", reason="removeFormatting is not false")
        raise ToolError("Stopped: Word import has Remove Styles and Formatting turned on. Settings were not changed.")
    if not env["clash_use_existing"]:
        log("stopped", reason="style clash setting is not use existing")
        raise ToolError("Stopped: Word import does not give the InDesign definition precedence. Settings were not changed.")

    for bad, what in ((not env["character_clash_use_existing"], "Set Character Style Conflicts to Use InDesign Style Definition."),
                      (env["lists_to_text"], "Turn off Convert Bullets & Numbers to Text.")):
        if bad:
            log("stopped", reason=what)
            raise ToolError(f"Stopped: an InDesign setting gets in the way. {what} Settings were not changed.")
    found = docx_facts.unsupported(JOB["docx"])
    if found:
        log("stopped", reason="unsupported content", found=found)
        raise ToolError(f"Stopped: the Word file contains {', '.join(found)}, which this version does not handle.")

    run_doc = OUT / "run.indd"
    if run_doc.exists():
        raise ToolError("This output folder already holds a run.")
    indesign.call("convert", template=str(JOB["template"]), doc_path=str(run_doc))
    started = indesign.call("start", doc_path=str(run_doc), docx=str(JOB["docx"]))
    STATE.update(doc_path=str(run_doc), doc_id=started["doc_id"], story_id=started["story_id"],
                 paragraph_styles=started["paragraph_styles"], character_styles=started["character_styles"],
                 flags={}, stripped={})
    try:
        read = indesign.call("read", **doc_args())
        STATE["placed_at_start"] = read["paragraphs"]
        STATE["docx"] = docx_facts.read_docx(JOB["docx"])
        _require_same_text(read["paragraphs"], STATE["docx"])
    except Exception as e:
        # The run cannot continue, so do not leave the working copy open.
        log("stopped", reason=str(e))
        try:
            indesign.call("close", save=False, **doc_args())
        except Exception as close_error:
            log("close_failed", reason=str(close_error))
        finally:
            STATE.clear()
        raise
    log("started", paragraphs=len(read["paragraphs"]), docx_paragraphs=len(STATE["docx"]), pages=read["pages"])
    return {"paragraphs": len(read["paragraphs"]), "docx_paragraphs": len(STATE["docx"]),
            "pages": read["pages"], "indesign_version": env["version"],
            "template_paragraph_styles": started["paragraph_styles"],
            "template_character_styles": started["character_styles"]}


def _require_same_text(placed, word):
    if len(placed) != len(word):
        raise ToolError(f"Stopped: the paragraph counts differ ({len(word)} in Word, {len(placed)} in InDesign), "
                        "so the two files cannot be matched.")
    differs = [p["n"] for p, d in zip(placed, word) if not _same_text(p["text"], d["text"])]
    if differs:
        raise ToolError("Stopped: the text in InDesign differs from the Word file in paragraph "
                        f"{', '.join(map(str, differs[:20]))}.")


def _same_text(placed, word):
    """Equal, apart from straight quotes that InDesign's import turned into typographer's quotes."""
    if len(placed) != len(word):
        return False
    curly = {'"': "\u201c\u201d\u201e\u00ab\u00bb", "'": "\u2018\u2019\u201a\u2039\u203a"}
    return all(a == b or a in curly.get(b, "") for a, b in zip(placed, word))


PAGE_SIZE = 25


@server.tool()
def read_paragraphs(first: int = 1) -> dict:
    """Word facts and InDesign facts, joined by paragraph number, up to 25 paragraphs per call.
    Start at first=1 and call again with next_first until it is null."""
    current = indesign.call("read", **doc_args())
    docx = {p["n"]: p for p in STATE["docx"]}
    total = len(current["paragraphs"])
    out = []
    for p in current["paragraphs"][first - 1:first - 1 + PAGE_SIZE]:
        d = docx.get(p["n"], {})
        out.append({"n": p["n"], "text": p["text"], "style": p["style"], "runs": p["runs"],
                    "list_type": p["list_type"], "list_label": p["list_label"], "page": p["page"],
                    "word": {k: d.get(k) for k in ("word_style", "word_style_chain", "outline_level",
                                                   "alignment", "word_list", "runs")}})
    following = first + PAGE_SIZE
    return {"total": total, "next_first": following if following <= total else None, "paragraphs": out}


def _known(styles, key, kind):
    if key not in {s["key"] for s in styles}:
        raise ToolError(f"{kind} style is not in the template: {key}")


@server.tool()
def apply_paragraph_styles(items: list[dict]) -> dict:
    """Apply template paragraph styles. items: {"n": int, "style": key from the template list}."""
    for it in items:
        _known(STATE["paragraph_styles"], it["style"], "Paragraph")
    reply = indesign.call("apply_paragraph", items=items, **doc_args())
    log("apply_paragraph", items=items)
    return reply


@server.tool()
def apply_character_styles(items: list[dict]) -> dict:
    """Apply template character styles. items: {"n", "start", "length", "style"}. Offsets from read_paragraphs."""
    for it in items:
        _known(STATE["character_styles"], it["style"], "Character")
    reply = indesign.call("apply_character", items=items, **doc_args())
    log("apply_character", items=items)
    return reply


@server.tool()
def keep_local_emphasis(items: list[dict]) -> dict:
    """Keep bold or italic where the template has no character style for it. Flag the paragraph too.
    items: {"n", "start", "length", "emphasis": "Bold" | "Italic" | "Bold Italic"}."""
    reply = indesign.call("emphasis", items=items, **doc_args())
    log("emphasis", items=items)
    return reply


@server.tool()
def strip_list_marker(items: list[dict]) -> dict:
    """Remove a typed list marker from the start of a paragraph that now has automatic bullets or numbers.
    items: {"n", "marker"}. The marker is the exact text with the space or tab after it, such as "1.\\t".
    Do this after character styles, because it moves offsets."""
    if len({it["n"] for it in items}) != len(items):
        raise ToolError("Each paragraph can appear only once. Nothing was removed.")
    current = {p["n"]: p for p in indesign.call("read", **doc_args())["paragraphs"]}
    for it in items:
        p = current.get(it["n"])
        if p is None or not p["text"].startswith(it["marker"]):
            raise ToolError(f"Paragraph {it['n']} does not start with this marker. Nothing was removed.")
        if not checks.is_marker(it["marker"]):
            raise ToolError(f"Not a list marker in paragraph {it['n']}: {it['marker']!r}. Nothing was removed.")
        if (p["list_type"] or checks.NOT_A_LIST) == checks.NOT_A_LIST:
            raise ToolError(f"Paragraph {it['n']} has no automatic bullet or number. Nothing was removed.")
        if not p["text"][len(it["marker"]):].strip():
            raise ToolError(f"Paragraph {it['n']} would be empty. Nothing was removed.")
        if str(it["n"]) in STATE["stripped"]:
            raise ToolError(f"A marker was already removed from paragraph {it['n']}. Nothing was removed.")
    reply = indesign.call("strip", items=items, **doc_args())
    wanted = {it["n"]: it["marker"] for it in items}
    for row in reply["items"]:
        if row["removed"]:
            STATE["stripped"][str(row["n"])] = wanted[row["n"]]
    log("strip", items=items, result=reply["items"])
    return reply


@server.tool()
def flag_paragraphs(items: list[dict]) -> dict:
    """Mark paragraphs for human review. items: {"n", "reason"}."""
    reply = indesign.call("flag", items=items, **doc_args())
    for it in items:
        STATE["flags"][str(it["n"])] = it["reason"]
    log("flag", items=items)
    return reply


@server.tool()
def check_structure() -> dict:
    """Run the structural self-check. Same document, same result."""
    final = indesign.call("read", **doc_args())
    result = checks.check(STATE, final)
    log("check", issue_count=result["issue_count"], issues=result["issues"])
    return result


if USE_IMAGES:
    @server.tool()
    def render_pages(pages: list[int]) -> list:
        """Export the given pages as images and return them to look at."""
        if not USE_IMAGES:
            raise ToolError("Page images are turned off for this run.")
        doc_args()
        folder = OUT / "pages"
        folder.mkdir(exist_ok=True)
        reply = indesign.call("render", dpi=72, out_dir=folder.as_posix(), **doc_args())
        log("render", pages=pages, restored=reply["restored_pages"])
        return [Image(path=reply["files"][p - 1]) for p in pages if 0 < p <= len(reply["files"])]


@server.tool()
def finish_run(summary: str) -> dict:
    """Save, write the result and the report, and close the document. Call once, last."""
    final = indesign.call("read", **doc_args())
    check_result = checks.check(STATE, final)
    paragraphs = []
    for p in final["paragraphs"]:
        reason = STATE["flags"].get(str(p["n"]))
        runs = [{"text": r["text"], "char_style": r["char_style"],
                 "emphasis": _emphasis(r["font_style"])} for r in p["runs"]]
        paragraphs.append({"n": p["n"], "text": p["text"], "style": p["style"],
                           "flagged": reason is not None, "reason": reason or "", "char_runs": runs})
    result = {"doc": JOB.get("doc"), "tool": JOB.get("tool", "agent"), "paragraphs": paragraphs,
              "summary": summary, "check": check_result}
    indesign.call("close", save=True, **doc_args())
    # Last: run.py takes this file as proof that InDesign saved and closed the document.
    (OUT / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    log("finished", flagged=len(STATE["flags"]), issues=check_result["issue_count"])
    STATE.clear()
    reply = {"paragraphs": len(paragraphs), "flagged": sum(p["flagged"] for p in paragraphs),
             "issues_left": check_result["issue_count"]}
    if not FIXED_JOB:  # run.py writes these itself
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from run import write_review
        write_review(result, OUT / "review.txt")
        reply.update(document=str(OUT / "run.indd"), review_list=str(OUT / "review.txt"))
    return reply


def _emphasis(font_style):
    text = (font_style or "").lower()
    if "bold" in text and "italic" in text:
        return "bold italic"
    if "bold" in text:
        return "bold"
    if "italic" in text or "oblique" in text:
        return "italic"
    return None


if __name__ == "__main__":
    server.run("stdio")
