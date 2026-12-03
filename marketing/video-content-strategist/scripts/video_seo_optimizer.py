#!/usr/bin/env python3
"""Video SEO Optimizer

Checks one video's (or a batch's) title, description and tags against platform
limits and keyword placement, quoting each offending value and giving a rewrite.
No score: findings only, plus a paste-ready metadata block.

Input JSON (one video, or {"videos": [...]}): title, description, tags (list),
keywords (list, optional), platform (optional), video_id (optional).

Usage:
    python video_seo_optimizer.py video.json
    python video_seo_optimizer.py videos.json --batch --platform youtube --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
import argparse
import json
import re
import sys
from collections import Counter

# YouTube limits are from YouTube Help (title 100 chars, description 5000, tags 500 chars total).
# TikTok/LinkedIn limits and every "optimal" length are heuristics; verify against current platform docs.
LIMITS = {
    "youtube": {"title_max": 100, "title_opt": 60, "desc_max": 5000, "tag_chars": 500, "tag_count": 30},
    "tiktok": {"title_max": 150, "title_opt": 80, "desc_max": 2200, "tag_chars": 300, "tag_count": 10},
    "linkedin": {"title_max": 150, "title_opt": 70, "desc_max": 3000, "tag_chars": 200, "tag_count": 5},
}
CTA = ("subscribe", "follow", "sign up", "download", "click", "link", "comment")
DANGLING = {"about", "to", "of", "the", "a", "an", "and", "or", "for", "with", "in", "on", "at", "by", "from", "that", "is", "your", "my", "our", "how", "what"}
MIN_DESC_WORDS = 50  # heuristic


class Bad(Exception):
    pass


def trim_words(text, n):
    if len(text) <= n:
        return text
    cut = text[:n].rsplit(" ", 1)[0].rstrip(" ,:;-|")
    words = cut.split()
    while len(words) > 1 and words[-1].lower().strip(",:;-|") in DANGLING:
        words.pop()
    cut = " ".join(words).rstrip(" ,:;-|")
    return cut or text[:n]


def lead_keyword(k, rest, n):
    k = k[:1].upper() + k[1:]
    return f"{k}: {trim_words(rest, max(n - len(k) - 2, 10))}"


def f(area, rule, quote, threshold, fix):
    return {"area": area, "rule": rule, "quote": quote, "threshold": threshold, "fix": fix}


def check(video, platform):
    L = LIMITS[platform]
    if not isinstance(video.get("title"), str):
        raise Bad("'title' must be a string")
    title = video["title"].strip()
    desc = str(video.get("description", "") or "").strip()
    tags = video.get("tags") or []
    kws = [str(k).strip() for k in (video.get("keywords") or []) if str(k).strip()]
    if not title:
        raise Bad("video has no 'title'")
    if not isinstance(tags, list):
        raise Bad("'tags' must be a list of strings")
    tags = [str(t).strip() for t in tags if str(t).strip()]
    out = []
    new_title = title

    words = title.split()
    caps = [w for w in words if w.isupper() and len(w) > 1 and w.isalpha()]
    base = title
    if len(words) > 1 and len(caps) > len(words) / 2:
        base = title.capitalize()
        new_title = base
        out.append(f("title", "ALL CAPS used sparingly (heuristic)", f'"{title}" ({len(caps)}/{len(words)} words caps)',
                     "<= half the words", f'Rewrite as: "{trim_words(base, L["title_opt"])}"'))
    if len(title) > L["title_max"]:
        new_title = trim_words(base, L["title_opt"])
        out.append(f("title", f"title within {platform} limit", f'"{title}" ({len(title)} chars)',
                     f"<= {L['title_max']} chars", f'Rewrite as: "{new_title}"'))
    elif len(title) > L["title_opt"]:
        new_title = trim_words(base, L["title_opt"])
        out.append(f("title", "title fits mobile display (heuristic)", f'"{title}" ({len(title)} chars)',
                     f"<= {L['title_opt']} chars", f'Shorten to: "{new_title}"'))
    if kws:
        front = title[:40].lower()
        if not any(k.lower() in title.lower() for k in kws):
            out.append(f("title", "primary keyword in title", f'"{title}" lacks keywords {kws}',
                         "keyword present", f'Rewrite as: "{lead_keyword(kws[0], new_title, L["title_max"])}"'))
        elif not any(k.lower() in front for k in kws):
            k = next(k for k in kws if k.lower() in title.lower())
            out.append(f("title", "keyword in first 40 characters (heuristic)", f'"{title}"',
                         "keyword starts within 40 chars", f'Rewrite as: "{lead_keyword(k, new_title, L["title_max"])}"'))

    if not desc:
        out.append(f("description", "description present", "description is empty", f">= {MIN_DESC_WORDS} words",
                     "Write an opening 2 lines with the primary keyword, a 2-sentence summary, a CTA line, and chapters."))
    else:
        wc = len(desc.split())
        if len(desc) > L["desc_max"]:
            out.append(f("description", f"description within {platform} limit", f"{len(desc)} chars",
                         f"<= {L['desc_max']} chars", f"Cut the last {len(desc) - L['desc_max']} characters."))
        elif wc < MIN_DESC_WORDS:
            out.append(f("description", "description has substance (heuristic)", f'"{desc[:60]}" ({wc} words)',
                         f">= {MIN_DESC_WORDS} words", "Add a 2-sentence summary and what viewers learn; keep keyword in line 1."))
        low = desc.lower()
        for k in kws:
            c = low.count(k.lower())
            if c == 0:
                out.append(f("description", "keyword appears in description", f"'{k}' not found", ">= 1 use",
                             f'Open the description with: "{k.capitalize()}: in this video ..."'))
            elif c >= 5:
                out.append(f("description", "keyword not stuffed (heuristic)", f"'{k}' appears {c} times",
                             "<= 4 uses", f"Replace {c - 3} uses of '{k}' with synonyms or pronouns."))
        if platform == "youtube" and not re.search(r"(?m)^\s*\d{1,2}:\d{2}", desc):
            out.append(f("description", "chapter timestamps (YouTube chapters need 0:00 first)", "no 'm:ss' line found",
                         ">= 3 chapters, first at 0:00", "Add lines: 0:00 Intro / 0:45 <topic 1> / 3:10 <topic 2>."))
        if not any(c in low for c in CTA):
            out.append(f("description", "call to action present", "no subscribe/follow/link/comment wording",
                         ">= 1 CTA", 'Add a line: "Subscribe for the next video: <your link>".'))

    seen, dupes, uniq = set(), [], []
    for t in tags:
        k = t.lower()
        if k in seen:
            dupes.append(t)
        else:
            seen.add(k)
            uniq.append(t)
    if not tags:
        out.append(f("tags", "tags present", "no tags", ">= 5 tags", "Add 8-15 tags: the keyword, its variants, and 2-3 three-word phrases."))
    else:
        if dupes:
            out.append(f("tags", "no duplicate tags", ", ".join(dupes), "0 duplicates", "Remove: " + ", ".join(dupes)))
        kept, chars = [], 0
        for t in uniq:
            if len(kept) < L["tag_count"] and chars + len(t) <= L["tag_chars"]:
                kept.append(t)
                chars += len(t)
        total = sum(len(t) for t in uniq)
        if len(uniq) > L["tag_count"] or total > L["tag_chars"]:
            out.append(f("tags", f"tag count/characters within {platform} limit",
                         f"{len(uniq)} tags, {total} chars", f"<= {L['tag_count']} tags, <= {L['tag_chars']} chars",
                         f"Keep the first {len(kept)}: " + ", ".join(kept)))
            uniq = kept
        if len(uniq) < 5:
            out.append(f("tags", "enough tags (heuristic)", f"{len(uniq)} tags", ">= 5", "Add tag variants of your keyword."))
        if uniq and not any(len(t.split()) >= 3 for t in uniq):
            out.append(f("tags", "at least one long-tail tag (heuristic)", ", ".join(uniq[:5]), ">= 1 tag of 3+ words",
                         f'Add a phrase tag such as "{(kws[0] if kws else uniq[0]).lower()} for beginners".'))
    return {"video_id": video.get("video_id", ""), "title": title, "platform": platform,
            "read": {"title_chars": len(title), "description_words": len(desc.split()), "tags": len(tags),
                     "keywords": len(kws)},
            "findings": out,
            "paste_ready": {"title": new_title, "tags": uniq}}


def load(path, batch):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as e:
        raise Bad(f"cannot read {path}: {e.strerror}")
    except ValueError:
        raise Bad(f"{path} is not valid JSON")
    if isinstance(data, dict) and "videos" in data:
        batch = True
    if batch:
        vids = data.get("videos") if isinstance(data, dict) else data
        if not isinstance(vids, list) or not vids:
            raise Bad("batch input needs a non-empty 'videos' list")
    else:
        vids = [data]
    if not all(isinstance(v, dict) for v in vids):
        raise Bad("each video must be a JSON object")
    return vids


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check video title, description and tags for platform SEO")
    ap.add_argument("file", nargs="?")
    ap.add_argument("--input", dest="input")
    ap.add_argument("--format", choices=["text", "human", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--platform", choices=list(LIMITS), help="override the video's own 'platform' (default youtube)")
    ap.add_argument("--batch", action="store_true", help="expect a 'videos' list (auto-detected)")
    a = ap.parse_args(argv)
    path = a.input or a.file
    try:
        if not path:
            raise Bad("no input file given")
        vids = load(path, a.batch)
        results = []
        for i, v in enumerate(vids, 1):
            p = a.platform or str(v.get("platform", "youtube")).lower()
            if p not in LIMITS:
                raise Bad(f"video {i}: unknown platform '{p}'; choose from {', '.join(LIMITS)}")
            try:
                results.append(check(v, p))
            except Bad as e:
                raise Bad(f"video {i}: {e}")
    except Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    n = sum(len(r["findings"]) for r in results)
    verdict = "PASS" if not n else f"FIX {n} issue{'s' * (n != 1)}"
    if a.json or a.format == "json":
        print(json.dumps({"verdict": verdict, "videos_read": len(results), "results": results}, indent=2))
    else:
        for r in results:
            rd = r["read"]
            print(f"## {r['video_id'] or 'video'} [{r['platform']}]: {r['title']}")
            print(f"Read: title {rd['title_chars']} chars, description {rd['description_words']} words, "
                  f"{rd['tags']} tags, {rd['keywords']} target keywords.")
            for i, x in enumerate(r["findings"], 1):
                print(f"\n[{i}] {x['area']}: {x['rule']}\n    found: {x['quote']}\n    threshold: {x['threshold']}\n    fix: {x['fix']}")
            pr = r["paste_ready"]
            print("\nPaste-ready:\n```\ntitle: " + pr["title"] + "\ntags: " + ", ".join(pr["tags"]) + "\n```\n")
        top = [x["fix"] for r in results for x in r["findings"]][:3]
        if top:
            print("Next actions:")
            for i, t in enumerate(top, 1):
                print(f"  {i}. {t}")
        print(f"\n{verdict}")
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
