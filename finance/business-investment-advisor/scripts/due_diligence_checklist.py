#!/usr/bin/env python3
"""
Due Diligence Checklist Generator

Generates a due diligence checklist for an investment target, customised by
company type, stage and cheque size (all three are required, none is
defaulted). With --score-file (JSON {"item_id": score 0-10}) it scores the
checklist, reports unscored and weak items, and refuses a verdict when too
little has been scored. Category weights and score bands are internal
heuristics, not a published standard.

Exit codes: 0 checklist generated / no findings, 1 findings in a scored
checklist, 2 unusable input.

Usage:
    python3 due_diligence_checklist.py --type saas --stage series-a --amount 500000
    python3 due_diligence_checklist.py --type saas --stage series-a --amount 500000 --score-file scores.json
    python3 due_diligence_checklist.py --type hardware --stage seed --amount 80000 --format json
"""

import argparse
import json
import math
import sys
from typing import Any, Dict, List, Optional


# Due diligence categories with items, weights, and applicability
DD_CATEGORIES = {
    "financial": {
        "weight": 0.25,
        "label": "Financial Due Diligence",
        "items": [
            {"id": "fin_01", "item": "Historical financial statements (P&L, BS, CF) - 3 years", "priority": "high", "min_stage": "seed"},
            {"id": "fin_02", "item": "Revenue recognition policy and audit trail", "priority": "high", "min_stage": "series-a"},
            {"id": "fin_03", "item": "Unit economics validation (LTV, CAC, margins)", "priority": "high", "min_stage": "seed"},
            {"id": "fin_04", "item": "Cash flow projections and burn rate analysis", "priority": "high", "min_stage": "seed"},
            {"id": "fin_05", "item": "Cap table review and dilution modeling", "priority": "high", "min_stage": "seed"},
            {"id": "fin_06", "item": "Accounts receivable aging and collectability", "priority": "medium", "min_stage": "series-a"},
            {"id": "fin_07", "item": "Debt schedule and covenant compliance", "priority": "medium", "min_stage": "series-a"},
            {"id": "fin_08", "item": "Tax returns and compliance history", "priority": "medium", "min_stage": "series-a"},
            {"id": "fin_09", "item": "Working capital analysis", "priority": "medium", "min_stage": "series-b"},
            {"id": "fin_10", "item": "Audit opinion and management letter review", "priority": "low", "min_stage": "series-b"},
        ],
    },
    "commercial": {
        "weight": 0.20,
        "label": "Commercial Due Diligence",
        "items": [
            {"id": "com_01", "item": "Customer concentration analysis (top 10 customers)", "priority": "high", "min_stage": "seed"},
            {"id": "com_02", "item": "Customer reference calls (minimum 5)", "priority": "high", "min_stage": "series-a"},
            {"id": "com_03", "item": "Market size validation (TAM/SAM/SOM)", "priority": "high", "min_stage": "seed"},
            {"id": "com_04", "item": "Competitive landscape mapping", "priority": "high", "min_stage": "seed"},
            {"id": "com_05", "item": "Sales pipeline and conversion funnel analysis", "priority": "medium", "min_stage": "series-a"},
            {"id": "com_06", "item": "Pricing strategy and competitive positioning", "priority": "medium", "min_stage": "seed"},
            {"id": "com_07", "item": "Customer churn analysis and NPS/CSAT data", "priority": "high", "min_stage": "series-a"},
            {"id": "com_08", "item": "Channel partner and distribution analysis", "priority": "low", "min_stage": "series-b"},
            {"id": "com_09", "item": "Contract terms and renewal rate analysis", "priority": "medium", "min_stage": "series-a"},
        ],
    },
    "technical": {
        "weight": 0.15,
        "label": "Technical Due Diligence",
        "items": [
            {"id": "tech_01", "item": "Architecture review and scalability assessment", "priority": "high", "min_stage": "seed"},
            {"id": "tech_02", "item": "Code quality and technical debt assessment", "priority": "medium", "min_stage": "series-a"},
            {"id": "tech_03", "item": "Security posture and vulnerability assessment", "priority": "high", "min_stage": "series-a"},
            {"id": "tech_04", "item": "Infrastructure and DevOps maturity", "priority": "medium", "min_stage": "series-a"},
            {"id": "tech_05", "item": "Data architecture and privacy compliance", "priority": "high", "min_stage": "seed"},
            {"id": "tech_06", "item": "Third-party dependency and vendor lock-in risk", "priority": "medium", "min_stage": "series-a"},
            {"id": "tech_07", "item": "Disaster recovery and business continuity plans", "priority": "low", "min_stage": "series-b"},
            {"id": "tech_08", "item": "Product roadmap feasibility assessment", "priority": "medium", "min_stage": "seed"},
        ],
    },
    "legal": {
        "weight": 0.15,
        "label": "Legal Due Diligence",
        "items": [
            {"id": "leg_01", "item": "Corporate structure and formation documents", "priority": "high", "min_stage": "seed"},
            {"id": "leg_02", "item": "IP ownership and assignment agreements", "priority": "high", "min_stage": "seed"},
            {"id": "leg_03", "item": "Material contracts review", "priority": "high", "min_stage": "series-a"},
            {"id": "leg_04", "item": "Employment agreements and non-competes", "priority": "medium", "min_stage": "series-a"},
            {"id": "leg_05", "item": "Pending or threatened litigation", "priority": "high", "min_stage": "seed"},
            {"id": "leg_06", "item": "Regulatory compliance assessment", "priority": "medium", "min_stage": "series-a"},
            {"id": "leg_07", "item": "Option pool and equity incentive plan review", "priority": "medium", "min_stage": "seed"},
            {"id": "leg_08", "item": "Insurance coverage adequacy", "priority": "low", "min_stage": "series-b"},
        ],
    },
    "team": {
        "weight": 0.15,
        "label": "Team & Organization",
        "items": [
            {"id": "team_01", "item": "Founder/CEO background and reference checks", "priority": "high", "min_stage": "seed"},
            {"id": "team_02", "item": "Key personnel identification and retention risk", "priority": "high", "min_stage": "seed"},
            {"id": "team_03", "item": "Organizational chart and key role gaps", "priority": "medium", "min_stage": "series-a"},
            {"id": "team_04", "item": "Compensation benchmarking and equity allocation", "priority": "medium", "min_stage": "series-a"},
            {"id": "team_05", "item": "Culture assessment and employee satisfaction", "priority": "low", "min_stage": "series-b"},
            {"id": "team_06", "item": "Board composition and governance structure", "priority": "medium", "min_stage": "series-a"},
            {"id": "team_07", "item": "Hiring plan and talent pipeline assessment", "priority": "medium", "min_stage": "series-a"},
        ],
    },
    "operational": {
        "weight": 0.10,
        "label": "Operational Due Diligence",
        "items": [
            {"id": "ops_01", "item": "Key operational metrics and KPI tracking", "priority": "high", "min_stage": "seed"},
            {"id": "ops_02", "item": "Customer onboarding and support processes", "priority": "medium", "min_stage": "series-a"},
            {"id": "ops_03", "item": "Vendor and supply chain dependencies", "priority": "medium", "min_stage": "series-a"},
            {"id": "ops_04", "item": "Operational scalability assessment", "priority": "medium", "min_stage": "series-a"},
            {"id": "ops_05", "item": "Quality assurance and testing processes", "priority": "low", "min_stage": "series-b"},
        ],
    },
}

# Type-specific additional items
TYPE_EXTRAS = {
    "saas": [
        {"id": "saas_01", "category": "commercial", "item": "MRR/ARR breakdown and growth trend", "priority": "high"},
        {"id": "saas_02", "category": "commercial", "item": "Net revenue retention and expansion analysis", "priority": "high"},
        {"id": "saas_03", "category": "technical", "item": "Multi-tenancy architecture and data isolation", "priority": "medium"},
    ],
    "ecommerce": [
        {"id": "ecom_01", "category": "commercial", "item": "Inventory turnover and fulfillment metrics", "priority": "high"},
        {"id": "ecom_02", "category": "commercial", "item": "Customer repeat purchase rate and cohort analysis", "priority": "high"},
        {"id": "ecom_03", "category": "operational", "item": "Supply chain resilience and vendor diversification", "priority": "high"},
    ],
    "marketplace": [
        {"id": "mkt_01", "category": "commercial", "item": "Supply/demand balance and liquidity metrics", "priority": "high"},
        {"id": "mkt_02", "category": "commercial", "item": "Take rate and GMV growth analysis", "priority": "high"},
        {"id": "mkt_03", "category": "commercial", "item": "Disintermediation risk assessment", "priority": "medium"},
    ],
    "hardware": [
        {"id": "hw_01", "category": "operational", "item": "Manufacturing process and yield rates", "priority": "high"},
        {"id": "hw_02", "category": "legal", "item": "Patent portfolio and freedom-to-operate analysis", "priority": "high"},
        {"id": "hw_03", "category": "operational", "item": "Certification status (UL, CE, FCC, etc.)", "priority": "high"},
    ],
}

STAGE_ORDER = {"seed": 0, "series-a": 1, "series-b": 2, "growth": 3, "late": 4}
MIN_COVERAGE = 0.6   # internal heuristic: below this share scored, no verdict
WEAK_SCORE = 5       # internal heuristic: item scores under this are findings
RED_FLAG = 4         # internal heuristic: a high-priority item under this caps the verdict

ITEM_FIX = {
    "fin_01": "Request three years of P&L, balance sheet and cash flow statements and reconcile them to bank statements.",
    "fin_02": "Have the accountant document the revenue recognition policy and trace five sampled invoices to cash.",
    "fin_03": "Rebuild LTV, CAC and gross margin from customer-level data and compare with the company's claimed figures.",
    "fin_04": "Rebuild the cash flow forecast from actual monthly burn and confirm the runway under a downside case.",
    "fin_05": "Get the fully diluted cap table and model dilution through the next two rounds, including the option pool and any convertibles.",
    "fin_06": "Obtain the receivables aging report and test collectability of balances older than 90 days.",
    "fin_07": "Get the debt schedule and lender letters confirming covenant compliance.",
    "fin_08": "Request filed tax returns and confirm no open notices or unpaid liabilities.",
    "fin_09": "Analyse monthly working capital and the cash needed to fund growth.",
    "fin_10": "Read the audit opinion and management letter and ask about every qualification or control weakness.",
    "com_01": "Get revenue by customer for the top ten accounts and set a cap on any single-customer share.",
    "com_02": "Hold at least five customer reference calls, including one churned customer, chosen by you rather than the company.",
    "com_03": "Rebuild TAM/SAM/SOM bottom-up from customer counts and price, not from analyst top-down figures.",
    "com_04": "Map direct and indirect competitors with pricing and win/loss evidence from recent deals.",
    "com_05": "Export the CRM pipeline with stage-by-stage conversion and age, and compare the forecast with closed-won history.",
    "com_06": "Compare pricing with three competitors and review discounting history on recent deals.",
    "com_07": "Get cohort churn and NPS/CSAT data for the last 12 months and explain every spike.",
    "com_08": "Review partner contracts and the revenue share by channel.",
    "com_09": "Read the top contracts for termination rights and get renewal rates by cohort.",
    "tech_01": "Commission an architecture review with load-test evidence for the next 10x of usage.",
    "tech_02": "Run a code quality scan and estimate the engineering time needed to clear the main debt items.",
    "tech_03": "Commission an independent penetration test and make closing conditional on fixing critical findings.",
    "tech_04": "Review deployment, monitoring and incident history for the last six months.",
    "tech_05": "Map where personal data lives and get written evidence of GDPR/CCPA compliance and data processing agreements.",
    "tech_06": "List third-party dependencies and test the cost and time to replace the most critical ones.",
    "tech_07": "Ask for the disaster recovery plan and the date of the last successful restore test.",
    "tech_08": "Have an independent engineer check the roadmap against team capacity and past delivery dates.",
    "leg_01": "Obtain the formation documents, articles and shareholder agreements and confirm the entity structure.",
    "leg_02": "Have counsel confirm signed IP assignment agreements from every founder and contractor who wrote code.",
    "leg_03": "Have counsel review the top contracts for change-of-control, exclusivity and termination clauses.",
    "leg_04": "Review employment agreements for non-competes, notice periods and IP clauses.",
    "leg_05": "Get a written litigation disclosure from the company and a registry search by counsel; add an indemnity for undisclosed claims.",
    "leg_06": "Have counsel list the regulations that apply and request proof of licences and filings.",
    "leg_07": "Get the option pool size, the grants made and the vesting terms, and check the remaining pool covers planned hires.",
    "leg_08": "Request the insurance schedule and compare cover limits with the main risks.",
    "team_01": "Run at least three back-channel reference checks on the founders and verify their stated track record.",
    "team_02": "Name the five people the business cannot lose and check each has vesting and retention terms.",
    "team_03": "Get the org chart and list open key roles with a plan and date to fill them.",
    "team_04": "Benchmark salaries and equity grants against market data and flag outliers on the payroll.",
    "team_05": "Review attrition, exit interview themes and any employee survey results.",
    "team_06": "Review board composition and decision rights, and negotiate a board or observer seat if warranted.",
    "team_07": "Review the hiring plan against the budget and the time-to-hire for recent roles.",
    "ops_01": "Get written KPI definitions and the last 12 months of values, and check them against source systems.",
    "ops_02": "Walk through onboarding and support with the team and review ticket volumes and resolution times.",
    "ops_03": "List critical suppliers and check for single-source dependencies.",
    "ops_04": "Check that operations can handle 3x volume without proportional headcount.",
    "ops_05": "Review the test process and the defect and return rates.",
    "saas_01": "Get the MRR/ARR bridge (new, expansion, contraction, churn) by month and reconcile it to invoiced revenue.",
    "saas_02": "Compute net revenue retention by cohort from billing data rather than accepting the stated figure.",
    "saas_03": "Have an engineer test tenant data isolation and review access controls.",
    "ecom_01": "Get inventory turnover and fulfilment times by product line and check for slow-moving stock.",
    "ecom_02": "Compute repeat purchase rate by acquisition cohort from order data.",
    "ecom_03": "List suppliers by share of cost and confirm at least one qualified backup for each key input.",
    "mkt_01": "Measure fill rate and time-to-match on both sides of the market by region.",
    "mkt_02": "Reconcile GMV and take rate to payment processor records.",
    "mkt_03": "Check how many repeat transactions move off-platform and what stops them.",
    "hw_01": "Visit the factory or get yield reports and the cost per unit at current volume.",
    "hw_02": "Commission a freedom-to-operate search from a patent attorney.",
    "hw_03": "Get copies of the certificates and the timeline for any outstanding ones.",
}
CATEGORY_FIX = {
    "financial": "Obtain audited or bank-reconciled statements and re-run the unit economics before signing.",
    "commercial": "Hold three more customer reference calls and get the customer-level revenue split.",
    "technical": "Commission an independent code and security review; make closing conditional on its findings.",
    "legal": "Have counsel confirm IP assignment and open disputes in writing; add a warranty or indemnity.",
    "team": "Run reference checks on the founders and key hires; add vesting or retention terms.",
    "operational": "Walk the operating process with the team and get the KPI definitions in writing.",
}


class InputError(Exception):
    pass


def filter_items_by_stage(items: List[Dict], stage: str) -> List[Dict]:
    sv = STAGE_ORDER[stage]
    return [i for i in items if STAGE_ORDER.get(i.get("min_stage", "seed"), 0) <= sv]


def generate_checklist(company_type: str, stage: str, amount: float) -> Dict[str, Any]:
    cl: Dict[str, Any] = {"type": company_type, "stage": stage, "amount": amount, "categories": {}}
    for key, cat in DD_CATEGORIES.items():
        cl["categories"][key] = {
            "label": cat["label"], "weight": cat["weight"],
            "items": [{"id": i["id"], "item": i["item"], "priority": i["priority"]}
                      for i in filter_items_by_stage(cat["items"], stage)],
        }
    for ex in TYPE_EXTRAS.get(company_type, []):
        cl["categories"][ex["category"]]["items"].append(
            {"id": ex["id"], "item": ex["item"], "priority": ex["priority"]})
    depth = "standard"
    if amount >= 1_000_000:
        depth = "comprehensive"
    elif amount < 100_000:
        depth = "lightweight"  # low-priority items dropped for small cheques
        for c in cl["categories"].values():
            c["items"] = [i for i in c["items"] if i["priority"] != "low"]
    cl["depth"] = depth
    cl["total_items"] = sum(len(c["items"]) for c in cl["categories"].values())
    return cl


def load_scores(path: str, checklist: Dict[str, Any]) -> Dict[str, float]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    except (ValueError, UnicodeDecodeError) as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(raw, dict) or not raw:
        raise InputError(f"{path} must be a non-empty JSON object of item_id -> score")
    for k, v in raw.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 10:
            raise InputError(f"{path}: score for {k!r} must be a number 0-10, got {v!r}")
    return {k: float(v) for k, v in raw.items()}


def score_checklist(cl: Dict[str, Any], scores: Dict[str, float]) -> Dict[str, Any]:
    ids = {i["id"]: (ck, i) for ck, c in cl["categories"].items() for i in c["items"]}
    findings: List[Dict[str, str]] = []
    for k in scores:
        if k not in ids:
            findings.append({"rule": "unknown item id", "quote": f"{k}={scores[k]:g}",
                             "fix": f"Remove {k} or use an id from this checklist (type {cl['type']}, stage {cl['stage']}, depth {cl['depth']})."})
    cats: Dict[str, Any] = {}
    tw = tws = 0.0
    n_scored = 0
    capped = False
    for ck, c in cl["categories"].items():
        vals = []
        for i in c["items"]:
            sc = scores.get(i["id"])
            if sc is None:
                if i["priority"] == "high":
                    findings.append({"rule": "high-priority item unscored", "quote": f"{i['id']}: {i['item']}",
                                     "fix": f"Score {i['id']} (0-10) after collecting the evidence; this is a high-priority item."})
                continue
            vals.append(sc)
            if sc < WEAK_SCORE:
                findings.append({"rule": f"item score < {WEAK_SCORE} (internal heuristic)", "quote": f"{i['id']} {i['item']} = {sc:g}",
                                 "fix": ITEM_FIX.get(i["id"], CATEGORY_FIX[ck])})
            if i["priority"] == "high" and sc < RED_FLAG:
                capped = True
        n_scored += len(vals)
        if vals:
            avg = sum(vals) / len(vals)
            cats[ck] = {"label": c["label"], "average": round(avg, 1), "scored": len(vals),
                        "total": len(c["items"]), "weight": c["weight"]}
            tw += avg * c["weight"]
            tws += c["weight"]
    coverage = n_scored / cl["total_items"] if cl["total_items"] else 0
    out: Dict[str, Any] = {"items_scored": n_scored, "items_total": cl["total_items"],
                           "coverage_pct": round(coverage * 100, 1), "categories": cats, "findings": findings}
    if coverage < MIN_COVERAGE:
        out["composite"] = None
        out["recommendation"] = None
        out["blocked"] = (f"only {n_scored}/{cl['total_items']} items scored ({coverage*100:.0f}%); "
                          f"need at least {MIN_COVERAGE*100:.0f}% for a verdict")
        findings.insert(0, {"rule": f"coverage >= {MIN_COVERAGE*100:.0f}% (internal heuristic)", "quote": f"{n_scored}/{cl['total_items']} scored",
                            "fix": f"Score at least {int(MIN_COVERAGE * cl['total_items'] + 0.999) - n_scored} more items, high-priority ones first."})
        return out
    comp = tw / tws
    out["composite"] = round(comp, 1)
    if comp >= 8:
        rec = "Proceed"
    elif comp >= 6:
        rec = "Proceed with conditions"
    elif comp >= 4:
        rec = "Hold: resolve material concerns before closing"
    else:
        rec = "Do not proceed"
    if capped and rec in ("Proceed", "Proceed with conditions"):
        rec = "Hold: a high-priority item scored below %d despite a good average" % RED_FLAG
    out["recommendation"] = rec
    return out


def money(a: float) -> str:
    return f"${a/1e6:.1f}M" if a >= 1e6 else f"${a/1e3:.0f}K" if a >= 1e3 else f"${a:,.0f}"


def render_text(cl: Dict[str, Any], sc: Optional[Dict[str, Any]], verdict: str, actions: List[str]) -> str:
    L = [f"Checklist for {cl['type']} / {cl['stage']} / {money(cl['amount'])}: depth {cl['depth']}, {cl['total_items']} items.", ""]
    for ck, c in cl["categories"].items():
        if not c["items"]:
            continue
        L.append(f"{c['label']} (weight {c['weight']*100:.0f}%, heuristic)")
        for i in c["items"]:
            s = (sc or {}).get("_scores", {}).get(i["id"])
            L.append(f"- [{'x' if s is not None else ' '}] {i['id']} ({i['priority']}): {i['item']}" + (f" -> {s:g}/10" if s is not None else ""))
        L.append("")
    if sc:
        L.append(f"Scored {sc['items_scored']}/{sc['items_total']} ({sc['coverage_pct']}%).")
        if sc["composite"] is not None:
            L.append(f"Composite {sc['composite']}/10 -> {sc['recommendation']}")
            for k, v in sc["categories"].items():
                L.append(f"  {v['label']:<28} {v['average']:>4.1f}/10 ({v['scored']}/{v['total']} scored)")
        if sc["findings"]:
            L += ["", "Findings:"]
            for f in sc["findings"]:
                L += [f"  - {f['rule']}: {f['quote']}", f"    fix: {f['fix']}"]
        if actions:
            L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(actions, 1)]
        L.append("")
    L.append(verdict)
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate (and optionally score) a due diligence checklist.")
    ap.add_argument("--type", required=True, choices=["saas", "ecommerce", "marketplace", "hardware", "general"], help="Company type")
    ap.add_argument("--stage", required=True, choices=list(STAGE_ORDER), help="Investment stage")
    ap.add_argument("--amount", required=True, type=float, help="Investment amount in USD")
    ap.add_argument("--format", choices=["text", "human", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    ap.add_argument("--score-file", help='JSON {"item_id": score 0-10} to score the checklist')
    args = ap.parse_args()
    fmt = "json" if args.json else ("text" if args.format == "human" else args.format)
    if not math.isfinite(args.amount) or args.amount <= 0:
        print(f"ERROR: --amount must be a finite number greater than 0, got {args.amount:g}", file=sys.stderr)
        return 2
    cl = generate_checklist(args.type, args.stage, args.amount)
    sc = None
    verdict = f"DONE: checklist of {cl['total_items']} items generated"
    actions: List[str] = []
    rc = 0
    if args.score_file:
        try:
            scores = load_scores(args.score_file, cl)
        except InputError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
        sc = score_checklist(cl, scores)
        sc["_scores"] = scores
        n = len(sc["findings"])
        if sc.get("blocked"):
            verdict = f"BLOCKED: {sc['blocked']}"
        elif n:
            verdict = f"FIX {n} issue{'s' if n != 1 else ''}"
        else:
            verdict = f"PASS: {sc['recommendation']}"
        rc = 1 if (n or sc.get("blocked")) else 0
        weak = [f for f in sc["findings"] if f["rule"].startswith("item score")]
        unscored = [f for f in sc["findings"] if "unscored" in f["rule"] or f["rule"].startswith("coverage")]
        if weak:
            actions.append(weak[0]["fix"])
        if unscored:
            actions.append(unscored[0]["fix"])
        actions = actions[:3]
    if fmt == "json":
        out: Dict[str, Any] = {"checklist": cl, "verdict": verdict}
        if sc:
            sc = {k: v for k, v in sc.items() if k != "_scores"}
            sc["next_actions"] = actions
            out["scoring"] = sc
        print(json.dumps(out, indent=2))
    else:
        print(render_text(cl, sc, verdict, actions))
    return rc


if __name__ == "__main__":
    sys.exit(main())
