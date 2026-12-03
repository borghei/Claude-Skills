#!/usr/bin/env python3
"""Rank customers by churn risk from health, usage, support, sentiment and contract data.

Each of seven signals is scored 0-100 from the columns you supply. A signal whose
columns are absent is reported as missing and left out; the weights of the
remaining signals are renormalised. A customer with fewer than 3 usable
signals is reported as INSUFFICIENT DATA, never scored.

The signal weights, bucket cut-offs and tier boundaries are an internal
heuristic, not a validated model. Backtest them against your own renewals
before using the tiers to forecast.

Usage:
    python3 scripts/churn_predictor.py assets/sample_churn.csv --today 2026-12-01
    python3 scripts/churn_predictor.py customers.json --format json --horizon 90

Exit codes: 0 no High/Critical customers, 1 any High/Critical or insufficient
data, 2 unusable input.
"""

import argparse
import csv
import json
import os
import sys
from datetime import datetime

WEIGHTS = {  # internal heuristic
    "health_trend": 0.25, "usage_decline": 0.20, "support_severity": 0.15,
    "nps_sentiment": 0.15, "engagement_drop": 0.10, "contract_proximity": 0.10,
    "executive_change": 0.05,
}
TIERS = [(25, "Low"), (50, "Moderate"), (75, "High"), (101, "Critical")]  # heuristic
MIN_SIGNALS = 3
FIXES = {
    "health_trend": "Re-run the health review this week and name the dimension that dropped; open the matching playbook.",
    "usage_decline": "Pull usage by team, run a training session for the idle seats, and set a seat-adoption target with the customer.",
    "support_severity": "Agree a resolution date for each open ticket with Support and brief the customer's sponsor on it.",
    "nps_sentiment": "Call the respondent within 48 hours; log the root cause and one commitment.",
    "engagement_drop": "Reschedule the missed meetings with the executive sponsor and shorten the agenda to one decision.",
    "contract_proximity": "Start the renewal conversation now: send a value recap and propose terms.",
    "executive_change": "Request an intro to the new sponsor within 5 business days and refresh the business case.",
}


class InputError(Exception):
    pass


def load_rows(path):
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            if ext == ".json":
                data = json.load(f)
                if isinstance(data, dict):
                    data = data.get("customers", [data])
            elif ext == ".csv":
                data = list(csv.DictReader(f))
            else:
                raise InputError(f"unsupported file type '{ext}' (use .csv or .json)")
    except (json.JSONDecodeError, UnicodeDecodeError, csv.Error) as e:
        raise InputError(f"cannot parse {path}: {e}")
    if not isinstance(data, list) or not data or not all(isinstance(r, dict) for r in data):
        raise InputError(f"{path} holds no customer records (expected a non-empty list of objects/rows)")
    return data


def num(row, *keys):
    """First present numeric value among keys, as (value, key); (None, None) if absent."""
    for k in keys:
        raw = row.get(k)
        if raw is None or str(raw).strip() == "":
            continue
        try:
            return float(str(raw).replace("$", "").replace(",", "").replace("%", "").strip()), k
        except ValueError:
            continue
    return None, None


def parse_date(v):
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(v).strip(), fmt)
        except ValueError:
            pass
    return None


def s_health(r, today, horizon):
    cur, _ = num(r, "health_score", "current_health")
    if cur is None:
        return None
    prev, _ = num(r, "previous_health", "prior_health")
    q = f"health_score={cur:g}" + (f", previous_health={prev:g}" if prev is not None else " (no previous value; trend unknown)")
    improving = prev is None or cur >= prev
    if cur >= 80:
        return (5 if improving else 15), q
    if cur >= 60:
        return (30 if improving else 50), q
    return (75 if cur >= 40 else 95), q


def s_usage(r, today, horizon):
    cur, _ = num(r, "current_usage", "active_users")
    prev, _ = num(r, "previous_usage", "prior_active_users")
    lic, _ = num(r, "licensed_seats", "licenses")
    parts, risk, quote = 0, 0, []
    if cur is not None and lic and lic > 0:
        ad = cur / lic * 100
        quote.append(f"{cur:g} of {lic:g} seats active ({ad:.0f}%)")
        risk += 50 if ad < 30 else 30 if ad < 50 else 15 if ad < 70 else 0
        parts += 1
    if cur is not None and prev and prev > 0:
        ch = (cur - prev) / prev * 100
        quote.append(f"usage {prev:g} -> {cur:g} ({ch:+.0f}%)")
        risk += 40 if ch < -30 else 25 if ch < -15 else 10 if ch < 0 else 0
        parts += 1
    return (min(risk, 100), "; ".join(quote)) if parts else None


def s_support(r, today, horizon):
    t, _ = num(r, "open_tickets")
    e, _ = num(r, "escalations")
    d, _ = num(r, "avg_resolution_days")
    if t is None and e is None and d is None:
        return None
    risk, q = 0, []
    if t is not None:
        q.append(f"open_tickets={t:g}")
        risk += 40 if t > 10 else 25 if t > 5 else 10 if t > 2 else 0
    if e is not None:
        q.append(f"escalations={e:g}")
        risk += 40 if e > 3 else 25 if e > 1 else 10 if e > 0 else 0
    if d is not None:
        q.append(f"avg_resolution_days={d:g}")
        risk += 20 if d > 7 else 10 if d > 3 else 0
    return min(risk, 100), ", ".join(q)


def s_nps(r, today, horizon):
    n, k = num(r, "nps", "nps_score")
    if n is None or not 0 <= n <= 10:
        return None
    sc = 5 if n >= 9 else 20 if n >= 7 else 50 if n >= 5 else 75 if n >= 3 else 95
    return sc, f"{k}={n:g} (0-10 rating)"


def s_engage(r, today, horizon):
    att, _ = num(r, "meetings_attended", "meetings")
    sch, _ = num(r, "meetings_scheduled", "total_meetings")
    resp, _ = num(r, "avg_response_days", "response_time")
    risk, q, parts = 0, [], 0
    if sch is not None and att is not None:
        parts += 1
        if sch > 0:
            rate = att / sch
            q.append(f"attended {att:g} of {sch:g} meetings ({rate:.0%})")
            risk += 50 if rate < 0.5 else 25 if rate < 0.75 else 0
        else:
            q.append("no meetings scheduled")
            risk += 30
    if resp is not None:
        parts += 1
        q.append(f"avg_response_days={resp:g}")
        risk += 40 if resp > 7 else 20 if resp > 3 else 0
    return (min(risk, 100), ", ".join(q)) if parts else None


def s_contract(r, today, horizon):
    raw = r.get("renewal_date") or r.get("contract_end")
    d = parse_date(raw) if raw else None
    if not d:
        return None
    days = (d - today).days
    sc = 95 if days < 0 else 80 if days <= 30 else 60 if days <= 60 else 40 if days <= 90 else 20 if days <= horizon else 5
    return sc, f"renewal {str(raw).strip()} ({days} days from {today:%Y-%m-%d})"


def s_executive(r, today, horizon):
    raw = r.get("executive_change", r.get("sponsor_change"))
    if raw is None or str(raw).strip() == "":
        return None
    yes = str(raw).strip().lower() in ("true", "1", "yes")
    return (80 if yes else 0), f"executive_change={str(raw).strip()}"


SIGNALS = {"health_trend": s_health, "usage_decline": s_usage, "support_severity": s_support,
           "nps_sentiment": s_nps, "engagement_drop": s_engage, "contract_proximity": s_contract,
           "executive_change": s_executive}


def predict(r, today, horizon):
    name = r.get("customer_name") or r.get("name") or r.get("account") or "(unnamed)"
    got, missing = {}, []
    for sig, fn in SIGNALS.items():
        out = fn(r, today, horizon)
        if out is None:
            missing.append(sig)
        else:
            got[sig] = out
    res = {"customer_name": name, "arr": r.get("arr") or r.get("revenue") or None,
           "renewal_date": r.get("renewal_date") or r.get("contract_end") or None,
           "signals_read": len(got), "signals_missing": missing, "findings": []}
    if len(got) < MIN_SIGNALS:
        res.update(churn_risk=None, risk_tier="Insufficient data")
        res["findings"].append({"signal": "coverage", "quote": f"{len(got)} of {len(SIGNALS)} signals usable",
                                "rule": f"needs at least {MIN_SIGNALS} signals (internal heuristic)",
                                "fix": "Add columns for: " + ", ".join(missing)})
        return res
    wsum = sum(WEIGHTS[s] for s in got)
    risk = round(sum(got[s][0] * WEIGHTS[s] for s in got) / wsum, 1)
    res["churn_risk"] = risk
    res["risk_tier"] = next(t for hi, t in TIERS if risk < hi)
    res["signal_scores"] = {s: got[s][0] for s in got}
    for s, (sc, q) in sorted(got.items(), key=lambda kv: kv[1][0], reverse=True):
        if sc >= 50 and len(res["findings"]) < 3:
            res["findings"].append({"signal": s, "score": sc, "quote": q,
                                    "rule": f"{s} scores {sc} (>= 50 is a top risk; internal heuristic)", "fix": FIXES[s]})
    return res


def at_risk_arr(results):
    tot = 0.0
    for r in results:
        if r["risk_tier"] in ("High", "Critical"):
            v, _ = num({"a": r["arr"]}, "a")
            tot += v or 0
    return tot


def next_actions(results):
    acts = []
    for r in sorted((r for r in results if r["churn_risk"] is not None), key=lambda r: -r["churn_risk"]):
        if r["risk_tier"] in ("High", "Critical") and r["findings"]:
            acts.append(f"{r['customer_name']} ({r['risk_tier']}, {r['churn_risk']}): {r['findings'][0]['fix']}")
    for r in results:
        if r["risk_tier"] == "Insufficient data":
            acts.append(f"{r['customer_name']}: {r['findings'][0]['fix']}")
    return acts[:3]


def render_text(results, horizon, today):
    L = [f"Read {len(results)} customer(s); horizon {horizon} days; as of {today:%Y-%m-%d}.", ""]
    order = sorted(results, key=lambda r: -(r["churn_risk"] if r["churn_risk"] is not None else 101))
    for r in order:
        sc = "n/a" if r["churn_risk"] is None else f"{r['churn_risk']}/100"
        L.append(f"[{r['risk_tier'].upper()}] {r['customer_name']}  risk {sc}  ARR {r['arr'] or 'not given'}  (signals read {r['signals_read']}/{len(SIGNALS)})")
        if r["signals_missing"] and r["churn_risk"] is not None:
            L.append("    missing: " + ", ".join(r["signals_missing"]))
        for f in r["findings"]:
            L.append(f"    - {f['signal']}: {f['quote']} ({f['rule']})")
            L.append(f"      Fix: {f['fix']}")
    arr = at_risk_arr(results)
    if arr:
        L += ["", f"ARR in High/Critical tiers: {arr:,.0f}"]
    acts = next_actions(results)
    if acts:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(acts, 1)]
    bad = [r for r in results if r["risk_tier"] in ("High", "Critical", "Insufficient data")]
    L += ["", f"FIX {len(bad)} account(s)" if bad else "PASS: no High or Critical churn risk"]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Rank customers by churn risk from supplied signals.")
    p.add_argument("input", nargs="?", help="CSV or JSON file of customers")
    p.add_argument("--input", "--data", dest="input_opt", help="same as the positional argument")
    p.add_argument("--horizon", type=int, default=90, help="renewal horizon in days (default 90)")
    p.add_argument("--today", help="as-of date YYYY-MM-DD (default: today)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    path = a.input_opt or a.input
    try:
        if not path:
            raise InputError("no input file given")
        if a.horizon <= 0:
            raise InputError("--horizon must be a positive number of days")
        today = datetime.now()
        if a.today:
            today = parse_date(a.today)
            if not today:
                raise InputError("--today must be YYYY-MM-DD")
        results = [predict(r, today, a.horizon) for r in load_rows(path)]
        if all(r["signals_read"] == 0 for r in results):
            raise InputError("no recognised churn columns found; expected some of: health_score, active_users, licensed_seats, open_tickets, nps, meetings_attended, renewal_date, executive_change")
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    bad = [r for r in results if r["risk_tier"] in ("High", "Critical", "Insufficient data")]
    if fmt == "json":
        print(json.dumps({"verdict": "FIX" if bad else "PASS", "as_of": f"{today:%Y-%m-%d}", "horizon_days": a.horizon,
                          "results": results, "next_actions": next_actions(results)}, indent=2))
    else:
        print(render_text(results, a.horizon, today))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
