#!/usr/bin/env python3
"""Narrative Consistency Checker - find contradictions between two or more communications.

Reads two or more texts (investor update, all-hands deck, careers page ...) and reports:
  * topic contradictions: one text uses a positive signal phrase, another a negative one
    on the same topic (internal phrase list, a heuristic);
  * metric conflicts: the same named metric given with different values;
  * tone gaps: one text reads optimistic, another cautious or urgent (heuristic).
Every finding quotes the sentences involved and gives a concrete fix.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 narrative_consistency_checker.py investor_update.txt allhands.txt
    python3 narrative_consistency_checker.py --texts a.txt b.txt c.txt --format json
    python3 narrative_consistency_checker.py --text1 "..." --text2 "..."
"""

import argparse
import json
import os
import re
import sys

MIN_WORDS = 15

# (topic, positive phrases, negative phrases) - internal heuristic list, not an external benchmark
CONTRADICTION_SIGNALS = [
    ("Growth strategy",
     ["efficient growth", "capital efficient", "disciplined spending", "cost reduction", "cutting costs", "lean"],
     ["hiring aggressively", "aggressive expansion", "rapid growth", "scaling fast", "doubling the team", "massive investment"]),
    ("Revenue health",
     ["strong pipeline", "accelerating revenue", "exceeding targets", "beating plan", "record quarter"],
     ["sales struggling", "missed targets", "pipeline thin", "below forecast", "revenue miss", "underperforming"]),
    ("Team stability",
     ["world-class team", "strong culture", "low turnover", "talent magnet", "best team"],
     ["high turnover", "hiring challenges", "attrition", "retention issues", "people leaving", "morale issues"]),
    ("Market position",
     ["market leader", "dominant position", "winning", "category leader", "outpacing competitors"],
     ["competitive threat", "losing deals", "market share declining", "competitive pressure", "behind competitors"]),
    ("Financial health",
     ["strong runway", "well capitalized", "financially healthy", "cash positive"],
     ["runway concerns", "need to raise", "burn rate high", "cash tight", "bridge round", "extending runway"]),
    ("Product status",
     ["product-market fit", "customers love", "high nps", "strong adoption", "product led"],
     ["product issues", "churn increasing", "feature gaps", "product behind", "customers frustrated", "nps declining"]),
]

TONE_SIGNALS = {
    "optimistic": ["excited", "thrilled", "incredible", "amazing", "outstanding", "breakthrough", "record", "transformative", "revolutionary"],
    "cautious": ["challenging", "headwinds", "adjusting", "recalibrating", "pivoting", "concerned", "uncertain"],
    "urgent": ["critical", "immediately", "crisis", "emergency", "urgent", "deadline"],
}
MIN_TONE_HITS = 2

METRIC_RE = re.compile(
    r"\b(runway|arr|mrr|revenue|headcount|burn|churn|nrr|customers|employees|cash)\b"
    r"[^.\n\d$€£]{0,25}?"
    r"([$€£]?\d[\d,]*(?:\.\d+)?\s?(?:%|[kmb]\b|months?\b|years?\b)?)", re.I)


def phrase_re(p):
    return re.compile(r"(?<![\w-])" + re.escape(p) + r"(?![\w-])", re.I)


def sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p.strip()]


def find_phrase(sents, phrase):
    rx = phrase_re(phrase)
    for s in sents:
        if rx.search(s):
            return s
    return None


def analyze(label, text):
    sents = sentences(text)
    words = re.findall(r"\w+", text)
    signals = []
    for topic, pos, neg in CONTRADICTION_SIGNALS:
        for side, phrases in (("positive", pos), ("negative", neg)):
            for ph in phrases:
                s = find_phrase(sents, ph)
                if s:
                    signals.append({"topic": topic, "side": side, "phrase": ph, "sentence": s})
    metrics = []
    for s in sents:
        for m in METRIC_RE.finditer(s):
            metrics.append({"metric": m.group(1).lower(), "value": m.group(2).strip(), "sentence": s})
    tone_hits = {}
    for tone, kws in TONE_SIGNALS.items():
        hits = [k for k in kws if phrase_re(k).search(text)]
        if hits:
            tone_hits[tone] = hits
    tone = "neutral"
    if tone_hits:
        best = max(tone_hits, key=lambda t: len(tone_hits[t]))
        if len(tone_hits[best]) >= MIN_TONE_HITS:
            tone = best
    return {"label": label, "words": len(words), "signals": signals, "metrics": metrics,
            "tone": tone, "tone_hits": tone_hits}


def norm_value(v):
    return re.sub(r"[\s,]", "", v.lower())


def compare(docs):
    findings = []
    for i in range(len(docs)):
        for j in range(i + 1, len(docs)):
            a, b = docs[i], docs[j]
            for topic, _, _ in CONTRADICTION_SIGNALS:
                for sa, sb in (("positive", "negative"), ("negative", "positive")):
                    xs = [s for s in a["signals"] if s["topic"] == topic and s["side"] == sa]
                    ys = [s for s in b["signals"] if s["topic"] == topic and s["side"] == sb]
                    if xs and ys:
                        x, y = xs[0], ys[0]
                        findings.append({
                            "kind": "contradiction", "severity": "HIGH", "topic": topic,
                            "rule": "positive and negative signal phrases on the same topic (internal phrase list)",
                            "quotes": [{"doc": a["label"], "text": x["sentence"]},
                                       {"doc": b["label"], "text": y["sentence"]}],
                            "fix": (f"Make {a['label']} and {b['label']} state one {topic.lower()} fact. Rewrite "
                                    f"\"{x['phrase']}\" in {a['label']} or \"{y['phrase']}\" in {b['label']}; "
                                    f"if both are true, add the reconciling number or timeframe to both."),
                        })
                        break
            seen = set()
            for ma in a["metrics"]:
                for mb in b["metrics"]:
                    if ma["metric"] == mb["metric"] and norm_value(ma["value"]) != norm_value(mb["value"]):
                        key = (ma["metric"], norm_value(ma["value"]), norm_value(mb["value"]))
                        if key in seen:
                            continue
                        seen.add(key)
                        findings.append({
                            "kind": "metric-conflict", "severity": "HIGH", "topic": ma["metric"],
                            "rule": "same metric name, different value (check both refer to the same period)",
                            "quotes": [{"doc": a["label"], "text": ma["sentence"]},
                                       {"doc": b["label"], "text": mb["sentence"]}],
                            "fix": (f"Use one {ma['metric']} figure: {ma['value']} in {a['label']} vs {mb['value']} in "
                                    f"{b['label']}. Pick the source-of-truth number and label the period in both."),
                        })
            ta, tb = a["tone"], b["tone"]
            if ta != tb and "neutral" not in (ta, tb) and "optimistic" in (ta, tb):
                opt, other = (a, b) if ta == "optimistic" else (b, a)
                findings.append({
                    "kind": "tone-gap", "severity": "MEDIUM", "topic": "tone",
                    "rule": f"one text optimistic, one {other['tone']} (>= {MIN_TONE_HITS} tone words each; heuristic)",
                    "quotes": [{"doc": opt["label"], "text": "tone words: " + ", ".join(opt["tone_hits"]["optimistic"])},
                               {"doc": other["label"], "text": "tone words: " + ", ".join(other["tone_hits"][other["tone"]])}],
                    "fix": (f"Add to {opt['label']} one sentence naming the challenge {other['label']} states "
                            f"(\"{', '.join(other['tone_hits'][other['tone']][:2])}\"), or soften the superlatives."),
                })
    return findings


def render_text(res):
    out = ["NARRATIVE CONSISTENCY CHECK", ""]
    out.append("Read: " + "; ".join(f"{d['label']} ({d['words']} words, {d['signals']} topic signals, "
                                    f"{d['metrics']} metrics, tone {d['tone']})" for d in res["documents"]))
    out.append("")
    for n, f in enumerate(res["findings"], 1):
        out.append(f"{n}. [{f['severity']}] {f['kind']}: {f['topic']}")
        out.append(f"   rule: {f['rule']}")
        for q in f["quotes"]:
            out.append(f"   {q['doc']}: \"{q['text']}\"")
        out.append(f"   fix: {f['fix']}")
    if res["findings"]:
        out.append("")
        out.append("NEXT ACTIONS")
        for k, a in enumerate(res["next_actions"], 1):
            out.append(f"  {k}. {a}")
    out.append("")
    out.append(res["verdict"])
    return "\n".join(out)


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def main():
    ap = argparse.ArgumentParser(description="Check communications for narrative contradictions")
    ap.add_argument("files", nargs="*", help="text files to compare (2+)")
    ap.add_argument("--texts", nargs="+", help="text files to compare (2+); same as positional")
    ap.add_argument("--text1", help="first text as a string")
    ap.add_argument("--text2", help="second text as a string")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format

    items = []
    for path in (args.files or []) + (args.texts or []):
        try:
            with open(path, encoding="utf-8") as fh:
                items.append((os.path.basename(path), fh.read()))
        except (OSError, UnicodeDecodeError) as exc:
            die(f"cannot read {path}: {exc.__class__.__name__}")
    if args.text1 is not None or args.text2 is not None:
        items += [("Text 1", args.text1 or ""), ("Text 2", args.text2 or "")]
    if len(items) < 2:
        die("need at least 2 texts (files, --texts, or --text1 and --text2)")
    for label, text in items:
        n = len(re.findall(r"\w+", text))
        if n < MIN_WORDS:
            die(f"{label} has {n} words; need at least {MIN_WORDS} to compare")

    docs = [analyze(l, t) for l, t in items]
    if not any(d["signals"] or d["metrics"] for d in docs):
        die("nothing to compare: no topic signal phrases or named metrics (runway, ARR, churn, ...) found in any text")
    findings = compare(docs)
    ranked = sorted(findings, key=lambda f: 0 if f["severity"] == "HIGH" else 1)
    actions = [f["fix"] for f in ranked[:3]]
    if findings:
        verdict = f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    else:
        verdict = "PASS: no contradictions found among the phrases and metrics this tool knows (not proof of consistency)"
    res = {"verdict": verdict, "documents": [
        {"label": d["label"], "words": d["words"], "signals": len(d["signals"]), "metrics": len(d["metrics"]),
         "tone": d["tone"]} for d in docs],
        "findings": findings, "next_actions": actions}
    print(json.dumps(res, indent=2) if fmt == "json" else render_text(res))
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
