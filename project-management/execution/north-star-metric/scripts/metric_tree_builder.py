#!/usr/bin/env python3
"""Metric Tree Builder -- render an NSM spec as a Mermaid tree (or other formats).

Reads a JSON NSM specification with the NSM, input metrics, leading indicators,
anti-metrics, and counter-metrics. Emits the spec as a Mermaid `graph TD`
diagram, structured JSON, formatted Markdown, Confluence storage format,
Notion-compatible Markdown, or Linear-flavored Markdown.

Before rendering it checks the spec (baselines, targets, formula vs. inputs,
leading indicators, guardrail thresholds) and reports findings.

Usage:
    python3 metric_tree_builder.py --input nsm_spec.json                  # report + markdown
    python3 metric_tree_builder.py --input nsm_spec.json --format mermaid # artifact only
    python3 metric_tree_builder.py --input nsm_spec.json --format json    # report as JSON
    python3 metric_tree_builder.py --demo                                 # labelled DEMO DATA

Exit codes: 0 spec is sound, 1 findings, 2 unusable input.

Standard library only. No external dependencies.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from typing import Any

SCHEMA = "pm/north-star-metric/v1"

# ============================================================
# Demo data (SaaS productivity archetype)
# ============================================================

DEMO_SPEC: dict[str, Any] = {
    "nsm": {
        "name": "Weekly active accounts publishing >=1 deliverable",
        "archetype": "productivity",
        "formula": "WAA * (publishers / WAA)",
        "current": 12400,
        "target": 22000,
        "due": "2027-06-30",
    },
    "inputs": [
        {
            "name": "Weekly active accounts (WAA)",
            "formula_role": "WAA",
            "current": 28000,
            "target": 40000,
            "leading_indicators": [
                "Day-1 session count for new signups",
                "Returning signups in week 1",
                "Invites accepted in first 7 days",
            ],
        },
        {
            "name": "Publisher rate (publishers / WAA)",
            "formula_role": "publishers / WAA",
            "current": 0.44,
            "target": 0.55,
            "leading_indicators": [
                "Templates opened by new users",
                "First-deliverable started within session 1",
            ],
        },
    ],
    "anti_metrics": [
        {"name": "Weekly churn", "threshold": "must stay below 4.0%"},
        {
            "name": "Time-to-publish (median)",
            "threshold": "must stay below 22 minutes",
        },
    ],
    "counter_metrics": [
        {
            "name": "Server cost per published deliverable",
            "threshold": "must stay below $0.08",
        }
    ],
}

# ============================================================
# Helpers
# ============================================================


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_id(prefix: str, n: int) -> str:
    return f"{prefix}{n}"


def _mermaid_escape(text: str) -> str:
    """Sanitize labels for safe inclusion inside Mermaid double-quoted strings."""
    if text is None:
        return ""
    return (
        str(text)
        .replace("\"", "&quot;")
        .replace("\n", " ")
        .strip()
    )


def _fmt_value(v: Any) -> str:
    if v is None:
        return "?"
    if isinstance(v, float):
        return f"{v:.2f}".rstrip("0").rstrip(".")
    return str(v)


# ============================================================
# Formatters
# ============================================================


def fmt_mermaid(spec: dict[str, Any]) -> str:
    nsm = spec.get("nsm", {})
    inputs = spec.get("inputs", []) or []
    anti = spec.get("anti_metrics", []) or []
    counter = spec.get("counter_metrics", []) or []

    lines = ["```mermaid", "graph TD"]
    nsm_label = (
        f"NSM: {nsm.get('name','(unnamed NSM)')}<br/>"
        f"Current: {_fmt_value(nsm.get('current'))} -> "
        f"Target: {_fmt_value(nsm.get('target'))} by "
        f"{nsm.get('due','(no date)')}"
    )
    lines.append(f"    NSM[\"{_mermaid_escape(nsm_label)}\"]")

    for i, inp in enumerate(inputs, 1):
        node = _safe_id("I", i)
        label = (
            f"Input: {inp.get('name','(unnamed input)')}<br/>"
            f"{_fmt_value(inp.get('current'))} -> "
            f"{_fmt_value(inp.get('target'))}"
        )
        lines.append(f"    {node}[\"{_mermaid_escape(label)}\"]")
        lines.append(f"    NSM --> {node}")

        for j, lead in enumerate(inp.get("leading_indicators") or [], 1):
            lead_node = f"L{i}_{j}"
            lines.append(
                f"    {lead_node}([\"Lead: {_mermaid_escape(lead)}\"])"
            )
            lines.append(f"    {node} --> {lead_node}")

    for k, am in enumerate(anti, 1):
        node = _safe_id("A", k)
        label = f"Anti: {am.get('name','')}<br/>{am.get('threshold','')}"
        lines.append(f"    {node}{{{{\"{_mermaid_escape(label)}\"}}}}")
        lines.append(f"    NSM -.-> {node}")

    for k, cm in enumerate(counter, 1):
        node = _safe_id("C", k)
        label = f"Counter: {cm.get('name','')}<br/>{cm.get('threshold','')}"
        lines.append(f"    {node}[/{_mermaid_escape(label)}/]")
        lines.append(f"    NSM -.-> {node}")

    lines.append("```")
    return "\n".join(lines)


def fmt_markdown(spec: dict[str, Any]) -> str:
    nsm = spec.get("nsm", {})
    inputs = spec.get("inputs", []) or []
    anti = spec.get("anti_metrics", []) or []
    counter = spec.get("counter_metrics", []) or []

    out = [
        "# North Star Metric Specification",
        "",
        f"_Generated {_now_iso()}_",
        "",
        "## North Star Metric",
        "",
        f"- **Name:** {nsm.get('name','(unnamed)')}",
        f"- **Archetype:** {nsm.get('archetype','(unspecified)')}",
        f"- **Formula:** `{nsm.get('formula','(no formula)')}`",
        f"- **Current:** {_fmt_value(nsm.get('current'))}",
        f"- **Target:** {_fmt_value(nsm.get('target'))} "
        f"by {nsm.get('due','(no date)')}",
        "",
        "## Input metrics",
        "",
        "| # | Input | Formula role | Current | Target |",
        "|---|-------|--------------|---------|--------|",
    ]
    for i, inp in enumerate(inputs, 1):
        out.append(
            f"| {i} | {inp.get('name','')} | "
            f"`{inp.get('formula_role','')}` | "
            f"{_fmt_value(inp.get('current'))} | "
            f"{_fmt_value(inp.get('target'))} |"
        )

    out += ["", "## Leading indicators", ""]
    for i, inp in enumerate(inputs, 1):
        out.append(f"**Input {i}: {inp.get('name','')}**")
        for lead in inp.get("leading_indicators") or []:
            out.append(f"- {lead}")
        out.append("")

    out += ["## Anti-metrics", "", "| Anti-metric | Threshold |",
            "|-------------|-----------|"]
    for am in anti:
        out.append(f"| {am.get('name','')} | {am.get('threshold','')} |")

    out += ["", "## Counter-metrics", "",
            "| Counter-metric | Threshold |",
            "|----------------|-----------|"]
    for cm in counter:
        out.append(f"| {cm.get('name','')} | {cm.get('threshold','')} |")

    return "\n".join(out)


def fmt_json(spec: dict[str, Any]) -> str:
    payload = {
        "schema": SCHEMA,
        "generated_at": _now_iso(),
        "data": spec,
    }
    return json.dumps(payload, indent=2)


def fmt_confluence(spec: dict[str, Any]) -> str:
    import html

    def esc(s: Any) -> str:
        return html.escape(str(s)) if s is not None else ""

    nsm = spec.get("nsm", {})
    inputs = spec.get("inputs", []) or []
    anti = spec.get("anti_metrics", []) or []
    counter = spec.get("counter_metrics", []) or []

    out = [
        "<h2>North Star Metric Specification</h2>",
        f"<h3>NSM: {esc(nsm.get('name',''))}</h3>",
        "<ul>",
        f"  <li>Archetype: {esc(nsm.get('archetype',''))}</li>",
        f"  <li>Formula: <code>{esc(nsm.get('formula',''))}</code></li>",
        f"  <li>Current: {esc(_fmt_value(nsm.get('current')))}</li>",
        f"  <li>Target: {esc(_fmt_value(nsm.get('target')))} "
        f"by {esc(nsm.get('due',''))}</li>",
        "</ul>",
        "<h3>Inputs</h3>",
        "<table><tr><th>#</th><th>Input</th><th>Formula role</th>"
        "<th>Current</th><th>Target</th></tr>",
    ]
    for i, inp in enumerate(inputs, 1):
        out.append(
            f"<tr><td>{i}</td><td>{esc(inp.get('name',''))}</td>"
            f"<td>{esc(inp.get('formula_role',''))}</td>"
            f"<td>{esc(_fmt_value(inp.get('current')))}</td>"
            f"<td>{esc(_fmt_value(inp.get('target')))}</td></tr>"
        )
    out.append("</table>")

    out.append("<h3>Leading indicators</h3>")
    for i, inp in enumerate(inputs, 1):
        out.append(f"<p><strong>Input {i}: {esc(inp.get('name',''))}</strong></p>")
        out.append("<ul>")
        for lead in inp.get("leading_indicators") or []:
            out.append(f"  <li>{esc(lead)}</li>")
        out.append("</ul>")

    out.append("<h3>Anti-metrics</h3>")
    out.append("<table><tr><th>Anti-metric</th><th>Threshold</th></tr>")
    for am in anti:
        out.append(
            f"<tr><td>{esc(am.get('name',''))}</td>"
            f"<td>{esc(am.get('threshold',''))}</td></tr>"
        )
    out.append("</table>")

    out.append("<h3>Counter-metrics</h3>")
    out.append("<table><tr><th>Counter-metric</th><th>Threshold</th></tr>")
    for cm in counter:
        out.append(
            f"<tr><td>{esc(cm.get('name',''))}</td>"
            f"<td>{esc(cm.get('threshold',''))}</td></tr>"
        )
    out.append("</table>")
    return "\n".join(out)


def fmt_notion(spec: dict[str, Any]) -> str:
    md = fmt_markdown(spec)
    callout = (
        "> [!TIP]\n"
        f"> North Star: {spec.get('nsm',{}).get('name','')} "
        f"-- Target {_fmt_value(spec.get('nsm',{}).get('target'))} "
        f"by {spec.get('nsm',{}).get('due','')}\n\n"
    )
    return callout + md


def fmt_linear(spec: dict[str, Any]) -> str:
    nsm = spec.get("nsm", {})
    inputs = spec.get("inputs", []) or []
    anti = spec.get("anti_metrics", []) or []
    counter = spec.get("counter_metrics", []) or []

    out = [
        f"**NSM:** {nsm.get('name','')} "
        f"({_fmt_value(nsm.get('current'))} -> "
        f"{_fmt_value(nsm.get('target'))} by {nsm.get('due','')})",
        f"_Archetype: {nsm.get('archetype','')} | "
        f"Formula: {nsm.get('formula','')}_",
        "",
        "**Inputs:**",
    ]
    for i, inp in enumerate(inputs, 1):
        out.append(
            f"- {i}. {inp.get('name','')} "
            f"({_fmt_value(inp.get('current'))} -> "
            f"{_fmt_value(inp.get('target'))})"
        )
        for lead in inp.get("leading_indicators") or []:
            out.append(f"  - lead: {lead}")

    out.append("")
    out.append("**Anti-metrics:**")
    for am in anti:
        out.append(f"- {am.get('name','')} -- {am.get('threshold','')}")

    out.append("")
    out.append("**Counter-metrics:**")
    for cm in counter:
        out.append(f"- {cm.get('name','')} -- {cm.get('threshold','')}")

    return "\n".join(out)


FORMATTERS = {
    "json": fmt_json,
    "markdown": fmt_markdown,
    "mermaid": fmt_mermaid,
    "confluence": fmt_confluence,
    "notion": fmt_notion,
    "linear": fmt_linear,
}


# ============================================================
# Checks
# ============================================================

NUM_RE = re.compile(r"\d")
TOLERANCE = 0.05  # heuristic: inputs reproduce the NSM within 5%


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _f(rule: str, where: str, quote: str, fix: str) -> dict[str, str]:
    return {"rule": rule, "where": where, "quote": quote, "fix": fix}


def _check_metric(label: str, m: dict[str, Any], findings: list[dict[str, str]]) -> None:
    name = m.get("name") or "(unnamed)"
    cur, tgt = m.get("current"), m.get("target")
    if cur is None:
        findings.append(_f("no-baseline", label, f'"{name}" has no current value',
                           f'add "current": <today\'s value> (and the last 4 quarters of trend) to {label}'))
    elif not _num(cur):
        findings.append(_f("bad-value", label, f'current = {cur!r}', f'make "current" a number on {label}'))
    if tgt is None:
        findings.append(_f("no-target", label, f'"{name}" has no target',
                           f'add "target": <number> to {label}'))
    elif not _num(tgt):
        findings.append(_f("bad-value", label, f'target = {tgt!r}', f'make "target" a number on {label}'))
    if _num(cur) and _num(tgt) and cur == tgt:
        findings.append(_f("flat-target", label, f'current = target = {cur}',
                           f'set a target different from the baseline on {label}'))


def check_spec(spec: dict[str, Any]) -> list[dict[str, str]]:
    """Findings ordered by impact (heuristic rules, see SKILL.md)."""
    findings: list[dict[str, str]] = []
    nsm = spec["nsm"]
    inputs = spec["inputs"]

    if not nsm.get("name"):
        findings.append(_f("no-name", "nsm", "nsm has no name", 'add "name": a customer-value metric'))
    if not nsm.get("formula"):
        findings.append(_f("no-formula", "nsm", "nsm has no formula",
                           'add "formula": e.g. "WAA * publisher rate" that ties the inputs to the NSM'))
    _check_metric("nsm", nsm, findings)
    if not nsm.get("due"):
        findings.append(_f("no-due", "nsm", "nsm has no due date", 'add "due": "YYYY-MM-DD"'))

    n = len(inputs)
    if n < 2 or n > 5:
        findings.append(_f("input-count", "inputs", f"{n} input metric(s)",
                           "use 3-5 inputs (2 is tolerated); a tree of 1 is not a decomposition, more than 5 is a dashboard"))

    for i, inp in enumerate(inputs, 1):
        label = f"inputs[{i}]"
        _check_metric(label, inp, findings)
        if not inp.get("formula_role"):
            findings.append(_f("no-formula-role", label, f'"{inp["name"]}" has no formula_role',
                               f'add "formula_role": the symbol this input has in the NSM formula'))
        leads = inp.get("leading_indicators") or []
        if not isinstance(leads, list) or not leads:
            findings.append(_f("no-leading-indicator", label, f'"{inp["name"]}" has no leading indicators',
                               f"add 2-3 signals that move days before {inp['name']!r} (e.g. day-1 sessions)"))
        else:
            for lead in leads:
                text = lead.get("name", "") if isinstance(lead, dict) else str(lead)
                if text.strip().lower() == str(inp["name"]).strip().lower():
                    findings.append(_f("lagging-indicator", label, f'indicator "{text}" repeats the input',
                                       "replace it with an earlier signal and state how far ahead it moves"))

    curs = [m.get("current") for m in inputs]
    if _num(nsm.get("current")) and nsm["current"] != 0 and all(_num(c) for c in curs):
        prod = 1.0
        for c in curs:
            prod *= c
        total = sum(curs)
        best = min((prod, total), key=lambda x: abs(x - nsm["current"]))
        if abs(best - nsm["current"]) / abs(nsm["current"]) > TOLERANCE:
            findings.append(_f("formula-mismatch", "nsm",
                               f"NSM current {_fmt_value(nsm['current'])}; inputs multiply to {_fmt_value(round(prod, 2))}, add to {_fmt_value(round(total, 2))}",
                               "correct the NSM or input baselines until the formula reproduces the NSM within 5% (heuristic), or state the funnel/ratio formula explicitly"))

    for key, label in (("anti_metrics", "anti-metric"), ("counter_metrics", "counter-metric")):
        items = spec.get(key) or []
        if not items:
            findings.append(_f(f"no-{label}", key, f"no {label}s",
                               f'add at least one {label} with a numeric threshold, e.g. "must stay below 4.0%"'))
        for k, it in enumerate(items, 1):
            thr = str(it.get("threshold", "")) if isinstance(it, dict) else ""
            if not NUM_RE.search(thr):
                nm = it.get("name", "(unnamed)") if isinstance(it, dict) else str(it)
                findings.append(_f("no-threshold", f"{key}[{k}]", f'"{nm}" threshold = {thr!r}',
                                   'give a numeric threshold, e.g. "must stay below 4.0%"'))
    return findings


# ============================================================
# CLI
# ============================================================

RENDERS = [k for k in FORMATTERS if k != "json"]


def _validate(spec: Any) -> list[str]:
    errs: list[str] = []
    if not isinstance(spec, dict):
        return ["spec must be a JSON object with 'nsm' and 'inputs'"]
    if not isinstance(spec.get("nsm"), dict) or not spec["nsm"]:
        errs.append("missing or empty 'nsm' object")
    inputs = spec.get("inputs")
    if not isinstance(inputs, list) or not inputs:
        errs.append("missing or empty 'inputs' list")
    else:
        for i, inp in enumerate(inputs, 1):
            if not isinstance(inp, dict) or not str(inp.get("name", "")).strip():
                errs.append(f"input #{i} has no 'name'")
    for key in ("anti_metrics", "counter_metrics"):
        v = spec.get(key)
        if v is not None and (not isinstance(v, list) or not all(isinstance(x, dict) for x in v)):
            errs.append(f"'{key}' must be a list of objects")
    return errs


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Check an NSM spec and render it (Mermaid / Markdown / Confluence / Notion / Linear).",
        epilog="Exit codes: 0 sound, 1 findings, 2 unusable input.",
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--input", help="path to the JSON NSM spec")
    g.add_argument("--demo", action="store_true", help="use the built-in example spec (output labelled DEMO DATA)")
    p.add_argument("--format", choices=["text", "json"] + RENDERS, default="text",
                   help="text (report + artifact), json (report as JSON), or one renderer for the bare artifact (default text)")
    p.add_argument("--render", choices=RENDERS, default="markdown",
                   help="artifact renderer used with --format text|json (default markdown)")
    p.add_argument("--json", dest="json_alias", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to file instead of stdout")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    fmt = "json" if args.json_alias else args.format

    if args.demo:
        spec: Any = DEMO_SPEC
    else:
        try:
            with open(args.input, "r", encoding="utf-8") as f:
                spec = json.load(f)
        except OSError as e:
            print(f"ERROR: cannot read {args.input}: {e.strerror or e}", file=sys.stderr)
            return 2
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            print(f"ERROR: invalid JSON in {args.input}: {e}", file=sys.stderr)
            return 2

    errs = _validate(spec)
    if errs:
        print("ERROR: unusable spec: " + "; ".join(errs), file=sys.stderr)
        return 2

    findings = check_spec(spec)
    n_in = len(spec["inputs"])
    n_lead = sum(len(i.get("leading_indicators") or []) for i in spec["inputs"])
    n_guard = len(spec.get("anti_metrics") or []) + len(spec.get("counter_metrics") or [])
    read = f"read: 1 NSM, {n_in} inputs, {n_lead} leading indicators, {n_guard} guardrails"
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    demo = "DEMO DATA (built-in example, not your input)\n" if args.demo else ""

    if fmt in RENDERS:
        out = demo + FORMATTERS[fmt](spec)
        if findings:
            for f in findings:
                print(f"- [{f['rule']}] {f['where']}: {f['quote']} -> {f['fix']}", file=sys.stderr)
        print(verdict, file=sys.stderr)
    else:
        artifact = demo + FORMATTERS[args.render](spec)
        if fmt == "json":
            out = json.dumps({"schema": SCHEMA, "verdict": verdict, "demo": bool(args.demo), "read": read,
                              "findings": findings, "next_actions": [f["fix"] for f in findings[:3]],
                              "artifact_format": args.render, "artifact": artifact, "data": spec}, indent=2)
        else:
            lines = [demo.rstrip(), verdict, read] if demo else [verdict, read]
            for f in findings:
                lines.append(f"- [{f['rule']}] {f['where']}: {f['quote']}\n    fix: {f['fix']}")
            if findings:
                lines.append("Next actions (ranked):")
                lines += [f"  {i}. {f['fix']}" for i, f in enumerate(findings[:3], 1)]
            out = "\n".join(lines) + "\n\n" + artifact

    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as fh:
                fh.write(out if out.endswith("\n") else out + "\n")
        except OSError as e:
            print(f"ERROR: cannot write {args.output}: {e.strerror or e}", file=sys.stderr)
            return 2
    else:
        sys.stdout.write(out if out.endswith("\n") else out + "\n")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
