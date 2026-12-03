#!/usr/bin/env python3
"""
social_audit_scorer.py - audit one social profile from its profile fields, its posts and its
engagement habits. Every finding quotes the value it judged and gives the concrete change.

Usage:
    python3 social_audit_scorer.py audit.json
    python3 social_audit_scorer.py audit.json --format json      (legacy alias: --json)

Input JSON (see assets/sample_audit.json):
{
  "platform": "linkedin",                       # linkedin | twitter (x) | instagram   (required)
  "profile": {"bio": "...", "has_professional_photo": true, "has_banner": true,
              "has_link": true, "has_pinned_post": true},
  "posts": [ {"date": "2026-11-03 08:00", "format": "carousel", "pillar": "educational",
              "impressions": 4200, "reach": 3100, "engagements": 160, "text": "..."} ],
  "content": {"posts_last_30_days": 14, "avg_engagement_rate": 3.1,
              "engagement_rate_basis": "impressions",          # reach | impressions | followers
              "content_types": {"text": 6, "carousel": 5, "video": 3},
              "pillar_mix": {"educational": 45, "promotional": 10, ...}},
  "engagement": {"avg_response_time_hours": 2, "outbound_comments_per_week": 20,
                 "dm_response_rate": 90}
}
Give "posts" (preferred) or the "content" summary, or both: when posts are present the posting
count, format mix, pillar mix and engagement rate are computed from them. Anything not supplied is
reported as "not supplied" and is not scored.

Thresholds are internal heuristics, not published benchmarks, and are labelled so in the output.
Bio limits are the platforms' own profile-field character limits.

Exit codes: 0 every supplied check passes, 1 findings, 2 unusable input (missing, empty, wrong shape).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from social_data import (BIO_LIMITS, HEURISTIC_LABEL, HEURISTICS, PROMO_CAP_PCT, InputError,  # noqa: E402
                         add_rates, load_posts, median, normalise_platform, read_json, to_number, verdict)

SECTIONS = ("profile", "posts", "content", "engagement")
PROFILE_FLAGS = {
    "has_professional_photo": ("Profile photo", "Upload a head-and-shoulders photo, face filling ~60% of the frame."),
    "has_banner": ("Banner image", "Upload a banner that states the one outcome you deliver, in under 8 words."),
    "has_link": ("Profile link", "Add one link to the page you want visitors to reach (lead magnet or demo page)."),
    "has_pinned_post": ("Pinned post", "Pin your highest-engagement post from the last 90 days."),
}
CTA_RE = re.compile(r"\b(download|get|book|join|subscribe|grab|read|try|start|follow|dm|message|sign up|register|free)\b|→|👇|https?://", re.I)
VALUE_RE = re.compile(r"\b(help|helping|for|so that|so you|without|in \d+|grow|cut|save|build|teach|show)\b", re.I)


def num(section: dict, key: str, where: str):
    """Numeric field or None; junk raises InputError (unusable input)."""
    if key not in section:
        return None
    try:
        value = to_number(section[key])
    except (ValueError, TypeError):
        raise InputError(f"{where}.{key} = {section[key]!r} is not a number")
    if value is not None and value < 0:
        raise InputError(f"{where}.{key} = {section[key]!r} cannot be negative")
    return value


def validate(data) -> dict:
    if not isinstance(data, dict):
        raise InputError("expected a JSON object with 'platform' and at least one of profile, posts, content, engagement")
    if not data:
        raise InputError("input is an empty object: give 'platform' and at least one of profile, posts, content, engagement")
    platform = normalise_platform(data.get("platform"))
    present = [s for s in SECTIONS if data.get(s) not in (None, {}, [])]
    if not present:
        raise InputError("no audit data: add at least one of profile, posts, content, engagement")
    for s in ("profile", "content", "engagement"):
        if s in data and not isinstance(data[s], dict):
            raise InputError(f"'{s}' must be an object, got {type(data[s]).__name__}")
    if "posts" in data and not isinstance(data["posts"], list):
        raise InputError("'posts' must be a list of post objects")
    return {"platform": platform, "present": present}


def audit(data: dict) -> dict:
    meta = validate(data)
    platform = meta["platform"]
    h = HEURISTICS[platform]
    profile = data.get("profile") or {}
    content = data.get("content") or {}
    engagement = data.get("engagement") or {}
    findings, passed, not_supplied, read = [], [], [], {}

    def add(rule, quote, problem, fix, basis=None):
        findings.append({"rule": rule, "quote": quote, "problem": problem, "fix": fix, **({"basis": basis} if basis else {})})

    # ---------------- profile
    for key, (label, fix) in PROFILE_FLAGS.items():
        if key not in profile:
            not_supplied.append(f"profile.{key}")
        elif profile[key] is True:
            passed.append(label)
        else:
            add(f"profile.{key}", f"{key}: {json.dumps(profile[key])}", f"{label} missing.", fix)
    bio = profile.get("bio")
    if isinstance(bio, str) and bio.strip():
        limit = BIO_LIMITS[platform]
        read["bio_chars"] = len(bio)
        if len(bio) > limit:
            add("profile.bio_length", bio, f"Bio is {len(bio)} characters; the {platform} field holds {limit}.",
                f"Cut to {limit} characters: keep the first clause and the CTA, drop the rest.", "platform field limit")
        if not CTA_RE.search(bio):
            lead = re.split(r"(?<=[.!?])\s", bio.strip(), maxsplit=1)[0].rstrip(". ")
            add("profile.bio_cta", bio, "Bio has no call to action (no verb like get/book/join, no link, no arrow).",
                f"End the bio with one CTA, e.g. \"{lead}. Get the free checklist → link below\"")
        else:
            passed.append("Bio CTA")
        if not VALUE_RE.search(bio):
            add("profile.bio_value", bio, "Bio states who you are but not who you help or what they get.",
                "Rewrite as \"I help <audience> <outcome> without <pain>\" before the job title.")
        else:
            passed.append("Bio value proposition")
    else:
        not_supplied.append("profile.bio")

    # ---------------- posts (preferred source for content facts)
    posts_rows = data.get("posts") or []
    posts, skipped = load_posts([{str(k).lower(): v for k, v in r.items()} for r in posts_rows if isinstance(r, dict)]) if posts_rows else ([], [])
    if posts_rows and not posts:
        raise InputError(f"'posts' has {len(posts_rows)} rows but none is usable ({skipped[0] if skipped else 'bad rows'})")
    basis = None
    if posts:
        basis = add_rates(posts)
        latest = max(p["date"] for p in posts)
        recent = [p for p in posts if p["date"] > latest - timedelta(days=30)]
        posts_30 = len(recent)
        er = median([p["er"] for p in recent])
        types: dict = {}
        pillars: dict = {}
        for p in recent:
            if p["format"]:
                types[p["format"]] = types.get(p["format"], 0) + 1
            if p["pillar"]:
                pillars[p["pillar"]] = pillars.get(p["pillar"], 0) + 1
        total_p = sum(pillars.values())
        pillar_mix = {k: round(v / total_p * 100) for k, v in pillars.items()} if total_p else {}
        read["posts"] = {"rows": len(posts_rows), "usable": len(posts), "last_30_days": posts_30,
                         "window": f"{latest - timedelta(days=29)} to {latest}", "skipped": skipped}
        er_source = f"median of {posts_30} posts"
        if skipped:
            add("posts.unparsed", skipped[0], f"{len(skipped)} post row(s) could not be read and were left out.",
                "Re-export with date (YYYY-MM-DD), engagements and impressions or reach on every row.")
    else:
        posts_30 = num(content, "posts_last_30_days", "content")
        er = num(content, "avg_engagement_rate", "content")
        basis = content.get("engagement_rate_basis")
        types = content.get("content_types") if isinstance(content.get("content_types"), dict) else None
        pillar_mix = content.get("pillar_mix") if isinstance(content.get("pillar_mix"), dict) else None
        er_source = "reported average"
        if pillar_mix:
            try:
                pillar_mix = {k: to_number(v) for k, v in pillar_mix.items()}
            except (ValueError, TypeError):
                raise InputError("content.pillar_mix values must be percentages")

    if posts_30 is None:
        not_supplied.append("posts / content.posts_last_30_days")
    elif posts_30 < h["min_posts_month"]:
        gap = int(h["min_posts_month"] - posts_30)
        add("content.frequency", f"{int(posts_30)} posts in 30 days",
            f"Below {h['min_posts_month']}/month for {platform} ({HEURISTIC_LABEL}).",
            f"Add {gap} posts a month: {-(-gap // 4)} more per week, on the weekdays where your posts already do best "
            "(run content_calendar_generator.py on your posts export to pick them).", HEURISTIC_LABEL)
    else:
        passed.append(f"Posting frequency ({int(posts_30)}/30 days)")

    if er is None:
        not_supplied.append("engagement rate (posts or content.avg_engagement_rate)")
    elif basis not in ("reach", "impressions", "followers"):
        add("content.er_basis", f"avg_engagement_rate: {er}",
            "Engagement rate has no stated basis, so it cannot be compared with anything.",
            "Add \"engagement_rate_basis\": \"impressions\" (or reach / followers) matching how the rate was computed.")
    elif basis == "followers":
        add("content.er_basis", f"{er}% by followers",
            "A rate by followers is not comparable to per-impression rates and hides reach changes.",
            "Recompute as engagements ÷ impressions from your analytics export, or supply the posts list.")
    elif er < h["er_floor"]:
        add("content.engagement_rate", f"{er}% ({er_source})",
            f"Below the {h['er_floor']}% floor for {platform} ({HEURISTIC_LABEL}; engagements ÷ {basis}).",
            "End the next 4 posts with one specific question tied to the post (\"Which of these 3 do you skip?\") "
            "and compare their rate with this one.", HEURISTIC_LABEL)
    else:
        passed.append(f"Engagement rate ({er}% by {basis})")
    read["engagement_rate"] = None if er is None else {"value_pct": er, "basis": basis, "source": er_source}

    if types is None:
        not_supplied.append("format mix (posts.format or content.content_types)")
    elif len([k for k, v in types.items() if v]) < 3:
        used = ", ".join(f"{k} {v}" for k, v in types.items()) or "none recorded"
        add("content.format_mix", used, "Fewer than 3 formats in 30 days (internal heuristic).",
            "Turn your best text post into a carousel and a 60-second video this month; compare engagement per format.")
    else:
        passed.append("Format mix")

    if not pillar_mix:
        not_supplied.append("pillar mix (posts.pillar or content.pillar_mix)")
    else:
        total = sum(v for v in pillar_mix.values() if v is not None)
        if not posts and not 95 <= total <= 105:
            add("content.pillar_sum", json.dumps(pillar_mix), f"Pillar percentages sum to {total:g}%, not 100%.",
                "Correct the percentages so they add to 100.")
        promo = pillar_mix.get("promotional", 0) or 0
        if promo > PROMO_CAP_PCT:
            cut = round((promo - PROMO_CAP_PCT) / 100 * (posts_30 or 0))
            fix = (f"Convert {cut} of this month's promotional posts into customer-result posts (social proof) "
                   f"to get under {PROMO_CAP_PCT}%.") if cut else f"Bring promotional posts under {PROMO_CAP_PCT}% of the mix."
            add("content.promo_share", f"promotional {promo:g}%", f"Promotional share above {PROMO_CAP_PCT}% ({HEURISTIC_LABEL}).",
                fix, HEURISTIC_LABEL)
        else:
            passed.append(f"Promotional share ({promo:g}%)")

    # ---------------- engagement habits
    rt = num(engagement, "avg_response_time_hours", "engagement")
    outbound = num(engagement, "outbound_comments_per_week", "engagement")
    dm = num(engagement, "dm_response_rate", "engagement")
    if rt is None:
        not_supplied.append("engagement.avg_response_time_hours")
    elif rt > 4:
        add("engagement.response_time", f"{rt:g} hours", f"Replies take over 4 hours ({HEURISTIC_LABEL}).",
            "Block two 15-minute reply windows (09:30 and 15:30) and answer every comment from the last 24 hours.", HEURISTIC_LABEL)
    else:
        passed.append(f"Response time ({rt:g}h)")
    if outbound is None:
        not_supplied.append("engagement.outbound_comments_per_week")
    elif outbound < 10:
        add("engagement.outbound", f"{outbound:g} comments/week", f"Fewer than 10 outbound comments a week ({HEURISTIC_LABEL}).",
            f"Add {int(10 - outbound)} comments a week: 2 a day on posts by accounts your buyers follow.", HEURISTIC_LABEL)
    else:
        passed.append(f"Outbound comments ({outbound:g}/week)")
    if dm is None:
        not_supplied.append("engagement.dm_response_rate")
    elif dm < 80:
        add("engagement.dm_rate", f"{dm:g}% of DMs answered", f"Under 80% of DMs answered ({HEURISTIC_LABEL}).",
            "Answer every DM older than 24 hours today; save a 2-line reply template for the three most common questions.", HEURISTIC_LABEL)
    else:
        passed.append(f"DM response rate ({dm:g}%)")

    if len(passed) + len(findings) < 3:
        raise InputError(f"only {len(passed) + len(findings)} check(s) could run; supply more of profile, posts, content, engagement")

    order = {"content.engagement_rate": 0, "content.frequency": 1, "content.promo_share": 2, "profile.bio_cta": 3}
    ranked = sorted(findings, key=lambda f: order.get(f["rule"], 9))
    return {
        "verdict": verdict(findings),
        "platform": platform,
        "checks_run": len(passed) + len(findings),
        "checks_passed": len(passed),
        "read": read,
        "not_supplied": not_supplied,
        "passed": passed,
        "findings": findings,
        "next_actions": [f["fix"] for f in ranked[:3]],
    }


def render_text(r: dict) -> str:
    out = [f"{r['verdict']}  social audit ({r['platform']}): {r['checks_passed']} of {r['checks_run']} checks passed"]
    if "posts" in r["read"]:
        p = r["read"]["posts"]
        out.append(f"Read: {p['usable']} of {p['rows']} post rows, {p['last_30_days']} in {p['window']}")
    er = r["read"].get("engagement_rate")
    if er:
        out.append(f"Engagement rate: {er['value_pct']}% (engagements ÷ {er['basis']}, {er['source']})")
    if r["not_supplied"]:
        out.append("Not supplied (not scored): " + ", ".join(r["not_supplied"]))
    if r["findings"]:
        out.append("")
        out.append("| # | Check | Your value | Problem | Fix |")
        out.append("|---|-------|-----------|---------|-----|")
        for i, f in enumerate(r["findings"], 1):
            out.append(f"| {i} | {f['rule']} | {f['quote']} | {f['problem']} | {f['fix']} |")
    if r["passed"]:
        out.append("")
        out.append("Passed: " + "; ".join(r["passed"]))
    if r["next_actions"]:
        out.append("")
        out.append("Next actions:")
        out += [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit a social profile from its profile fields, posts and engagement habits.")
    ap.add_argument("input", help="audit JSON file (see assets/sample_audit.json)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    try:
        result = audit(read_json(args.input))
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, default=str) if fmt == "json" else render_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
