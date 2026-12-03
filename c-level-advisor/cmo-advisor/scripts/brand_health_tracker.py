#!/usr/bin/env python3
"""Brand Health Tracker: check brand survey and share-of-voice data for gaps, declines and weak spots.

Reads a JSON file (or stdin with "-"). There is deliberately no composite 0-100 score: awareness,
NPS, share of voice and NRR use different units and a weighted blend would hide the weak one.
Instead the tool reports which metrics were read, which are missing, and findings that quote your values.

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
import argparse
import json
import sys

PCT = ["aided_awareness_pct", "unaided_awareness_pct", "brand_sentiment_positive_pct", "consideration_pct",
       "category_association_pct", "share_of_voice_pct", "referral_rate_pct", "repeat_purchase_pct"]
OTHER = ["nps", "social_engagement_rate", "nrr_pct", "search_volume_index"]
ALL = PCT + OTHER
DROP = {"aided_awareness_pct": 3, "unaided_awareness_pct": 3, "share_of_voice_pct": 3, "nps": 5,
        "consideration_pct": 3, "brand_sentiment_positive_pct": 3}  # heuristic: drop between last two periods worth acting on
RECALL_RATIO = 1 / 3  # heuristic: unaided below a third of aided = recognised but not recalled


class BadInput(Exception):
    pass


def load(path):
    try:
        raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as e:
        raise BadInput(f"cannot read {path}: {e.strerror}")
    if not raw.strip():
        raise BadInput("input is empty")
    try:
        return json.loads(raw)
    except ValueError as e:
        raise BadInput(f"not valid JSON: {e}")


def val(d, k, where):
    v = d.get(k)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise BadInput(f"{where}{k} must be a number, got {v!r}")
    if k in PCT and not 0 <= v <= 100:
        raise BadInput(f"{where}{k} must be 0-100, got {v:g}")
    if k == "nps" and not -100 <= v <= 100:
        raise BadInput(f"{where}nps must be -100 to 100, got {v:g}")
    return v


def label(k):
    return k.replace("_pct", "").replace("_", " ")


def analyse(data):
    if not isinstance(data, dict):
        raise BadInput("top level must be a JSON object of brand metrics")
    m = {k: val(data, k, "") for k in ALL}
    got = {k: v for k, v in m.items() if v is not None}
    if not got:
        raise BadInput("no recognised brand metrics found (expected e.g. aided_awareness_pct, nps, share_of_voice_pct)")
    comps = data.get("competitors") or []
    if not isinstance(comps, list):
        raise BadInput("'competitors' must be a list")
    crow = []
    for i, c in enumerate(comps):
        if not isinstance(c, dict) or not isinstance(c.get("name"), str):
            raise BadInput(f"competitors[{i}] needs a text 'name'")
        crow.append({"name": c["name"], "sov": val(c, "share_of_voice_pct", c["name"] + "."),
                     "awareness": val(c, "aided_awareness_pct", c["name"] + ".")})
    hist = data.get("historical") or []
    if not isinstance(hist, list):
        raise BadInput("'historical' must be a list")
    hrows = []
    for i, h in enumerate(hist):
        if not isinstance(h, dict):
            raise BadInput(f"historical[{i}] must be an object")
        hrows.append({"period": str(h.get("period", f"#{i + 1}")), **{k: val(h, k, f"historical[{i}].") for k in ALL}})
    if m["aided_awareness_pct"] is not None and m["unaided_awareness_pct"] is not None and m["unaided_awareness_pct"] > m["aided_awareness_pct"]:
        raise BadInput(f"unaided awareness {m['unaided_awareness_pct']:g}% exceeds aided {m['aided_awareness_pct']:g}%: impossible, check the survey columns")
    sov_total = (m["share_of_voice_pct"] or 0) + sum(c["sov"] or 0 for c in crow)
    if sov_total > 100.5:
        raise BadInput(f"share of voice sums to {sov_total:g}% across you and competitors: must be <= 100")

    F = []

    def add(rule, quote, threshold, fix, weight):
        F.append({"rule": rule, "quote": quote, "threshold": threshold, "fix": fix, "weight": weight})

    a, u = m["aided_awareness_pct"], m["unaided_awareness_pct"]
    if a and u is not None and a > 0 and u / a < RECALL_RATIO:
        target = round(a * RECALL_RATIO)
        add("recognised-not-recalled", f"Aided awareness {a:g}% vs unaided {u:g}% (ratio {u / a:.2f})",
            f"unaided/aided < {RECALL_RATIO:.2f} (heuristic)",
            f"Buyers know the name but do not think of it first. Set a goal of {target}% unaided next survey and tie each campaign to the category phrase you want to own.", a - u)
    cons = m["consideration_pct"]
    if a and cons is not None and cons < a / 2:
        add("awareness-not-converting", f"Consideration {cons:g}% vs aided awareness {a:g}%",
            "consideration < half of aided awareness (heuristic)",
            f"Aware buyers are not shortlisting you. Interview 5 aware non-considerers and fix the top reason; goal {round(a / 2)}% consideration.", a - cons)
    sov = m["share_of_voice_pct"]
    if sov is not None and crow:
        top = max((c for c in crow if c["sov"] is not None), key=lambda c: c["sov"], default=None)
        if top and top["sov"] > sov:
            add("share-of-voice-behind", f"Your share of voice {sov:g}% vs {top['name']} {top['sov']:g}%",
                "own SOV below the leading listed competitor",
                f"Close {top['sov'] - sov:g} points: your SOV would need to rise {top['sov'] / sov:.1f}x to match {top['name']}; pick the one topic and channel where you can out-publish them." if sov else f"You have 0% SOV vs {top['name']} {top['sov']:g}%: pick one channel and one topic to publish on weekly.", top["sov"] - sov)
        for c in crow:
            if c["awareness"] is not None and a is not None and c["awareness"] > a + 20:
                add("awareness-gap", f"{c['name']} aided awareness {c['awareness']:g}% vs yours {a:g}%",
                    "competitor more than 20 points ahead (heuristic)",
                    f"Prioritise reach in the segments where {c['name']} is named and you are not; goal: close to {a + 10:g}% within two survey waves.", c["awareness"] - a)
    nrr = m["nrr_pct"]
    if nrr is not None and nrr < 100:
        add("net-revenue-retention-below-100", f"NRR {nrr:g}%", "NRR < 100% means the installed base shrinks before new sales (definition)",
            f"Gain {100 - nrr:g} points from expansion or churn reduction before adding brand spend for new logos.", 100 - nrr)
    nps = m["nps"]
    if nps is not None and nps < 0:
        add("negative-nps", f"NPS {nps:g}", "NPS < 0: more detractors than promoters (definition)",
            "Read the detractor comments, rank the top 3 themes, and fix the top one before the next survey.", -nps)
    if len(hrows) >= 2:
        prev, last = hrows[-2], hrows[-1]
        for k, th in DROP.items():
            if prev.get(k) is not None and last.get(k) is not None and prev[k] - last[k] >= th:
                add("declining", f"{label(k)} fell from {prev[k]:g} ({prev['period']}) to {last[k]:g} ({last['period']})",
                    f"drop >= {th} points between the last two periods (heuristic)",
                    f"Find what changed between {prev['period']} and {last['period']} (campaign stop, competitor launch, survey sample); goal: back to {prev[k]:g} next period.", prev[k] - last[k])
    F.sort(key=lambda f: -f["weight"])
    missing = [k for k in ALL if m[k] is None]
    return {"read": {"metrics_read": sorted(got), "metrics_missing": missing, "competitors": len(crow), "periods": len(hrows)},
            "metrics": got, "competitors": crow, "findings": F, "next_actions": [f["fix"] for f in F[:3]],
            "note": "No composite score: the metrics use different units, so a blended number would not be comparable."}


def render(res):
    r = res["read"]
    out = ["BRAND HEALTH", f"Read: {len(r['metrics_read'])} of {len(ALL)} metrics, {r['competitors']} competitors, {r['periods']} historical periods",
           "Not measured (not scored as zero): " + (", ".join(label(k) for k in r["metrics_missing"]) or "none"), "",
           "| Metric | Value |", "|---|---|"]
    out += [f"| {label(k)} | {v:g} |" for k, v in res["metrics"].items()]
    if res["findings"]:
        out += ["", "FINDINGS"]
        for i, f in enumerate(res["findings"], 1):
            out += [f"{i}. [{f['rule']}] {f['quote']}", f"   Rule: {f['threshold']}", f"   Fix: {f['fix']}"]
        out += ["", "NEXT ACTIONS"] + [f"{i}. {x}" for i, x in enumerate(res["next_actions"], 1)]
        out += ["", f"FIX {len(res['findings'])} issue(s)"]
    else:
        out += ["", "PASS: no findings on the metrics supplied"]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Check brand health survey data for gaps, declines and weak spots.",
                                 epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("input", nargs="?", help="JSON file, or - for stdin")
    ap.add_argument("--input", "-i", dest="input_opt", help="same as the positional argument")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    path = a.input_opt or a.input
    try:
        if not path:
            raise BadInput("no input file given (pass a JSON file or - for stdin)")
        res = analyse(load(path))
    except BadInput as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.json or a.format == "json" else render(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
