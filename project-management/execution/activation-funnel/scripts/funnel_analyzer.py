#!/usr/bin/env python3
"""Funnel Analyzer -- activation / Pirate Metrics funnel analysis.

Ingests a JSON funnel definition (stages with counts) and emits stage-by-stage
conversion + drop-off math, a Mermaid flowchart, and a bottleneck call-out.

Supports all six SHARED_OUTPUT_SCHEMA formats: json, markdown, mermaid,
confluence, notion, linear.

Usage:
    python funnel_analyzer.py funnel.json
    python funnel_analyzer.py --input funnel.json --format mermaid
    python funnel_analyzer.py --demo --format json

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.

Standard library only. No external dependencies.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import sys
from typing import Any

SCHEMA = "pm/activation-funnel/v1"

# ============================================================
# Demo data
# ============================================================

DEMO_DATA: dict[str, Any] = {
    "name": "SaaS Free Trial Activation Funnel",
    "cohort": "Signups in the week of 2026-05-04",
    "framework": "AARRR",
    "stages": [
        {
            "name": "Landing page visit",
            "stage": "acquisition",
            "count": 10000,
            "counter_metric": "Bounce rate must stay below 60%",
        },
        {
            "name": "Signup started",
            "stage": "acquisition",
            "count": 2400,
            "counter_metric": "Real-email signup share above 90%",
        },
        {
            "name": "Email verified",
            "stage": "acquisition",
            "count": 1800,
            "counter_metric": None,
        },
        {
            "name": "First workspace created",
            "stage": "activation",
            "count": 1100,
            "counter_metric": None,
        },
        {
            "name": "Aha event: 3 docs + 1 collaborator in week 1",
            "stage": "activation",
            "count": 410,
            "counter_metric": "D7 retention of activated above 55%",
        },
        {
            "name": "D30 retained",
            "stage": "retention",
            "count": 290,
            "counter_metric": "Engagement events/day above 4",
        },
        {
            "name": "Converted to paid",
            "stage": "revenue",
            "count": 180,
            "counter_metric": "First-month churn below 8%",
        },
    ],
}


# ============================================================
# Helpers
# ============================================================


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


# Internal heuristics (not external benchmarks); tune to your product.
MIN_POST_ACQ_CONVERSION = 0.20  # a step past acquisition converting below this is flagged
MIN_STAGE_COUNT = 30  # fewer users than this at a stage is too noisy to read


def _validate(data: Any) -> None:
    if not isinstance(data, dict):
        raise ValueError("Funnel JSON must be an object with a 'stages' list")
    if "stages" not in data or not isinstance(data["stages"], list):
        raise ValueError("Funnel JSON must include a 'stages' list")
    if len(data["stages"]) < 2:
        raise ValueError("Funnel must have at least 2 stages")
    for i, s in enumerate(data["stages"]):
        if not isinstance(s, dict):
            raise ValueError(f"Stage {i} must be an object with 'name' and 'count'")
        if not isinstance(s.get("name"), str) or not s["name"].strip():
            raise ValueError(f"Stage {i} missing 'name'")
        c = s.get("count")
        if isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c):
            raise ValueError(f"Stage {i} ('{s['name']}') missing numeric 'count'")
        if c < 0:
            raise ValueError(f"Stage {i} ('{s['name']}') has negative count")
    if data["stages"][0]["count"] == 0:
        raise ValueError(f"Top stage ('{data['stages'][0]['name']}') has count 0; nothing to measure")


def analyze(data: dict[str, Any]) -> dict[str, Any]:
    """Compute conversion, drop-off, cumulative, and bottleneck."""
    _validate(data)
    stages = data["stages"]
    rows: list[dict[str, Any]] = []
    top = stages[0]["count"]
    for i, s in enumerate(stages):
        cur = s["count"]
        if i == 0:
            conv = 1.0
            drop_abs = 0
            drop_rate = 0.0
        else:
            prev = stages[i - 1]["count"]
            conv = cur / prev if prev else None  # None: prior stage empty, rate undefined
            drop_abs = prev - cur
            drop_rate = None if conv is None else 1.0 - conv
        rows.append(
            {
                "index": i,
                "name": s["name"],
                "stage": s.get("stage"),
                "count": cur,
                "conversion_from_prev": conv,
                "drop_absolute": drop_abs,
                "drop_rate": drop_rate,
                "cumulative_conversion": cur / top,
                "counter_metric": s.get("counter_metric"),
            }
        )

    # Largest absolute drop and largest relative drop (excluding stage 0)
    transitions = [r for r in rows[1:] if r["conversion_from_prev"] is not None]
    if transitions:
        worst_abs = max(transitions, key=lambda r: r["drop_absolute"])
        if worst_abs["drop_absolute"] <= 0:
            worst_abs = None
        worst_rate = min(transitions, key=lambda r: r["conversion_from_prev"])
    else:
        worst_abs = worst_rate = None
    # Top-of-funnel stages almost always lose the most, which says little. The actionable
    # bottleneck is the worst conversion once users are in the product (past acquisition).
    inside = [r for r in transitions if r.get("stage") not in ("acquisition", "awareness")] or transitions[1:]
    worst_inside = min(inside, key=lambda r: r["conversion_from_prev"]) if inside else None

    result = {
        "name": data.get("name", "Funnel"),
        "cohort": data.get("cohort", ""),
        "framework": data.get("framework", "AARRR"),
        "stages": rows,
        "bottleneck_absolute": worst_abs,
        "bottleneck_rate": worst_rate,
        "bottleneck_post_acquisition": worst_inside,
        "overall_top_to_bottom": rows[-1]["cumulative_conversion"] if rows else 0,
        "stages_read": len(rows),
    }
    result["findings"] = find_issues(result)
    result["next_actions"] = next_actions(result)
    result["verdict"] = (
        "PASS" if not result["findings"] else f"FIX {len(result['findings'])} issue(s)"
    )
    return result


def find_issues(a: dict[str, Any]) -> list[dict[str, str]]:
    """Grounded findings: each quotes input values, names the rule, gives a fix."""
    out: list[dict[str, str]] = []
    rows = a["stages"]
    for r in rows[1:]:
        prev = rows[r["index"] - 1]
        if r["count"] > prev["count"]:
            out.append({
                "rule": "nested-counts",
                "stage": r["name"],
                "evidence": f"'{r['name']}' has {r['count']} users, more than the prior stage "
                            f"'{prev['name']}' ({prev['count']}).",
                "fix": f"Count only users from the same cohort who reached '{prev['name']}' first, "
                       f"or reorder the stages; a funnel cannot grow between steps.",
            })
    bn = a.get("bottleneck_post_acquisition")
    for r in rows[1:]:
        if r.get("stage") in ("acquisition", "awareness"):
            continue
        cv = r["conversion_from_prev"]
        if cv is not None and cv < MIN_POST_ACQ_CONVERSION and r["count"] <= rows[r["index"] - 1]["count"]:
            out.append({
                "rule": f"post-acquisition conversion below {_pct(MIN_POST_ACQ_CONVERSION)} (internal heuristic)",
                "stage": r["name"],
                "evidence": f"'{rows[r['index'] - 1]['name']}' -> '{r['name']}': "
                            f"{rows[r['index'] - 1]['count']} -> {r['count']} = {_pct(cv)}.",
                "fix": f"Take this step first: set primary metric 'conversion {rows[r['index'] - 1]['name']} -> "
                       f"{r['name']}' (now {_pct(cv)}), write one hypothesis for why users stall, and "
                       f"watch 5 sessions that stop before '{r['name']}'.",
            })
    if bn and not bn.get("counter_metric"):
        nxt = rows[bn["index"] + 1] if bn["index"] + 1 < len(rows) else None
        floor = (f"'{nxt['name']}' conversion must stay above {_pct(nxt['conversion_from_prev'])}"
                 if nxt and nxt["conversion_from_prev"] is not None and nxt["conversion_from_prev"] <= 1 else "D7 retention must not fall")
        out.append({
            "rule": "bottleneck stage needs a counter-metric",
            "stage": bn["name"],
            "evidence": f"Worst past-acquisition stage '{bn['name']}' ({_pct(bn['conversion_from_prev'])}) has no counter_metric.",
            "fix": f"Add to that stage: \"counter_metric\": \"{floor}\".",
        })
    for r in rows:
        if r["count"] < MIN_STAGE_COUNT:
            out.append({
                "rule": f"stage below {MIN_STAGE_COUNT} users (internal heuristic: too noisy)",
                "stage": r["name"],
                "evidence": f"'{r['name']}' has {r['count']} users.",
                "fix": "Widen the cohort window or merge cohorts until each stage has enough users before comparing rates.",
            })
    if not any((r.get("stage") or "") == "activation" for r in rows):
        out.append({
            "rule": "activation stage missing",
            "stage": "-",
            "evidence": "No stage has \"stage\": \"activation\".",
            "fix": "Tag the aha-event stage \"stage\": \"activation\" (count + window + action, e.g. '3 docs in 7 days').",
        })
    if not str(a.get("cohort") or "").strip():
        out.append({
            "rule": "cohort window missing",
            "stage": "-",
            "evidence": "'cohort' is empty; a snapshot funnel mixes cohorts.",
            "fix": "Add \"cohort\": \"<who signed up, which dates>\" or pass --cohort.",
        })
    return out


def next_actions(a: dict[str, Any]) -> list[str]:
    acts: list[str] = []
    bn = a.get("bottleneck_post_acquisition")
    if bn:
        acts.append(f"Investigate stage {bn['index']} '{bn['name']}' ({_pct(bn['conversion_from_prev'])} from prior): one hypothesis, one primary metric.")
    if any(f["rule"] == "nested-counts" for f in a["findings"]):
        acts.insert(0, "Re-pull counts so each stage is a subset of the prior one.")
    if any(f["rule"].startswith("stage below") for f in a["findings"]):
        acts.append("Widen the cohort window so every stage has 30+ users.")
    if any(f["rule"] in ("cohort window missing", "activation stage missing") for f in a["findings"]):
        acts.append("Fill in the missing cohort / activation stage tag in the input.")
    return acts[:3]


# ============================================================
# Formatters
# ============================================================


def fmt_json(a: dict[str, Any]) -> str:
    return json.dumps(
        {"schema": SCHEMA, "generated_at": _now_iso(), "data": a}, indent=2
    )


def _findings_md(a: dict[str, Any]) -> list[str]:
    out = ["", "## Findings", ""]
    if not a["findings"]:
        out.append("None.")
    for n, f in enumerate(a["findings"], 1):
        out += [f"{n}. **{f['rule']}** (stage: {f['stage']})  ",
                f"   Evidence: {f['evidence']}  ",
                f"   Fix: {f['fix']}"]
    if a["next_actions"]:
        out += ["", "## Next actions", ""]
        out += [f"{n}. {t}" for n, t in enumerate(a["next_actions"], 1)]
    return out


def _head(a: dict[str, Any]) -> str:
    return f"{a['verdict']} -- read {a['stages_read']} stages from {a.get('source', 'input')}"


def fmt_markdown(a: dict[str, Any]) -> str:
    lines = [
        _head(a),
        "",
        f"# Funnel Analysis: {a['name']}",
        "",
        f"**Framework:** {a['framework']}  ",
        f"**Cohort:** {a['cohort']}  ",
        f"**Overall top-to-bottom conversion:** {_pct(a['overall_top_to_bottom'])}",
        "",
        "## Stage-by-stage",
        "",
        "| # | Stage | Bucket | Count | Conv. from prev | Drop (abs) | Drop rate | Cumulative | Counter-metric |",
        "|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for r in a["stages"]:
        lines.append(
            "| {i} | {n} | {b} | {c} | {cv} | {da} | {dr} | {cu} | {cm} |".format(
                i=r["index"],
                n=r["name"],
                b=r.get("stage") or "",
                c=r["count"],
                cv="-" if r["index"] == 0 else _pct(r["conversion_from_prev"]),
                da="-" if r["index"] == 0 else r["drop_absolute"],
                dr="-" if r["index"] == 0 else _pct(r["drop_rate"]),
                cu=_pct(r["cumulative_conversion"]),
                cm=r.get("counter_metric") or "(none)",
            )
        )

    lines += ["", "## Bottlenecks", ""]
    if a.get("bottleneck_absolute"):
        ba = a["bottleneck_absolute"]
        lines.append(
            f"- **Largest absolute drop:** stage {ba['index']} "
            f"({ba['name']}) -- lost {ba['drop_absolute']} users "
            f"({_pct(ba['drop_rate'])} of the prior stage)."
        )
    if a.get("bottleneck_rate"):
        br = a["bottleneck_rate"]
        lines.append(
            f"- **Worst conversion rate:** stage {br['index']} "
            f"({br['name']}) -- only {_pct(br['conversion_from_prev'])} "
            f"converted from the prior stage."
        )
    if a.get("bottleneck_post_acquisition"):
        bi = a["bottleneck_post_acquisition"]
        lines.append(
            f"- **Worst conversion past acquisition (start here):** stage {bi['index']} "
            f"({bi['name']}) -- {_pct(bi['conversion_from_prev'])} converted from the prior stage."
        )

    lines += _findings_md(a)
    lines += ["", "## Funnel diagram", "", _mermaid_block(a), ""]
    lines += ["---", f"_Generated {_now_iso()}_"]
    return "\n".join(lines)


def _mermaid_block(a: dict[str, Any]) -> str:
    return "\n".join(["```mermaid", fmt_mermaid_raw(a), "```"])


def fmt_mermaid_raw(a: dict[str, Any]) -> str:
    lines = ["flowchart LR"]
    stages = a["stages"]
    for i, r in enumerate(stages):
        label = (r["name"][:60] + "...") if len(r["name"]) > 63 else r["name"]
        label = label.replace('"', "'")
        lines.append(f'    S{i}["{label}<br/>{r["count"]}"]')
    for i in range(1, len(stages)):
        conv = _pct(stages[i]["conversion_from_prev"]).replace("%", " pct")
        lines.append(f"    S{i-1} -->|{conv}| S{i}")

    ba = a.get("bottleneck_absolute")
    br = a.get("bottleneck_rate")
    note_lines = []
    if ba:
        note_lines.append(
            f"Largest abs drop at S{ba['index']}: -{ba['drop_absolute']} users"
        )
    if br and (not ba or br["index"] != ba["index"]):
        note_lines.append(
            f"Worst conv at S{br['index']}: {_pct(br['conversion_from_prev'])}"
        )
    if note_lines:
        joined = " / ".join(note_lines).replace('"', "'")
        lines.append(f'    BN["BOTTLENECK: {joined}"]')
        lines.append("    style BN fill:#fde68a,stroke:#b45309")
    return "\n".join(lines)


def fmt_mermaid(a: dict[str, Any]) -> str:
    return _mermaid_block(a)


def fmt_confluence(a: dict[str, Any]) -> str:
    def esc(s: Any) -> str:
        return html.escape(str(s)) if s is not None else ""

    out = [
        f"<h2>Funnel Analysis: {esc(a['name'])}</h2>",
        f"<p><strong>Framework:</strong> {esc(a['framework'])} | "
        f"<strong>Cohort:</strong> {esc(a['cohort'])} | "
        f"<strong>Overall conversion:</strong> {_pct(a['overall_top_to_bottom'])}</p>",
        "<h3>Stage-by-stage</h3>",
        "<table><tr>"
        "<th>#</th><th>Stage</th><th>Bucket</th><th>Count</th>"
        "<th>Conv. from prev</th><th>Drop (abs)</th>"
        "<th>Drop rate</th><th>Cumulative</th><th>Counter-metric</th>"
        "</tr>",
    ]
    for r in a["stages"]:
        out.append(
            "<tr><td>{i}</td><td>{n}</td><td>{b}</td><td>{c}</td>"
            "<td>{cv}</td><td>{da}</td><td>{dr}</td><td>{cu}</td>"
            "<td>{cm}</td></tr>".format(
                i=r["index"],
                n=esc(r["name"]),
                b=esc(r.get("stage") or ""),
                c=r["count"],
                cv="-" if r["index"] == 0 else _pct(r["conversion_from_prev"]),
                da="-" if r["index"] == 0 else r["drop_absolute"],
                dr="-" if r["index"] == 0 else _pct(r["drop_rate"]),
                cu=_pct(r["cumulative_conversion"]),
                cm=esc(r.get("counter_metric") or "(none)"),
            )
        )
    out.append("</table>")
    out.append("<h3>Bottlenecks</h3>")
    if a.get("bottleneck_absolute"):
        ba = a["bottleneck_absolute"]
        out.append(
            '<ac:structured-macro ac:name="warning"><ac:rich-text-body>'
            f"<p><strong>Largest absolute drop</strong> at stage {ba['index']} "
            f"({esc(ba['name'])}): {ba['drop_absolute']} users "
            f"({_pct(ba['drop_rate'])} of the prior stage).</p>"
            "</ac:rich-text-body></ac:structured-macro>"
        )
    if a.get("bottleneck_rate"):
        br = a["bottleneck_rate"]
        out.append(
            '<ac:structured-macro ac:name="info"><ac:rich-text-body>'
            f"<p><strong>Worst conversion rate</strong> at stage {br['index']} "
            f"({esc(br['name'])}): "
            f"{_pct(br['conversion_from_prev'])} from the prior stage.</p>"
            "</ac:rich-text-body></ac:structured-macro>"
        )
    out.append("<h3>Findings</h3>")
    out.append(f"<p>{esc(_head(a))}</p><ul>" + "".join(
        f"<li><strong>{esc(f['rule'])}</strong>: {esc(f['evidence'])} Fix: {esc(f['fix'])}</li>"
        for f in a["findings"]) + "</ul>")
    out.append("<h3>Funnel diagram</h3>")
    out.append(
        '<ac:structured-macro ac:name="code">'
        '<ac:parameter ac:name="language">none</ac:parameter>'
        "<ac:plain-text-body><![CDATA["
        + fmt_mermaid_raw(a)
        + "]]></ac:plain-text-body></ac:structured-macro>"
    )
    return "\n".join(out)


def fmt_notion(a: dict[str, Any]) -> str:
    lines = [
        f"## Funnel Analysis: {a['name']}",
        "",
        f"**Framework:** {a['framework']} | **Cohort:** {a['cohort']}",
        "",
        f"> [!TIP]",
        f"> Overall top-to-bottom conversion: {_pct(a['overall_top_to_bottom'])}",
        "",
        "### Stage-by-stage",
        "",
        "| # | Stage | Count | Conv. | Drop (abs) | Cumulative | Counter-metric |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for r in a["stages"]:
        lines.append(
            "| {i} | {n} | {c} | {cv} | {da} | {cu} | {cm} |".format(
                i=r["index"],
                n=r["name"],
                c=r["count"],
                cv="-" if r["index"] == 0 else _pct(r["conversion_from_prev"]),
                da="-" if r["index"] == 0 else r["drop_absolute"],
                cu=_pct(r["cumulative_conversion"]),
                cm=r.get("counter_metric") or "-",
            )
        )

    lines += ["", "### Bottlenecks", ""]
    if a.get("bottleneck_absolute"):
        ba = a["bottleneck_absolute"]
        lines.append(
            f"> [!WARNING]"
        )
        lines.append(
            f"> Largest absolute drop: stage {ba['index']} ({ba['name']}) -- "
            f"{ba['drop_absolute']} users lost ({_pct(ba['drop_rate'])} of prior)."
        )
        lines.append("")
    if a.get("bottleneck_rate"):
        br = a["bottleneck_rate"]
        lines.append(f"> [!NOTE]")
        lines.append(
            f"> Worst conversion rate: stage {br['index']} ({br['name']}) -- "
            f"{_pct(br['conversion_from_prev'])} from prior stage."
        )
        lines.append("")
    lines += [""] + _findings_md(a)[1:] + ["", "### Funnel diagram", "", _mermaid_block(a), ""]
    return "\n".join(lines)


def fmt_linear(a: dict[str, Any]) -> str:
    lines = [
        f"**Funnel: {a['name']}**",
        "",
        f"Framework: {a['framework']} | Cohort: {a['cohort']}",
        f"Overall conversion: {_pct(a['overall_top_to_bottom'])}",
        "",
        "**Stages**",
    ]
    for r in a["stages"]:
        if r["index"] == 0:
            lines.append(f"- {r['name']}: {r['count']} (top of funnel)")
        else:
            lines.append(
                f"- {r['name']}: {r['count']} "
                f"(conv {_pct(r['conversion_from_prev'])}, "
                f"-{r['drop_absolute']} from prev) "
                f"~~{_priority_tag(r['drop_rate'])}~~"
            )
            if r.get("counter_metric"):
                lines.append(f"  - counter-metric: {r['counter_metric']}")

    lines += ["", f"**{_head(a)}**"]
    for f in a["findings"]:
        lines.append(f"- {f['rule']}: {f['evidence']} Fix: {f['fix']}")
    lines += ["", "**Bottlenecks**"]
    if a.get("bottleneck_absolute"):
        ba = a["bottleneck_absolute"]
        lines.append(
            f"- ~~Urgent~~ largest abs drop at stage {ba['index']} "
            f"({ba['name']}): -{ba['drop_absolute']} users"
        )
    if a.get("bottleneck_rate"):
        br = a["bottleneck_rate"]
        lines.append(
            f"- ~~High~~ worst rate at stage {br['index']} "
            f"({br['name']}): {_pct(br['conversion_from_prev'])}"
        )
    return "\n".join(lines)


def _priority_tag(drop_rate: float | None) -> str:
    if drop_rate is None:
        return "Low"
    if drop_rate >= 0.6:
        return "Urgent"
    if drop_rate >= 0.4:
        return "High"
    if drop_rate >= 0.2:
        return "Medium"
    return "Low"


FORMATTERS = {
    "json": fmt_json,
    "markdown": fmt_markdown,
    "text": fmt_markdown,
    "mermaid": fmt_mermaid,
    "confluence": fmt_confluence,
    "notion": fmt_notion,
    "linear": fmt_linear,
}


# ============================================================
# CLI
# ============================================================


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Analyze an activation / Pirate Metrics funnel from JSON. "
        "Exit 0 no findings, 1 findings, 2 unusable input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python funnel_analyzer.py funnel.json\n"
            "  python funnel_analyzer.py --input funnel.json --format mermaid\n"
            "  python funnel_analyzer.py --demo --format json   # labelled DEMO DATA\n"
        ),
    )
    p.add_argument("path", nargs="?", help="Path to JSON funnel definition")
    p.add_argument("--input", help="Path to JSON funnel definition (same as positional)")
    p.add_argument("--demo", action="store_true", help="Use built-in DEMO DATA funnel")
    p.add_argument(
        "--format",
        choices=list(FORMATTERS.keys()),
        default="text",
        help="Output format (default: text, same as markdown)",
    )
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    p.add_argument("--output", help="Write to file instead of stdout")
    p.add_argument("--name", help="Override funnel name")
    p.add_argument("--cohort", help="Override cohort label")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.json:
        args.format = "json"
    path = args.input or args.path

    if args.demo:
        data = json.loads(json.dumps(DEMO_DATA))  # deep copy
        data["name"] = "DEMO DATA: " + data["name"]
        source = "DEMO DATA"
    elif path:
        source = path
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            print(f"ERROR: input file not found: {path}", file=sys.stderr)
            return 2
        except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
            print(f"ERROR: cannot read {path} as JSON: {e}", file=sys.stderr)
            return 2
    else:
        print("ERROR: give a funnel JSON file (positional or --input), or --demo", file=sys.stderr)
        return 2

    try:
        _validate(data)
        if args.name:
            data["name"] = args.name
        if args.cohort:
            data["cohort"] = args.cohort
        analysis = analyze(data)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    analysis["source"] = source

    rendered = FORMATTERS[args.format](analysis)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(rendered)
            if not rendered.endswith("\n"):
                f.write("\n")
    else:
        sys.stdout.write(rendered)
        if not rendered.endswith("\n"):
            sys.stdout.write("\n")
    return 1 if analysis["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
