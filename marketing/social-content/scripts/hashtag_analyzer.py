#!/usr/bin/env python3
"""Hashtag analyzer: check the hashtags in a post against platform guidance.

Finds hashtags in your post text, flags count, duplicates, broad/generic tags,
length and shouting, and proposes concrete replacements. Platform counts are
heuristics drawn from platform guidance; verify against current platform rules.

Usage:
    python3 hashtag_analyzer.py post.txt --platform linkedin
    python3 hashtag_analyzer.py --text "Launch day #saas #growth" --platform instagram
    cat post.txt | python3 hashtag_analyzer.py - --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input (empty, unreadable, no text).
"""

import argparse
import json
import re
import sys
from pathlib import Path

# (hard cap, preferred min, preferred max). Heuristics; Instagram's 5-tag cap was
# announced by Instagram in December 2025. Others are common practice guidance.
PLATFORM_LIMITS = {
    "linkedin": (5, 3, 5),
    "twitter": (3, 1, 2),
    "instagram": (5, 3, 5),
    "tiktok": (5, 3, 5),
    "facebook": (3, 1, 3),
}

# Broad tag -> more specific direction (heuristic starting points, adapt to your niche).
BROAD = {
    "marketing": "#b2bmarketing or #contentmarketing", "business": "#smallbusinessowner or #b2bsales",
    "success": "a tag naming the skill or result, e.g. #salesplaybook", "motivation": "#founderlife or #careergrowth",
    "entrepreneur": "#solofounder or #bootstrappedfounder", "startup": "#saasfounders or #seedstage",
    "innovation": "#productinnovation or #aiproducts", "technology": "#devtools or #cloudengineering",
    "leadership": "#engineeringleadership or #managertips", "growth": "#productledgrowth or #growthmarketing",
    "digital": "#digitalmarketing or #martech", "strategy": "#gtmstrategy or #productstrategy",
    "mindset": "#founderlife", "goals": "#okrs", "hustle": "#sideproject", "love": "a tag naming the topic",
    "instagood": "a tag naming the subject of the photo", "photooftheday": "a tag naming the subject of the photo",
    "followme": "remove it", "follow4follow": "remove it (engagement-bait tags)", "like4like": "remove it (engagement-bait tags)",
    "likeforlike": "remove it (engagement-bait tags)", "tbt": "a tag naming the topic",
    "instadaily": "a tag naming the topic", "picoftheday": "a tag naming the subject",
}

NICHE = re.compile(r"^(saas|b2b|b2c|d2c|defi|fintech|healthtech|edtech|martech|proptech)|(tips|advice|strategy|hacks|playbook|community)$", re.I)
CAMEL = re.compile(r"^[a-z]+[A-Z]|^[A-Z][a-z]+[A-Z]")
# A hashtag starts with a non-word/non-# char (or line start), then # and a letter. Skips URL fragments and #123.
TAG = re.compile(r"(?<![\w#&/])#([^\W\d_][\w]*)", re.UNICODE)


class InputError(Exception):
    pass


def classify(tag):
    low = tag.lower()
    issues = []
    if low in BROAD:
        kind = "broad"
        issues.append(("generic, high competition", f"replace #{tag} with {BROAD[low]}"))
    elif NICHE.search(tag):
        kind = "niche"
    elif CAMEL.match(tag):
        kind = "branded"
    else:
        kind = "standard"
    if len(tag) > 30:
        issues.append(("over 30 characters", f"shorten #{tag} to a phrase under 30 characters"))
    elif len(tag) < 3:
        issues.append(("under 3 characters", f"replace #{tag} with a descriptive word"))
    if tag.isupper() and len(tag) > 4:
        issues.append(("all caps", f"write #{tag.capitalize()} (or CamelCase) instead of #{tag}"))
    return kind, issues


def analyze(text, platform):
    tags = TAG.findall(text)
    cap, lo, hi = PLATFORM_LIMITS[platform]
    findings = []
    rows = []
    for t in tags:
        kind, issues = classify(t)
        rows.append({"hashtag": f"#{t}", "type": kind, "issues": [i[0] for i in issues]})
        for why, fix in issues:
            findings.append({"rule": why, "quote": f"#{t}", "threshold": "per-tag check (heuristic)", "fix": fix})
    n = len(tags)
    keepers = sorted(dict.fromkeys(tags), key=lambda t: bool(classify(t)[1]))  # tags without issues first
    listing = " ".join(f"#{t}" for t in tags)
    if n == 0:
        findings.append({"rule": "no hashtags", "quote": "(none found in the text)",
                         "threshold": f"{lo}-{hi} on {platform} (heuristic)",
                         "fix": f"Add {lo} specific tags naming your topic, audience and format."})
    elif n > cap:
        keep = " ".join(f"#{t}" for t in keepers[:hi])
        findings.append({"rule": "too many hashtags", "quote": listing, "threshold": f"max {cap} on {platform}",
                         "fix": f"Keep {hi}: {keep}"})
    elif n > hi:
        keep = " ".join(f"#{t}" for t in keepers[:hi])
        findings.append({"rule": "above preferred count", "quote": f"{n}: {listing}",
                         "threshold": f"{lo}-{hi} preferred on {platform} (heuristic)", "fix": f"Trim to {keep}"})
    elif n < lo:
        findings.append({"rule": "below preferred count", "quote": f"{n}: {listing}",
                         "threshold": f"{lo}-{hi} preferred on {platform} (heuristic)",
                         "fix": f"Add {lo - n} more specific tag(s) for topic or audience."})
    seen, dupes = set(), []
    for t in tags:
        if t.lower() in seen and t.lower() not in [d.lower() for d in dupes]:
            dupes.append(t)
        seen.add(t.lower())
    for d in dupes:
        findings.append({"rule": "duplicate hashtag", "quote": f"#{d}", "threshold": "each tag once",
                         "fix": f"Delete the repeat of #{d}."})
    if n >= 3 and not any(r["type"] == "niche" for r in rows):
        findings.append({"rule": "no niche tag", "quote": listing, "threshold": "at least 1 niche tag (heuristic)",
                         "fix": "Swap the most generic tag for a specific one such as #b2bmarketing or #saasmetrics."})
    order = {"too many hashtags": 0, "no hashtags": 0, "above preferred count": 1, "below preferred count": 1,
             "duplicate hashtag": 2, "no niche tag": 3}
    findings.sort(key=lambda f: order.get(f["rule"], 4))  # stable: structural issues first
    cleaned = " ".join(dict.fromkeys(f"#{t}" for t in tags if t.lower() not in BROAD))
    if len(cleaned.split()) < lo:
        cleaned = ""  # not enough good tags left to offer a paste-ready line
    return {
        "platform": platform,
        "read": {"characters": len(text), "hashtags": n, "unique": len({t.lower() for t in tags})},
        "preferred_range": f"{lo}-{hi}", "hard_cap": cap,
        "hashtags": rows, "findings": findings,
        "suggested_line": cleaned,
        "next_actions": [f["fix"] for f in findings][:3],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "note": "Counts are heuristics from platform guidance; check current platform rules.",
    }


def render(r):
    L = [f"# Hashtag review ({r['platform']})", "",
         f"Read {r['read']['characters']} characters, {r['read']['hashtags']} hashtags "
         f"({r['read']['unique']} unique). Preferred {r['preferred_range']}, cap {r['hard_cap']}.", ""]
    if r["hashtags"]:
        L += ["| Tag | Type | Issues |", "|---|---|---|"]
        L += [f"| {h['hashtag']} | {h['type']} | {'; '.join(h['issues']) or '-'} |" for h in r["hashtags"]]
    if r["findings"]:
        L += ["", "## Findings"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"{i}. {f['rule']}: {f['quote']}", f"   - Threshold: {f['threshold']}", f"   - Fix: {f['fix']}"]
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    if r["suggested_line"]:
        L += ["", "## Paste-ready (generic tags removed, duplicates dropped)", r["suggested_line"]]
    L += ["", r["note"], r["verdict"]]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Check hashtags in a post against platform guidance.")
    ap.add_argument("file", nargs="?", help='post text file, or "-" for stdin')
    ap.add_argument("--input", "-f", "--file", dest="file_opt", help="same as the positional file")
    ap.add_argument("--text", help="post text given directly")
    ap.add_argument("--platform", "-p", default="linkedin", choices=sorted(PLATFORM_LIMITS))
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    a = ap.parse_args()
    path = a.file_opt or a.file
    try:
        if a.text is not None:
            text = a.text
        elif path == "-":
            text = sys.stdin.read()
        elif path:
            try:
                text = Path(path).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as e:
                raise InputError(f"cannot read {path}: {e}")
        else:
            raise InputError("no input (pass a text file, - for stdin, or --text)")
        if not text.strip():
            raise InputError("input is empty")
        try:
            if isinstance(json.loads(text), (dict, list)):
                raise InputError("input is a JSON document, not post text; pass the post text itself")
        except json.JSONDecodeError:
            pass
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    r = analyze(text, a.platform)
    print(json.dumps(r, indent=2) if (a.format == "json" or a.json_alias) else render(r))
    sys.exit(1 if r["findings"] else 0)


if __name__ == "__main__":
    main()
