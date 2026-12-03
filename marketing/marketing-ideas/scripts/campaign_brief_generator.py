#!/usr/bin/env python3
"""Campaign Brief Generator - turn a campaign config into a paste-ready brief.

Required in the config: name, objective, audience, budget (number > 0), duration_weeks
(integer >= 1), channels (non-empty list), start_date (YYYY-MM-DD). Nothing is invented:
a missing field is an error (exit 2), not a default.

Budget split: uses "channel_weights" from your config if present, otherwise an equal split
(labelled as such). Phases are a generic timeline scaffold scaled to duration. KPIs,
creative_requirements and risks are used as supplied; if kpis are omitted, metric NAMES
(no targets) are suggested from "objective_type". Risks are computed from your inputs.

Exit codes: 0 brief written, 2 unusable input.

Usage:
    python3 campaign_brief_generator.py config.json
    python3 campaign_brief_generator.py config.json --format json
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta

REQUIRED = ["name", "objective", "audience", "budget", "duration_weeks", "channels", "start_date"]
KPI_NAMES = {
    "leads": ["Total leads", "Cost per lead", "Lead-to-opportunity rate"],
    "awareness": ["Impressions", "Reach", "Branded search volume"],
    "revenue": ["Revenue generated", "ROAS", "Pipeline value"],
    "retention": ["Churn rate change", "Re-engagement rate", "Active users"],
    "traffic": ["Sessions", "Unique visitors", "Engaged-session rate"],
}


class Unusable(Exception):
    pass


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
    except FileNotFoundError:
        raise Unusable(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise Unusable(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise Unusable(f"{path} is not valid JSON ({exc.msg} at line {exc.lineno})")
    if not isinstance(cfg, dict):
        raise Unusable("config must be a JSON object")
    missing = [k for k in REQUIRED if cfg.get(k) in (None, "", [], {})]
    if missing:
        raise Unusable("missing required field(s): " + ", ".join(missing))
    for k in ("name", "objective", "audience"):
        if not isinstance(cfg[k], str):
            raise Unusable(f'"{k}" must be a string')
    if isinstance(cfg["budget"], bool) or not isinstance(cfg["budget"], (int, float)) or cfg["budget"] <= 0:
        raise Unusable(f'"budget" must be a number > 0, got {json.dumps(cfg["budget"])}')
    if isinstance(cfg["duration_weeks"], bool) or not isinstance(cfg["duration_weeks"], int) or cfg["duration_weeks"] < 1:
        raise Unusable(f'"duration_weeks" must be an integer >= 1, got {json.dumps(cfg["duration_weeks"])}')
    if not isinstance(cfg["channels"], list) or not all(isinstance(c, str) and c for c in cfg["channels"]):
        raise Unusable('"channels" must be a list of channel names')
    if len(set(cfg["channels"])) != len(cfg["channels"]):
        raise Unusable('"channels" contains duplicates')
    try:
        datetime.strptime(str(cfg["start_date"]), "%Y-%m-%d")
    except ValueError:
        raise Unusable(f'"start_date" must be YYYY-MM-DD, got {json.dumps(cfg["start_date"])}')
    w = cfg.get("channel_weights")
    if w is not None:
        if not isinstance(w, dict) or set(w) != set(cfg["channels"]) or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in w.values()):
            raise Unusable('"channel_weights" must give a positive number for exactly every channel')
    return cfg


def generate(cfg):
    start = datetime.strptime(cfg["start_date"], "%Y-%m-%d")
    weeks = cfg["duration_weeks"]
    end = start + timedelta(weeks=weeks)
    chans = cfg["channels"]
    weights = cfg.get("channel_weights") or {c: 1 for c in chans}
    basis = "your channel_weights" if cfg.get("channel_weights") else "equal split (no channel_weights supplied)"
    tot = sum(weights.values())
    alloc = [{"channel": c, "budget": round(cfg["budget"] * weights[c] / tot, 2),
              "percent": round(weights[c] / tot * 100, 1)} for c in chans]
    if weeks >= 4:
        phases = [(1, 1, "Setup", ["Finish creative", "Set up tracking and UTM tags", "Configure channels"]),
                  (2, 2, "Launch", ["Go live on all channels", "Check tracking fires"]),
                  (3, max(3, weeks - 1), "Optimize", ["Compare channel results", "Shift budget to the best performer"]),
                  (weeks, weeks, "Wrap-up", ["Final report against KPIs", "Record learnings"])]
    elif weeks >= 2:
        phases = [(1, 1, "Setup and launch", ["Go live", "Check tracking fires"]),
                  (2, weeks, "Run and report", ["Compare channel results", "Final report against KPIs"])]
    else:
        phases = [(1, 1, "Setup, run and report", ["Go live", "Report against KPIs"])]
    phases = [{"phase": n, "week_start": a, "week_end": b, "tasks": t} for a, b, n, t in phases]
    kpis, kpi_note = cfg.get("kpis"), "supplied"
    if not kpis:
        kpis = KPI_NAMES.get(cfg.get("objective_type"), [])
        kpi_note = "suggested metric names, no targets" if kpis else "none: set kpis or objective_type"
    creative = cfg.get("creative_requirements") or [f"Creative and copy for {c}" for c in chans]
    risks = list(cfg.get("risks") or [])
    if not re.search(r"\d", cfg["objective"]):
        risks.append(f'Objective has no number ("{cfg["objective"]}"); success cannot be judged. Fix: add a target, e.g. "... 500 qualified leads by {end.strftime("%Y-%m-%d")}".')
    if not cfg.get("kpis"):
        risks.append("No KPI targets supplied; set a target and owner for each metric before launch.")
    per_week = cfg["budget"] / weeks
    risks.append(f"Spend pace is {cfg['budget'] / weeks:,.0f} per week across {len(chans)} channel(s) "
                 f"(about {per_week / len(chans):,.0f} per channel per week); confirm each channel can use that.")
    return {
        "campaign_name": cfg["name"], "objective": cfg["objective"], "audience": cfg["audience"],
        "segments": cfg.get("segments", []),
        "budget": {"total": cfg["budget"], "currency": cfg.get("currency", "USD"), "basis": basis, "allocation": alloc},
        "timeline": {"start_date": start.strftime("%Y-%m-%d"), "end_date": end.strftime("%Y-%m-%d"),
                     "duration_weeks": weeks, "phases": phases},
        "channels": chans, "kpis": kpis, "kpi_source": kpi_note,
        "creative_requirements": creative, "risks": risks,
        "read": {"fields_read": [k for k in REQUIRED if k in cfg]},
    }


def render(b):
    cur = b["budget"]["currency"]
    o = [f"PASS: brief generated for '{b['campaign_name']}' from {len(b['read']['fields_read'])} required fields", "",
         f"# Campaign brief: {b['campaign_name']}", "",
         f"- **Objective:** {b['objective']}", f"- **Audience:** {b['audience']}"]
    if b["segments"]:
        o.append(f"- **Segments:** {', '.join(b['segments'])}")
    o += [f"- **Budget:** {b['budget']['total']:,.0f} {cur} ({b['budget']['basis']})",
          f"- **Dates:** {b['timeline']['start_date']} to {b['timeline']['end_date']} ({b['timeline']['duration_weeks']} weeks)",
          "", "## Budget allocation", "| Channel | Budget | Share |", "|---|---|---|"]
    o += [f"| {a['channel']} | {a['budget']:,.0f} {cur} | {a['percent']}% |" for a in b["budget"]["allocation"]]
    o += ["", "## Timeline"]
    for p in b["timeline"]["phases"]:
        o.append(f"- Week {p['week_start']}-{p['week_end']}: **{p['phase']}** ({'; '.join(p['tasks'])})")
    o += ["", f"## KPIs ({b['kpi_source']})"] + [f"- {k}" for k in b["kpis"]]
    o += ["", "## Creative requirements"] + [f"- [ ] {c}" for c in b["creative_requirements"]]
    o += ["", "## Risks and gaps"] + [f"- {r}" for r in b["risks"]]
    return "\n".join(o)


def main():
    p = argparse.ArgumentParser(description="Generate a campaign brief from a JSON config")
    p.add_argument("input", nargs="?", help="JSON config file")
    p.add_argument("--input", dest="input_opt")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    if not path:
        print("error: no config file given (see --help)", file=sys.stderr)
        return 2
    try:
        brief = generate(load(path))
    except Unusable as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(brief, indent=2) if (a.format == "json" or a.json) else render(brief))
    return 0


if __name__ == "__main__":
    sys.exit(main())
