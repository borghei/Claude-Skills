#!/usr/bin/env python3
"""
Resume Matcher — score keyword match between a resume and a job description.

Usage:
    python3 resume_matcher.py resume.txt jd.txt
    python3 resume_matcher.py resume.txt jd.txt --format json --threshold 70

Exit codes: 0 coverage >= threshold, 1 coverage below threshold (findings),
2 unusable input (missing/unreadable/too short).
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path


STOPWORDS = {
    "a", "an", "and", "or", "but", "if", "while", "with", "at", "by", "for",
    "to", "of", "in", "on", "from", "as", "is", "are", "was", "were", "be",
    "been", "being", "have", "has", "had", "do", "does", "did", "will",
    "would", "should", "could", "may", "might", "must", "can", "shall",
    "the", "this", "that", "these", "those", "it", "its", "their", "our",
    "your", "his", "her", "they", "them", "we", "us", "you", "i", "me",
    "my", "mine", "ours", "yours", "theirs", "who", "whom", "what", "which",
    "when", "where", "why", "how", "all", "any", "both", "each", "few",
    "more", "most", "some", "such", "no", "nor", "not", "only", "own",
    "same", "so", "than", "too", "very", "s", "t", "just", "now", "also",
    "well", "etc",
}

# Words that look like generic JD filler — boring matches we down-weight
FILLER = {
    "experience", "experienced", "team", "teams", "work", "working", "ability",
    "skills", "skill", "responsibility", "responsibilities", "role", "roles",
    "position", "candidate", "candidates", "job", "company", "companies",
    "year", "years", "months", "month", "day", "days", "person", "people",
    "ideal", "great", "strong", "good", "excellent", "best", "looking",
    "join", "help", "ensure", "support",
    "hiring", "hire", "required", "require", "build", "run", "own", "write",
    "senior", "junior", "need", "needs", "seeking", "responsible", "including",
}


def stem(t: str) -> str:
    """Crude suffix strip so mentor/mentored/mentoring and API/APIs match (heuristic)."""
    for suf in ("ing", "ers", "ed", "er", "es", "s"):
        if t.endswith(suf) and len(t) - len(suf) >= 4:
            return t[: -len(suf)]
    return t


def tokenize(text: str) -> list:
    text = text.lower()
    text = re.sub(r"[^a-z0-9+#./\- ]", " ", text)
    raw = text.split()
    out = []
    for t in raw:
        t = t.strip(".-/")
        if not t:
            continue
        out.append(t)
        # Also emit hyphen-separated parts so "postgres-backed" still
        # contributes "postgres" and "backed" to keyword overlap.
        if "-" in t:
            for part in t.split("-"):
                part = part.strip(".-/")
                if part:
                    out.append(part)
    return out


def keyword_set(tokens: list) -> Counter:
    return Counter(
        t for t in tokens
        if len(t) > 1
        and t not in STOPWORDS
        and not t.isdigit()
    )


def score(resume_text: str, jd_text: str) -> dict:
    resume_tokens = tokenize(resume_text)
    jd_tokens = tokenize(jd_text)

    resume_kw = Counter()
    for k, v in keyword_set(resume_tokens).items():
        resume_kw[stem(k)] += v
        resume_kw[k] += v
    jd_kw = keyword_set(jd_tokens)

    # JD keywords that survive filler filter — these are what we score against
    jd_signal = Counter({k: v for k, v in jd_kw.items() if k not in FILLER})

    if len(jd_signal) < MIN_JD_KEYWORDS:
        return {"score": None, "kept": [], "missing": [], "resume_only": [],
                "note": f"Job description has {len(jd_signal)} distinct keyword(s); need at least {MIN_JD_KEYWORDS} to be a real job description."}

    # Weight each JD keyword by its JD frequency (capped to avoid one term dominating)
    weights = {k: min(v, 3) for k, v in jd_signal.items()}
    total_weight = sum(weights.values())

    kept_weight = sum(w for k, w in weights.items() if k in resume_kw or stem(k) in resume_kw)

    raw_score = (kept_weight / total_weight) * 100 if total_weight else 0

    kept = sorted(
        [k for k in jd_signal if k in resume_kw or stem(k) in resume_kw],
        key=lambda k: -weights[k],
    )
    missing = sorted(
        [k for k in jd_signal if k not in resume_kw and stem(k) not in resume_kw],
        key=lambda k: -weights[k],
    )
    resume_only = sorted(
        [k for k in resume_kw if k not in jd_signal and k not in FILLER],
        key=lambda k: -resume_kw[k],
    )[:30]

    return {
        "score": round(raw_score, 1),
        "kept": kept[:50],
        "missing": missing,
        "resume_only": resume_only,
        "jd_keywords": len(jd_signal),
        "weights": weights,
    }


MIN_JD_KEYWORDS = 5    # heuristic: fewer distinct keywords is not a real job description
MIN_JD_WORDS = 15      # heuristic: shorter text is not a job description
MIN_RESUME_WORDS = 20  # heuristic: shorter text is not a resume
DEFAULT_THRESHOLD = 70.0  # heuristic cut-off, not an ATS rule; override with --threshold


def jd_line_for(keyword: str, jd_text: str) -> str:
    for line in jd_text.splitlines():
        if keyword in tokenize(line) or keyword in [stem(t) for t in tokenize(line)]:
            return re.sub(r"\s+", " ", line).strip()[:160]
    return ""


def build_report(resume_text: str, jd_text: str, threshold: float, top: int) -> dict:
    r = score(resume_text, jd_text)
    if r["score"] is None:
        return {"verdict": "BLOCKED", "reason": r["note"], "findings": [], "score": None}
    findings = []
    for kw in r["missing"][:top]:
        quote = jd_line_for(kw, jd_text)
        findings.append({
            "keyword": kw,
            "jd_mentions": r["weights"][kw],
            "jd_quote": quote,
            "rule": "JD keyword absent from resume",
            "fix": (f"If you have done this, name '{kw}' in your Skills line and in one bullet "
                    f"(CAR: challenge, action using {kw}, measured result). If you have not, leave it out."),
        })
    below = r["score"] < threshold
    verdict = "FIX" if below else "PASS"
    actions = []
    if findings:
        actions.append(f"Cover the top missing keywords, if truthfully yours: {', '.join(f['keyword'] for f in findings[:3])}.")
    if below:
        actions.append(f"Coverage {r['score']}% is under the {threshold:g}% heuristic cut-off: re-run after edits.")
    return {
        "verdict": verdict,
        "coverage_percent": r["score"],
        "threshold_percent": threshold,
        "threshold_basis": "internal heuristic, not an ATS rule",
        "read": {"resume_words": len(tokenize(resume_text)), "jd_words": len(tokenize(jd_text)),
                 "jd_keywords_scored": r["jd_keywords"]},
        "kept": r["kept"],
        "missing_count": len(r["missing"]),
        "findings": findings,
        "next_actions": actions[:3],
    }


def render_human(rep: dict) -> str:
    if rep["verdict"] == "BLOCKED":
        return f"BLOCKED: {rep['reason']}"
    rd = rep["read"]
    out = [f"Read: resume {rd['resume_words']} tokens, job description {rd['jd_words']} tokens, "
           f"{rd['jd_keywords_scored']} JD keywords scored (filler words excluded)",
           f"Keyword coverage: {rep['coverage_percent']}% (cut-off {rep['threshold_percent']:g}%, {rep['threshold_basis']})",
           f"Matched: {', '.join(rep['kept'][:15]) or '(none)'}", ""]
    for f in rep["findings"]:
        out.append(f"- MISSING '{f['keyword']}' (x{f['jd_mentions']} in JD): \"{f['jd_quote']}\"")
        out.append(f"  Fix: {f['fix']}")
    if rep["missing_count"] > len(rep["findings"]):
        out.append(f"  ... {rep['missing_count'] - len(rep['findings'])} more missing (see --top / --format json)")
    if rep["next_actions"]:
        out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    out.append("")
    out.append("PASS" if rep["verdict"] == "PASS" else f"FIX {rep['missing_count']} missing keywords")
    return "\n".join(out)


def print_exit(msg: str):
    print(msg)
    raise SystemExit(2)


def read(path: str, label: str, minimum: int) -> str:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print_exit(f"BLOCKED: cannot read {label} '{path}': {exc.__class__.__name__}")
    if len(text.split()) < minimum:
        print_exit(f"BLOCKED: {label} '{path}' has {len(text.split())} words; need at least {minimum} to be a real {label}")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description="Keyword coverage of a resume against a job description, with a fix per missing keyword.")
    parser.add_argument("resume", help="Path to resume text file")
    parser.add_argument("jd", help="Path to job description text file")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help="coverage percent below which exit is 1 (default 70)")
    parser.add_argument("--top", type=int, default=10, help="max missing keywords to report with fixes (default 10)")
    args = parser.parse_args()
    if not (0 <= args.threshold <= 100):  # also rejects NaN
        print_exit(f"BLOCKED: --threshold must be between 0 and 100, got {args.threshold}")

    resume_text = read(args.resume, "resume", MIN_RESUME_WORDS)
    jd_text = read(args.jd, "job description", MIN_JD_WORDS)
    rep = build_report(resume_text, jd_text, args.threshold, args.top)

    if args.json or args.format == "json":
        print(json.dumps(rep, indent=2))
    else:
        print(render_human(rep))
    if rep["verdict"] == "BLOCKED":
        return 2
    return 1 if rep["verdict"] == "FIX" else 0


if __name__ == "__main__":
    sys.exit(main())
