"""Structural self-check after assignment. No model involved: same input, same output.

Reports what to look at. It holds no rule about what any paragraph should be.
"""
import re
from collections import defaultdict

from docx_facts import signature

LIST_LIKE = re.compile(r"^\s*(?:[•●▪–—*-]\s|\(?\d+[.)]\s|\(?[a-zA-Z][.)]\s|Step\s+\d+\s*:)")
NOT_A_LIST = "NO_LIST"
# A whole typed marker with the space or tab after it, and nothing else.
MARKER = re.compile(r"[ \t]*(?:[•●▪–—*-]|\(?\d+[.)]|\(?[a-zA-Z][.)]|Step[ ]\d+[ ]?:)[ \t]+")


def is_marker(text):
    return MARKER.fullmatch(text) is not None


def check(state, final):
    source = {p["n"]: p for p in state["placed_at_start"]}
    docx = {p["n"]: p for p in state["docx"]}
    template = {s["key"] for s in state["paragraph_styles"]}
    stripped = state.get("stripped", {})
    flagged = state.get("flags", {})
    issues = []

    def add(kind, n, detail=""):
        issues.append({"kind": kind, "n": n, "detail": detail, "flagged": str(n) in flagged})

    if len(final["paragraphs"]) != len(source):
        add("paragraph_count_changed", None, f'{len(source)} became {len(final["paragraphs"])}')

    groups = defaultdict(lambda: defaultdict(list))
    for p in final["paragraphs"]:
        n = p["n"]
        if p["style"] not in template:
            add("style_not_in_template", n, p["style"])
        if n in source:
            want = source[n]["text"]
            marker = stripped.get(str(n))
            automatic = (p.get("list_type") or NOT_A_LIST) != NOT_A_LIST
            # A removed marker is only fine while the paragraph still gets an automatic one.
            if marker and automatic and is_marker(marker) and want.startswith(marker) and want[len(marker):].strip():
                want = want[len(marker):]
            if p["text"] != want:
                add("text_changed", n)
        match = LIST_LIKE.match(p["text"])
        if match:
            auto = (p.get("list_type") or NOT_A_LIST) != NOT_A_LIST
            add("typed_marker_in_list_style" if auto else "typed_marker_left", n, match.group(0))
        if p.get("overridden"):
            add("local_override", n, p["style"])
        if n in docx:
            groups[signature(docx[n])][p["style"]].append(n)

    for sig, by_style in groups.items():
        if len(by_style) > 1:
            add("same_look_different_style", None, {"word_look": sig, "styles": dict(by_style)})

    if final.get("overflows"):
        add("overset", None, "the story overflows its frames")

    return {
        "issues": issues,
        "issue_count": len(issues),
        "pages": final.get("pages"),
        "style_sequence": [[p["n"], p["style"]] for p in final["paragraphs"]],
        "flagged": sorted(int(k) for k in flagged),
    }
