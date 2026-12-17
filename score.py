"""Score one run of a style-assignment tool against an answer key.

Key shape: see examples/lamp-guide/answer_key.json.
Result shape:
{
  "doc": "H1",
  "text_prefix_only": false,
  "paragraphs": [
    {"n": 1, "text": "...", "style": "...", "flagged": false, "reason": "",
     "char_runs": [{"text": "...", "char_style": "...", "emphasis": "bold"}]}
  ]
}
"""
import argparse
import json
import statistics
from pathlib import Path

# Registered before any evaluation run (2026-11-05). Do not change after that.
THRESHOLDS = {"text_violations": 0, "silent_errors": 4, "flagged": 30}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def expected_text(kp):
    return kp["text"]


def text_status(kp, rp, prefix_only):
    """Return (violation, marker_left)."""
    source = expected_text(kp)
    final = rp["text"]
    marker = kp.get("allowed_marker")
    candidates = [source]
    if marker and source.startswith(marker):
        candidates.append(source[len(marker):])
    if prefix_only:
        ok = any(c.startswith(final) or final.startswith(c) for c in candidates)
    else:
        ok = final in candidates
    marker_left = bool(marker) and final.startswith(marker)
    return (not ok), marker_left


def style_is_correct(kp, style):
    accepted = [kp["expected_style"]] + list(kp.get("acceptable_styles") or [])
    return style in accepted


def function_matches(kp, style, style_functions, roles):
    """Does the assigned style serve the paragraph's intended function?"""
    function = kp["function"]
    if roles is not None:
        return roles.get(function) is not None and roles.get(function) == style
    return style_functions.get(style) == function


def group_of(style, style_groups, roles_group):
    if roles_group is not None:
        return roles_group.get(style)
    return style_groups.get(style)


def score_chars(kp, rp):
    """Count keyed runs: template character style and emphasis."""
    expected = kp.get("char_runs") or []
    out = {"runs": len(expected), "char_style_ok": 0, "emphasis_lost": 0}
    actual = rp.get("char_runs") or []
    for er in expected:
        hits = [a for a in actual if er["text"] in a.get("text", "")]
        want = er.get("expected_char_style")
        if want:
            if any(a.get("char_style") == want for a in hits):
                out["char_style_ok"] += 1
        else:
            out["char_style_ok"] += 1
        emphasis = er.get("emphasis")
        if emphasis and emphasis != "null":
            kept = any(a.get("emphasis") == emphasis or (want and a.get("char_style") == want) for a in hits)
            if not kept:
                out["emphasis_lost"] += 1
    return out


def score_run(key, result, roles=None):
    keyed = key["paragraphs"]
    got = {p["n"]: p for p in result["paragraphs"]}
    style_functions = {p["expected_style"]: p["function"] for p in keyed}
    style_groups = {p["expected_style"]: p["group"] for p in keyed}
    roles_group = None
    if roles is not None:
        roles_group = {}
        for kp in keyed:
            role = roles.get(kp["function"])
            if role:
                roles_group[role] = kp["group"]
    prefix_only = result.get("text_prefix_only", False)

    s = {
        "doc": key.get("doc"),
        "paragraphs": len(keyed),
        "missing": 0,
        "extra": len({p["n"] for p in result["paragraphs"]} - {p["n"] for p in keyed}),
        "duplicates": len(result["paragraphs"]) - len(got),
        "text_violations": 0,
        "style_exact": 0,
        "function_match": 0,
        "group_match": 0,
        "flagged": 0,
        "flagged_and_wrong": 0,
        "silent_errors": 0,
        "lucky_unflagged": 0,
        "marker_left": 0,
        "numbered_lost": 0,
        "char_runs": 0,
        "char_style_ok": 0,
        "emphasis_lost": 0,
        "details": [],
    }
    numbers = [p["n"] for p in result["paragraphs"]]
    known = {p["n"] for p in keyed}
    for n in sorted(set(numbers)):
        if n not in known:
            s["details"].append({"n": n, "issue": "extra"})
        if numbers.count(n) > 1:
            s["details"].append({"n": n, "issue": "duplicate"})
    for kp in keyed:
        rp = got.get(kp["n"])
        if rp is None:
            s["missing"] += 1
            s["silent_errors"] += 1
            s["details"].append({"n": kp["n"], "issue": "missing"})
            continue
        style = rp.get("style")
        flagged = bool(rp.get("flagged"))
        violation, marker_left = text_status(kp, rp, prefix_only)
        exact = style_is_correct(kp, style)
        s["text_violations"] += violation
        s["marker_left"] += marker_left
        s["style_exact"] += exact
        func = function_matches(kp, style, style_functions, roles)
        s["function_match"] += func
        s["group_match"] += group_of(style, style_groups, roles_group) == kp["group"]
        if kp["function"] in ("numbered", "numbered2"):
            s["numbered_lost"] += style_functions.get(style) != kp["function"] if roles is None else not func
        s["flagged"] += flagged
        chars = score_chars(kp, rp)
        s["char_runs"] += chars["runs"]
        s["char_style_ok"] += chars["char_style_ok"]
        s["emphasis_lost"] += chars["emphasis_lost"]

        if flagged and not exact:
            s["flagged_and_wrong"] += 1
        if not exact and not flagged:
            s["silent_errors"] += 1
        if kp.get("flag_ok") and exact and not flagged:
            s["lucky_unflagged"] += 1
        if violation or marker_left or not exact or chars["emphasis_lost"]:
            s["details"].append({
                "n": kp["n"], "expected": kp["expected_style"], "got": style, "flagged": flagged,
                "text_violation": violation, "marker_left": marker_left, "emphasis_lost": chars["emphasis_lost"],
            })
    return s


def verdict(totals):
    malformed = totals["missing"] + totals["extra"] + totals["duplicates"]
    return {
        "pass": not malformed and all(totals[k] <= v for k, v in THRESHOLDS.items()),
        "values": {k: totals[k] for k in THRESHOLDS},
        "limits": THRESHOLDS,
    }


COUNTERS = ["paragraphs", "missing", "extra", "duplicates", "text_violations", "style_exact", "function_match", "group_match",
            "flagged", "flagged_and_wrong", "silent_errors", "lucky_unflagged", "marker_left",
            "numbered_lost", "char_runs", "char_style_ok", "emphasis_lost"]


def total(scores):
    return {k: sum(s[k] for s in scores) for k in COUNTERS}


def stability(runs):
    """runs = list of results for the same doc. Share of paragraphs with one style and flag state."""
    by_n = {}
    for run in runs:
        for p in run["paragraphs"]:
            by_n.setdefault(p["n"], set()).add((p.get("style"), bool(p.get("flagged"))))
    same = sum(1 for v in by_n.values() if len(v) == 1)
    return {"paragraphs": len(by_n), "identical": same}


def median_totals(per_run_totals):
    return {k: statistics.median(t[k] for t in per_run_totals) for k in COUNTERS}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--roles", help="JSON mapping function to Auto Style role, for Auto Style runs only")
    ap.add_argument("--details", action="store_true")
    a = ap.parse_args()
    roles = load(a.roles) if a.roles else None
    s = score_run(load(a.key), load(a.result), roles)
    if not a.details:
        s.pop("details")
    print(json.dumps(s, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
