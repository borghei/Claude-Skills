#!/usr/bin/env python3
"""
Ad Copy Checker

Checks ad copy against documented platform length specs and editorial rules, flags filler,
gibberish and copy with no concrete claim, and gives a rewrite built from your own words for
every finding. It gives no score: findings are the verdict.

Input JSON (positional file or --input): one ad, a list of ads, or {"ads": [...]}. An ad has
"platform" (google | meta | linkedin | tiktok | x), "headlines" (list) or "headline",
"descriptions" (list) or "description", and an optional "cta".

Usage:
    python3 ad_copy_scorer.py assets/sample_ads.json
    python3 ad_copy_scorer.py --platform google --headline "Payroll for UK restaurants" --description "Run payroll for 50 staff in 10 minutes."
    python3 ad_copy_scorer.py assets/flawed_ads.json --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import re
import sys
from pathlib import Path

# Length specs. "limit" = the platform rejects or cuts the text; "truncation" = the platform's
# own recommended length before the text is cut off in the feed.
SPECS = {
    "google": {"headline": (30, "limit"), "description": (90, "limit"),
               "src": "Google Ads Help, responsive search ad specs (3-15 headlines of 30 chars, 2-4 descriptions of 90 chars), 2024",
               "min_headlines": 3, "max_headlines": 15, "min_descriptions": 2, "max_descriptions": 4},
    "meta": {"headline": (40, "truncation"), "description": (125, "truncation"),
             "src": "Meta Ads Guide, recommended headline 40 / primary text 125 characters, 2024"},
    "linkedin": {"headline": (70, "truncation"), "description": (150, "truncation"),
                 "src": "LinkedIn single image ad specs, recommended headline 70 / introductory text 150 characters, 2024"},
    "tiktok": {"headline": (None, None), "description": (100, "limit"),
               "src": "TikTok Ads Manager ad text specs, 1-100 characters, 2024"},
    "x": {"headline": (70, "truncation"), "description": (280, "limit"),
          "src": "X Ads specs, post text 280 characters / website card headline 70, 2024"},
}
ALIASES = {"twitter": "x", "facebook": "meta", "instagram": "meta", "google_search": "google"}

GOOGLE_POLICY = "Google Ads editorial policy (capitalisation, punctuation, unverified superlatives), 2024"
META_POLICY = "Meta Advertising Standards, personal attributes, 2024"

SHOUT_WORDS = {"FREE", "NOW", "NEW", "SALE", "BEST", "HOT", "WOW", "BUY", "OFF", "TODAY", "DEAL", "SAVE", "LAST", "ONLY", "WIN", "YES", "HUGE"}
ACRONYMS = {"HIPAA", "NASDAQ", "SWIFT", "OSHA", "CEO", "CTO", "CFO", "CMO", "B2B", "B2C", "API", "CRM", "ERP", "SAAS", "SEO", "ROI", "KPI", "HR",
            "UK", "US", "EU", "USA", "GDPR", "SOC", "PDF", "AI", "SMS", "VAT", "HMRC", "IRS", "NHS", "ISO"}
SUPERLATIVES = re.compile(r"#\s?1\b|\bnumber one\b|\bbest\b|\bindustry[- ]leading\b|\bworld[- ]class\b|\bguarantee[ds]?\b|\bunbeatable\b|\blowest price\b", re.I)
FILLER = re.compile(r"\b(very|really|truly|simply|just|innovative|cutting[- ]edge|state[- ]of[- ]the[- ]art|next[- ]gen(?:eration)?|"
                    r"best[- ]in[- ]class|industry[- ]leading|world[- ]class|seamless(?:ly)?|robust|leverage|synergy|solutions?|"
                    r"powerful|revolutionary|game[- ]chang(?:ing|er))\b", re.I)
GENERIC_CTA = re.compile(r"^\s*(learn more|click here|submit|read more|find out more|contact us|more info|go)\s*[.!]*\s*$", re.I)
CLICK_HERE = re.compile(r"\bclick here\b", re.I)
PERSONAL_ATTR = re.compile(r"\b(are you|do you feel|you(?:'re| are))\s+(?:\w+\s+){0,2}(overweight|fat|depressed|anxious|lonely|broke|in debt|divorced|single|diabetic|gay|christian|muslim)\b", re.I)
KEYBOARD_RUNS = ("qwer", "wert", "yuio", "uiop", "asdf", "sdfg", "dfgh", "fghj", "ghjk", "hjkl", "zxcv", "xcvb", "cvbn", "vbnm")
LOREM = re.compile(r"\b(lorem|ipsum|dolor sit|consectetur|placeholder|tbd|xxx+|test test)\b", re.I)
CONCRETE = re.compile(r"\d|%|\$|£|€")


class InputError(Exception):
    pass


def is_gibberish_word(w: str) -> bool:
    w = w.lower()
    if len(w) < 4 or not w.isalpha():
        return False
    if any(run in w for run in KEYBOARD_RUNS):
        return True
    if not re.search(r"[aeiouy]", w):
        return True
    return bool(re.search(r"[bcdfghjklmnpqrstvwxz]{5,}", w)) or bool(re.search(r"(.)\1\1", w))


TRAILING_STOP = re.compile(r"(?:\s+(?:for|to|of|and|the|a|an|with|in|on|at|by|or|your|our))+$", re.I)


def clean_text(text: str) -> str:
    """Drop filler, superlatives, 'click here' sentences and stray punctuation from the user's own words."""
    t = re.sub(r"[^.!?]*\bclick here\b[^.!?]*[.!?]?", "", text, flags=re.I)
    t = FILLER.sub("", t)
    t = SUPERLATIVES.sub("", t)
    t = re.sub(r"[!?]{2,}", lambda m: m.group(0)[0], t)
    t = re.sub(r"\s*,(\s*,)+", ",", t)
    t = re.sub(r"\b(Our|Your|The|A|An|Its)\s*,\s*", r"\1 ", t)
    t = re.sub(r"\s+([,.!?])", r"\1", re.sub(r"\s{2,}", " ", t))
    return t.strip(" ,-")


def trim_to(text: str, limit: int) -> str:
    """Rewrite from the user's own words: clean first, keep whole sentences, then cut at a word boundary."""
    t = clean_text(text)
    if len(t) <= limit:
        return t
    kept = ""
    for sent in re.findall(r"[^.!?]+[.!?]?", t):
        if len((kept + sent).strip()) <= limit:
            kept += sent
        else:
            break
    if kept.strip():
        return kept.strip()
    t = re.sub(r"^(The|Our|A|An)\s+", "", t).replace("!", "")
    if len(t) <= limit:
        return t
    cut = TRAILING_STOP.sub("", t[:limit + 1].rsplit(" ", 1)[0].rstrip(" ,;:-"))
    return cut if cut else t[:limit]


def sentence_case_caps(text: str) -> str:
    return re.sub(r"\b[A-Z]{3,}\b", lambda m: m.group(0).capitalize() if m.group(0) not in ACRONYMS and (len(m.group(0)) >= 5 or m.group(0) in SHOUT_WORDS) else m.group(0), text)


def suggest_cta(all_text: str) -> str:
    low = all_text.lower()
    for kw, cta in (("trial", "Start free trial"), ("demo", "Book a demo"), ("quote", "Get a quote"), ("price", "See pricing"),
                    ("download", "Download the guide"), ("guide", "Get the guide"), ("course", "Enrol now"), ("shop", "Shop now"),
                    ("book", "Book now"), ("call", "Book a call")):
        if kw in low:
            return cta
    return None


def norm_list(ad: dict, plural: str, singular: str) -> list:
    v = ad.get(plural, ad.get(singular))
    if v is None:
        return []
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise InputError(f"'{plural}' must be a list of strings")
    return [x.strip() for x in v if x and x.strip()]


def check_ad(ad: dict, idx: int) -> dict:
    if not isinstance(ad, dict):
        raise InputError(f"ad #{idx} must be an object")
    platform = str(ad.get("platform") or "google").lower()
    platform = ALIASES.get(platform, platform)
    if platform not in SPECS:
        raise InputError(f"ad #{idx}: unknown platform {platform!r} (use {', '.join(SPECS)})")
    heads = norm_list(ad, "headlines", "headline")
    descs = norm_list(ad, "descriptions", "description")
    cta = str(ad.get("cta") or "").strip()
    if not heads and not descs:
        raise InputError(f"ad #{idx}: no headline or description text")
    spec = SPECS[platform]
    findings = []

    def fixed(t):
        """One rewrite that applies every text-level fix at once, from the user's own words."""
        is_head = t in heads
        out = sentence_case_caps(clean_text(t))
        if platform == "google" and is_head:
            out = out.replace("!", "").strip()
        limit = spec["headline" if is_head else "description"][0]
        return trim_to(out, limit) if limit else out

    def add(rule, quote, message, fix, source="heuristic"):
        findings.append({"rule": rule, "quote": quote, "message": message, "fix": fix, "source": source})

    for kind, items in (("headline", heads), ("description", descs)):
        limit, ltype = spec[kind]
        for t in items:
            if limit and len(t) > limit:
                verb = "is cut off after" if ltype == "truncation" else "exceeds the limit of"
                add(f"{kind}-length", t, f"{len(t)} chars; {platform} {verb} {limit}.",
                    f"Rewrite ({len(fixed(t))} chars): \"{fixed(t)}\"", spec["src"])

    if platform == "google":
        if heads and len(heads) < spec["min_headlines"]:
            add("too-few-headlines", f"{len(heads)} headline(s)", f"Responsive search ads need at least {spec['min_headlines']} headlines.",
                f"Add {spec['min_headlines'] - len(heads)} more headlines of <=30 chars, each a different angle (benefit, proof number, audience).", spec["src"])
        if descs and len(descs) < spec["min_descriptions"]:
            add("too-few-descriptions", f"{len(descs)} description(s)", f"Responsive search ads need at least {spec['min_descriptions']} descriptions.",
                "Add a second description of <=90 chars that carries the proof point or the offer.", spec["src"])
        if len(heads) > spec["max_headlines"] or len(descs) > spec["max_descriptions"]:
            add("too-many-assets", f"{len(heads)} headlines, {len(descs)} descriptions",
                "Over the RSA maximum (15 headlines, 4 descriptions).", "Delete the weakest extras; keep the ones with numbers.", spec["src"])

    seen = {}
    for t in heads + descs:
        key = re.sub(r"\W+", " ", t.lower()).strip()
        if key in seen:
            add("duplicate-asset", t, "Same text appears twice; the platform gets no extra variation.",
                "Replace one copy with a different angle: the proof number, the audience, or the offer.")
        seen[key] = True

    for t in heads + descs + ([cta] if cta else []):
        words = re.findall(r"[A-Za-z]+", t)
        junk = [w for w in words if is_gibberish_word(w)]
        if LOREM.search(t) or (words and len(junk) / len(words) >= 0.34):
            add("gibberish", t, f"Not readable copy ({', '.join(junk) or LOREM.search(t).group(0)}).",
                "Replace with a real line: what the product does + for whom + one number, e.g. \"<outcome> for <audience> in <time>\".")
            continue
        caps = [w for w in re.findall(r"\b[A-Z]{3,}\b", t) if w not in ACRONYMS and (len(w) >= 5 or w in SHOUT_WORDS)]
        if caps:
            add("all-caps", t, f"ALL-CAPS words: {', '.join(caps)}.", f"Rewrite: \"{fixed(t)}\"",
                GOOGLE_POLICY if platform == "google" else "heuristic")
        if re.search(r"[!?]{2,}", t):
            add("repeated-punctuation", t, "Repeated ! or ? marks.", f"Rewrite: \"{fixed(t)}\"",
                GOOGLE_POLICY if platform == "google" else "heuristic")
        if platform == "google" and t in heads and "!" in t:
            add("exclamation-in-headline", t, "Google does not allow exclamation marks in headlines.",
                f"Rewrite: \"{fixed(t)}\"", GOOGLE_POLICY)
        if CLICK_HERE.search(t):
            cta_hint = suggest_cta(" ".join(heads + descs))
            add("click-here", t, "\"Click here\" says nothing about the offer.",
                f"Rewrite: \"{fixed(t)}\" and put the action in the CTA button"
                + (f" (\"{cta_hint}\")." if cta_hint else " (name what the click gets)."),
                GOOGLE_POLICY if platform == "google" else "heuristic")
        m = SUPERLATIVES.search(t)
        if m:
            add("unverified-superlative", t, f"\"{m.group(0)}\" needs third-party proof on the landing page.",
                f"Rewrite: \"{fixed(t)}\", and if you have the proof, add the number (rating, customer count, %) instead of the claim.",
                GOOGLE_POLICY if platform == "google" else "heuristic")
        if platform == "meta" and PERSONAL_ATTR.search(t):
            add("personal-attribute", t, "Asserts a personal attribute of the viewer.",
                "Speak about the product, not the person: e.g. \"A plan built for <goal>\" instead of \"Are you <attribute>?\"", META_POLICY)

    body = " ".join(heads + descs)
    for t in heads + descs:
        words = sorted({m.group(0).lower() for m in FILLER.finditer(t)})
        if not words:
            continue
        cleaned = clean_text(t)
        if len(re.findall(r"[A-Za-z]+", cleaned)) < 4:
            fix = f"Removing the filler leaves \"{cleaned}\": there is no claim left. Say what it does, for whom, with one number."
        else:
            fix = f"Rewrite: \"{fixed(t)}\""
        add("filler", t, f"Filler words that carry no claim: {', '.join(words)}.", fix)
    if body and not CONCRETE.search(body) and not any(f["rule"] == "gibberish" for f in findings):
        lead = (heads[0] if heads else descs[0]).rstrip("!?. ")
        add("no-concrete-claim", lead, "No number, price or measurable result anywhere in the ad.",
            f"Add one number you can prove: \"{clean_text(lead)}: <number + unit, e.g. 10 minutes, 4.8 rating, from 4 GBP>\".")
    if cta and GENERIC_CTA.match(cta):
        hint = suggest_cta(body)
        add("generic-cta", cta, "Generic call to action; it does not say what the click gets.",
            f"Use: \"{hint}\"" if hint else "Name what the click gets, in 2-4 words: \"Get <your offer>\" (your copy names no trial, demo, quote, guide or price to point at).")

    return {"index": idx, "name": ad.get("name") or f"ad {idx}", "platform": platform,
            "read": {"headlines": len(heads), "descriptions": len(descs), "cta": bool(cta)},
            "findings": findings}


PRIORITY = ["gibberish", "personal-attribute", "headline-length", "description-length", "exclamation-in-headline", "all-caps",
            "repeated-punctuation", "click-here", "unverified-superlative", "too-few-headlines", "too-few-descriptions",
            "no-concrete-claim", "generic-cta", "duplicate-asset", "filler", "too-many-assets"]


def render(res: dict) -> str:
    out = [res["verdict"], "", f"Read: {res['read']['ads']} ad(s), {res['read']['headlines']} headlines, {res['read']['descriptions']} descriptions"]
    for ad in res["ads"]:
        out.append("")
        out.append(f"== {ad['name']} ({ad['platform']}): {len(ad['findings'])} finding(s)")
        for i, f in enumerate(ad["findings"], 1):
            out.append(f"  {i}. [{f['rule']}] \"{f['quote']}\"")
            out.append(f"     {f['message']} (source: {f['source']})")
            out.append(f"     Fix: {f['fix']}")
    if res["next_actions"]:
        out.append("")
        out.append("Next actions:")
        out += [f"  - {a}" for a in res["next_actions"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Check ad copy against platform specs and editorial rules; rewrite from your own words.")
    p.add_argument("input", nargs="?", help="JSON file: an ad, a list, or {\"ads\": [...]}")
    p.add_argument("--input", "--file", "-f", dest="input_flag", help="Same as the positional input (--file kept as an alias)")
    p.add_argument("--headline", "-H", action="append", help="Headline (repeatable)")
    p.add_argument("--description", "-d", action="append", help="Description / primary text (repeatable)")
    p.add_argument("--cta", default="")
    p.add_argument("--platform", "-p", default="google", help="google | meta | linkedin | tiktok | x")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    a = p.parse_args()
    path = a.input or a.input_flag
    try:
        if path:
            try:
                data = json.loads(Path(path).read_text(encoding="utf-8"))
            except FileNotFoundError:
                raise InputError(f"file not found: {path}")
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise InputError(f"{path} is not valid JSON ({e.__class__.__name__})")
            if isinstance(data, dict) and "ads" in data:
                data = data["ads"]
            ads = data if isinstance(data, list) else [data]
            if not ads:
                raise InputError(f"{path} holds no ads")
        elif a.headline or a.description:
            ads = [{"platform": a.platform, "headlines": a.headline or [], "descriptions": a.description or [], "cta": a.cta}]
        else:
            raise InputError("no input: give a JSON file or --headline/--description (see --help)")
        results = [check_ad(ad, i + 1) for i, ad in enumerate(ads)]
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)

    allf = sorted(((r["name"], f) for r in results for f in r["findings"]),
                  key=lambda x: PRIORITY.index(x[1]["rule"]) if x[1]["rule"] in PRIORITY else 99)
    res = {"verdict": "PASS" if not allf else f"FIX {len(allf)} issue{'s' if len(allf) != 1 else ''}",
           "read": {"ads": len(results), "headlines": sum(r["read"]["headlines"] for r in results),
                    "descriptions": sum(r["read"]["descriptions"] for r in results)},
           "ads": results, "next_actions": list(dict.fromkeys(f"{n}: {f['fix']}" for n, f in allf))[:3]}
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else render(res))
    sys.exit(1 if allf else 0)


if __name__ == "__main__":
    main()
