"""Run the agent on one Word file and one InDesign template.

  python run.py --template template.indd --word manuscript.docx --out runs/first

Starts Claude Code in an empty folder with only this server's tools. The agent works on a copy of
the template (OUT/run.indd). Your template and Word file are not changed.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TASK = ("Assign the template's styles to the placed Word file by following your instructions. "
        "Start with start_run and end with finish_run.")


def instructions():
    return re.sub(r"\A---.*?---\s*", "", (ROOT / "skills" / "assign-indesign-styles" / "SKILL.md").read_text(encoding="utf-8"), flags=re.S)


ISSUES = {
    "paragraph_count_changed": "The number of paragraphs changed",
    "text_changed": "The wording changed",
    "style_not_in_template": "Style is not from the template",
    "typed_marker_in_list_style": "Typed list marker left in a list style",
    "typed_marker_left": "Starts like a typed list marker",
    "local_override": "Has formatting that is not in its style",
    "same_look_different_style": "Paragraphs that looked the same in Word got different styles",
    "overset": "Text does not fit its frames",
}


def write_review(result, path):
    """The flagged paragraphs as a plain list for the person who checks the file."""
    flagged = [p for p in result["paragraphs"] if p["flagged"]]
    lines = [f"{len(result['paragraphs'])} paragraphs, {len(flagged)} flagged for review", ""]
    for p in flagged:
        lines += [f"{p['n']}. {p['text'][:80]}", f"   Style: {p['style']}", f"   Reason: {p['reason']}", ""]
    lines.append("Left by the structural check (some may be intended):")
    for i in result["check"]["issues"]:
        detail = i["detail"]
        if isinstance(detail, dict):
            detail = "; ".join(f"{style}: {', '.join(map(str, ns))}" for style, ns in detail["styles"].items())
        where = f"{i['n']}. " if i["n"] else ""
        lines.append(f"- {where}{ISSUES.get(i['kind'], i['kind'])}" + (f" ({detail.strip()})" if detail else ""))
    if not result["check"]["issues"]:
        lines.append("- Nothing")
    lines += ["", "Summary from the agent:", result["summary"], ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return len(flagged)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template", required=True, help="InDesign template, .indd or .idml")
    ap.add_argument("--word", required=True, help="Word file, .docx")
    ap.add_argument("--out", required=True, help="new folder for the result")
    ap.add_argument("--no-images", action="store_true", help="do not send page images to the model")
    ap.add_argument("--model", default="claude-sonnet-5-5")
    a = ap.parse_args()

    template, word, out = (Path(x).resolve() for x in (a.template, a.word, a.out))
    for path, kinds in ((template, (".indd", ".idml")), (word, (".docx",))):
        if not path.is_file() or path.suffix.lower() not in kinds:
            sys.exit(f"Not a {' or '.join(kinds)} file: {path}")
    if out.exists():
        sys.exit(f"The output folder already exists: {out}")
    claude = shutil.which("claude")
    if not claude:
        sys.exit("Claude Code was not found. Install it and sign in first.")

    out.mkdir(parents=True)
    incomplete = out / "INCOMPLETE.txt"
    incomplete.write_text("This run did not finish. Do not use run.indd from this folder.\n", encoding="utf-8")
    job, config, system = out / "job.json", out / "mcp.json", out / "instructions.md"
    job.write_text(json.dumps({"template": str(template), "docx": str(word), "out_dir": str(out),
                               "doc": word.stem, "allow_page_images": not a.no_images}), encoding="utf-8")
    config.write_text(json.dumps({"mcpServers": {"style-agent": {
        "command": sys.executable, "args": [str(ROOT / "server" / "server.py")],
        "env": {"STYLE_AGENT_JOB": str(job), "PYTHONIOENCODING": "utf-8"}}}}), encoding="utf-8")
    system.write_text(instructions(), encoding="utf-8")

    cmd = [claude, "-p", TASK, "--model", a.model, "--output-format", "stream-json", "--verbose",
           "--no-session-persistence", "--tools", "", "--setting-sources", "", "--strict-mcp-config",
           "--mcp-config", str(config), "--allowedTools", "mcp__style-agent", "--disable-slash-commands",
           "--system-prompt-file", str(system)]
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    print("Running. InDesign opens a copy of the template. Do not edit it until this finishes.")
    with tempfile.TemporaryDirectory(prefix="style_agent_") as empty:
        done = subprocess.run(cmd, cwd=empty, env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
    (out / "transcript.jsonl").write_text(done.stdout, encoding="utf-8")

    result_path = out / "result.json"
    rows = [json.loads(x) for x in done.stdout.splitlines() if x.startswith("{")]
    last = next((r for r in reversed(rows) if r.get("type") == "result"), {})
    if done.returncode or last.get("is_error") or not result_path.exists():
        sys.exit(f"The run did not finish.\n{last.get('result') or done.stderr or 'See transcript.jsonl.'}\n"
                 f"If InDesign still has {out / 'run.indd'} open, close it without saving. "
                 "Use a new output folder for the next run.")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    flagged = write_review(result, out / "review.txt")
    incomplete.unlink()
    print(f"{len(result['paragraphs'])} paragraphs, {flagged} flagged, "
          f"{result['check']['issue_count']} notes from the structural check")
    print(f"Document: {out / 'run.indd'}\nReview list: {out / 'review.txt'}")


if __name__ == "__main__":
    main()
