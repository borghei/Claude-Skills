#!/usr/bin/env python3
"""
roadmap_audience_translator.py - translate a master roadmap into one
audience's format and flag over-promise / leak risks in the input.

Exit codes: 0 clean, 1 findings, 2 unusable input.

Usage:
    python3 roadmap_audience_translator.py roadmap.json --audience customer
    python3 roadmap_audience_translator.py --input roadmap.json --audience board --format json

Audiences: board, customer, sales, engineering, partner, internal
Input: {"company","quarter","themes":[{"name","outcome_metric","rationale",
  "initiatives":[{"name","outcome","ship_window":Now|Next|Later,
  "confidence":commit|plan|aspire|strategic intent,"target_date":YYYY-MM-DD,
  "internal_feature_name","ticket_id","customer_visible","api_change"}]}]}
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from roadmap_io import InputError, WINDOWS, emit, load_roadmap, norm_band, parse_date

AUDIENCES = ["board", "customer", "sales", "engineering", "partner", "internal"]
WINDOW_LABEL = {"Now": "Now shipping", "Next": "In development", "Later": "Exploring"}


def conf(i: dict[str, Any]) -> str:
    return norm_band(i.get("confidence")) or "unrated"


def win(i: dict[str, Any], none: str = "no window") -> str:
    w = i.get("ship_window")
    return w if w in WINDOWS else none


def label(i: dict[str, Any]) -> str:
    return str(i.get("outcome") or i.get("name") or "(unnamed)")


def visible(i: dict[str, Any], audience: str) -> bool:
    """External views include only initiatives explicitly marked for them."""
    if audience in ("customer", "sales"):
        return i.get("customer_visible") is True
    if audience == "partner":
        return i.get("api_change") is True or i.get("partner_relevant") is True
    return True


def audit(rm: dict[str, Any], audience: str) -> list[dict[str, str]]:
    f: list[dict[str, str]] = []

    def add(where: str, quote: str, rule: str, fix: str) -> None:
        f.append({"where": where, "quote": quote, "rule": rule, "fix": fix})

    for t in rm["themes"]:
        tn = str(t.get("name", "(unnamed theme)"))
        if audience == "board" and not t.get("outcome_metric"):
            add(tn, "outcome_metric missing", "Board view needs a KPI per theme",
                f'Add "outcome_metric" to theme "{tn}", e.g. the metric this theme should move.')
        for i in t.get("initiatives") or []:
            n = str(i.get("name") or "(unnamed)")
            where = f"{tn} / {n}"
            raw = i.get("confidence")
            band = norm_band(raw)
            win = i.get("ship_window")
            if band is None:
                add(where, f"confidence={raw!r}", "Every item needs a band: commit, plan, aspire or strategic intent",
                    f'Set "confidence" on "{n}"; without one every line reads as a commit.')
            if win not in WINDOWS:
                add(where, f"ship_window={win!r}", "ship_window must be Now, Next or Later",
                    f'Set "ship_window" on "{n}" to one of Now, Next, Later.')
            if band == "commit" and win == "Later":
                add(where, f"commit + {win}", "A commit this far out is not credible (Later = 2-4 quarters)",
                    f'Downgrade "{n}" to plan, or move it to Next.')
            if band in ("aspire", "strategic intent") and win == "Now":
                add(where, f"{raw} + Now", "Work in progress this quarter contradicts an aspire band",
                    f'Raise "{n}" to plan/commit or move it out of Now.')
            if i.get("target_date") and parse_date(i.get("target_date")) is None:
                add(where, f"target_date={i.get('target_date')!r}", "target_date must be YYYY-MM-DD",
                    f'Rewrite the date for "{n}" as YYYY-MM-DD.')
            if audience in ("customer", "sales") and i.get("customer_visible") is None:
                add(where, "customer_visible missing", "External views exclude items not explicitly marked visible",
                    f'Set "customer_visible": true or false on "{n}"; it is excluded until you do.')
            if audience in ("customer", "partner", "board"):
                text = label(i).lower()
                for k in ("ticket_id", "internal_feature_name"):
                    v = i.get(k)
                    if v and str(v).lower() in text:
                        add(where, f"{k} {v!r} appears in outcome text", "Internal identifiers must not reach this audience",
                            f'Rewrite the outcome of "{n}" as what the user can now do, without "{v}".')
            if audience in ("customer", "board") and not i.get("outcome") and visible(i, audience):
                add(where, "outcome missing (name used instead)", "This audience reads outcomes, not feature names",
                    f'Add an "outcome" to "{n}": "You can <verb> <result>".')
    return f


def render(rm: dict[str, Any], audience: str) -> str:
    co, q = rm.get("company", ""), rm.get("quarter", "")
    L: list[str] = []
    themes = rm["themes"]
    if audience == "board":
        L.append(f"# Product Roadmap - {co} {q}".replace("  ", " ").strip())
        for t in themes:
            L.append(f"\n## {t.get('name','')}")
            if t.get("outcome_metric"):
                L.append(f"_KPI: {t['outcome_metric']}_")
            if t.get("rationale"):
                L.append(f"\n**Why:** {t['rationale']}")
            for i in t.get("initiatives") or []:
                L.append(f"- {label(i)} - *{conf(i)}*, {win(i)}")
    elif audience == "customer":
        L.append(f"# What's coming in {co}".strip())
        L.append("_We update this regularly. Have a request? Reach out to your account team._")
        for w in WINDOWS:
            rows = [f"- **{label(i)}** - {t.get('name','')}" for t in themes
                    for i in t.get("initiatives") or []
                    if visible(i, "customer") and i.get("ship_window") == w]
            if rows:
                L.append(f"\n## {WINDOW_LABEL[w]}")
                L += rows
    elif audience == "sales":
        L.append(f"# Sales-facing roadmap - {q}".strip())
        groups = [("What you CAN promise (commit)", ("commit",), "target {d}"),
                  ("What you can mention with caveats (plan)", ("plan",), "planning window {d}"),
                  ("DO NOT commit to customers (aspire / strategic intent)", ("aspire", "strategic intent"), "exploring; no commitment")]
        for title, bands, tmpl in groups:
            L.append(f"\n## {title}")
            n0 = len(L)
            for t in themes:
                for i in t.get("initiatives") or []:
                    if visible(i, "sales") and norm_band(i.get("confidence")) in bands:
                        d = i.get("target_date") if parse_date(i.get("target_date")) else (win(i, "TBD"))
                        L.append(f"- **{label(i)}** ({t.get('name','')}) - {tmpl.format(d=d)}")
            if len(L) == n0:
                L.append("_None._")
    elif audience == "engineering":
        L.append(f"# Engineering roadmap - {q}".strip())
        for t in themes:
            L.append(f"\n## Theme: {t.get('name','')}")
            if t.get("outcome_metric"):
                L.append(f"_Outcome metric: {t['outcome_metric']}_")
            for i in t.get("initiatives") or []:
                L.append(f"\n### {i.get('internal_feature_name') or i.get('name','')}")
                L.append(f"- Status: *{conf(i)}*, window: {win(i, 'none')}, "
                         f"target: {i.get('target_date') if parse_date(i.get('target_date')) else 'none'}")
                if i.get("ticket_id"):
                    L.append(f"- Ticket: {i['ticket_id']}")
                if i.get("outcome"):
                    L.append(f"- User outcome: {i['outcome']}")
    elif audience == "partner":
        L.append(f"# Partner roadmap - {q}".strip())
        L.append("\n## API and integration-relevant changes")
        rows = [f"- **{label(i)}** ({t.get('name','')}, {win(i, '')}, *{conf(i)}*)"
                for t in themes for i in t.get("initiatives") or [] if visible(i, "partner")]
        L += rows or ["_No initiative is marked api_change or partner_relevant._"]
    else:
        L.append(f"# Company-wide roadmap - {q}".strip())
        for t in themes:
            L.append(f"\n## {t.get('name','')}")
            if t.get("rationale"):
                L.append(f"_{t['rationale']}_")
            for i in t.get("initiatives") or []:
                L.append(f"- {label(i)} - *{conf(i)}*, {win(i, '')}")
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Translate a roadmap for one audience and flag over-promise risks",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("roadmap", nargs="?", help="master roadmap JSON (or use --input)")
    p.add_argument("--input", help="master roadmap JSON")
    p.add_argument("--audience", required=True, choices=AUDIENCES)
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to file instead of stdout")
    a = p.parse_args()
    path = a.input or a.roadmap
    try:
        if not path:
            raise InputError("no roadmap given (positional path or --input)")
        rm = load_roadmap(path)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    findings = audit(rm, a.audience)
    md = render(rm, a.audience)
    n_init = sum(len(t.get("initiatives") or []) for t in rm["themes"])
    shown = sum(1 for t in rm["themes"] for i in t.get("initiatives") or [] if visible(i, a.audience))
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    if a.json or a.format == "json":
        out = json.dumps({"verdict": verdict, "audience": a.audience,
                          "read": {"themes": len(rm["themes"]), "initiatives": n_init, "included": shown},
                          "findings": findings, "markdown": md}, indent=2)
    else:
        L = [f"{verdict} - {a.audience} view: read {len(rm['themes'])} themes, {n_init} initiatives, {shown} included"]
        for k, x in enumerate(findings, 1):
            L.append(f"\n{k}. [{x['where']}] {x['quote']}\n   rule: {x['rule']}\n   fix: {x['fix']}")
        if findings:
            L.append("\nNext: fix the findings above first, then re-run before sending.")
        L.append("\n---\n" + md)
        out = "\n".join(L)
    emit(out, a.output)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
