#!/usr/bin/env python3
"""Build a sequenced internal communication plan from a change description.

Usage:
    python3 comms_sequencer.py change.json [--format text|json]
    python3 comms_sequencer.py --input change.json

Input JSON shape:
    {"change": {"name": "...", "type": "reorg", "reversible": false,
                "embargoed": false, "effective_date": "2026-09-01"},
     "audiences": [{"name": "Platform team", "impact": "high",
                    "headcount": 24, "role": "ic"}]}

Required: change.type, change.reversible and change.embargoed (true/false), and per
audience a name, impact (high|medium|low), headcount (integer >= 0) and role
(exec|manager|customer-facing|ic|external). change.effective_date (YYYY-MM-DD) is
required for the plan to satisfy "what changed"; its absence is a finding.
Nothing is defaulted.

Exit codes: 0 plan produced with no warnings, 1 plan produced with warnings that need a
decision, 2 unusable input.

The impact weights, radius bands, lead times and the T+3/7/14/28 follow-up cadence are
internal heuristics for planning, not published benchmarks.
"""

import argparse
import datetime
import json
import sys
from typing import Any, Dict, List

IMPACT_WEIGHT = {"high": 1.0, "medium": 0.4, "low": 0.05}

# Lower rank number = briefed earlier.
ROLE_RANK = {
    "exec": 0,
    "manager": 1,
    "customer-facing": 2,
    "ic": 3,
    "external": 4,
}

# Change types that must never carry an open feedback window.
IRREVERSIBLE_TYPES = {"reorg", "layoff", "shutdown", "acquisition", "leadership-change"}


def validate(data: Any) -> None:
    """Raise ValueError naming every problem in the input."""
    if not isinstance(data, dict):
        raise ValueError("input JSON must be an object with 'change' and 'audiences'")
    change, auds = data.get("change"), data.get("audiences")
    problems: List[str] = []
    if not isinstance(change, dict):
        raise ValueError("input JSON must contain a 'change' object")
    if not isinstance(auds, list) or not auds:
        raise ValueError("input JSON must contain a non-empty 'audiences' array")
    if not str(change.get("type") or "").strip():
        problems.append("change.type is required (e.g. reorg, policy, migration)")
    for key in ("reversible", "embargoed"):
        if not isinstance(change.get(key), bool):
            problems.append(f"change.{key} must be true or false (got {change.get(key)!r})")
    eff = change.get("effective_date")
    if eff not in (None, ""):
        try:
            datetime.date.fromisoformat(str(eff))
        except ValueError:
            problems.append(f"change.effective_date must be YYYY-MM-DD (got {eff!r})")
    for i, aud in enumerate(auds, 1):
        if not isinstance(aud, dict):
            problems.append(f"audiences[{i}] must be an object (got {aud!r})")
            continue
        label = f"audiences[{i}]"
        if not str(aud.get("name") or "").strip():
            problems.append(f"{label}.name is required")
        if str(aud.get("impact", "")).lower() not in IMPACT_WEIGHT:
            problems.append(f"{label}.impact must be high, medium or low (got {aud.get('impact')!r})")
        if str(aud.get("role", "")).lower() not in ROLE_RANK:
            problems.append(f"{label}.role must be one of {', '.join(ROLE_RANK)} (got {aud.get('role')!r})")
        hc = aud.get("headcount")
        if isinstance(hc, bool) or not isinstance(hc, int) or hc < 0:
            problems.append(f"{label}.headcount must be an integer >= 0 (got {hc!r})")
    if problems:
        raise ValueError("invalid change description: " + "; ".join(problems))


def blast_radius(audiences: List[Dict[str, Any]]) -> int:
    """Return the count of people whose work or employment materially changes."""
    total = 0.0
    for aud in audiences:
        weight = IMPACT_WEIGHT.get(str(aud.get("impact", "low")).lower(), 0.05)
        total += weight * float(aud.get("headcount", 0))
    return int(round(total))


def radius_band(radius: int) -> Dict[str, Any]:
    """Map a blast radius to its sequencing pattern, lead time, and enablement need."""
    if radius <= 10:
        return {"band": "1-10", "lead_days": 0, "manager_enablement": False,
                "pattern": "Direct 1:1 conversations, then a quiet team note"}
    if radius <= 50:
        return {"band": "11-50", "lead_days": 2, "manager_enablement": True,
                "pattern": "Manager brief -> team meetings -> written follow-up"}
    if radius <= 250:
        return {"band": "51-250", "lead_days": 4, "manager_enablement": True,
                "pattern": "Exec brief -> manager brief + FAQ -> all-hands -> written"}
    return {"band": "250+", "lead_days": 7, "manager_enablement": True,
            "pattern": "Influencer pre-brief -> exec -> manager -> all-hands -> 2-week reinforcement"}


def order_audiences(audiences: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Order audiences by role rank first, then by impact weight descending."""
    def key(aud: Dict[str, Any]) -> Any:
        role = str(aud.get("role", "ic")).lower()
        impact = str(aud.get("impact", "low")).lower()
        return (ROLE_RANK.get(role, 3), -IMPACT_WEIGHT.get(impact, 0.05),
                str(aud.get("name", "")))
    return sorted(audiences, key=key)


def build_sequence(change: Dict[str, Any],
                   audiences: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Produce the ordered communication steps with T-offsets in days."""
    radius = blast_radius(audiences)
    band = radius_band(radius)
    embargoed = bool(change.get("embargoed", False))
    lead = 0 if embargoed else band["lead_days"]
    steps: List[Dict[str, Any]] = []

    if embargoed:
        steps.append({
            "offset_days": 0,
            "step": "Simultaneous broadcast (embargo)",
            "audience": "all affected groups at once",
            "channel": "email + all-hands same hour",
            "note": "Embargo forbids cascade. State in the message that managers "
                    "could not be briefed first, and why.",
        })
    else:
        offset = -lead
        for aud in order_audiences(audiences):
            role = str(aud.get("role", "ic")).lower()
            impact = str(aud.get("impact", "low")).lower()
            if role == "exec":
                step_offset, channel = offset, "small-group briefing"
            elif role == "manager":
                step_offset = offset + max(lead - 2, 0)
                channel = "manager brief + talk track + FAQ"
            elif role == "customer-facing":
                step_offset = offset + max(lead - 1, 0)
                channel = "team session + holding statement"
            elif role == "external":
                step_offset, channel = 1, "partner note / customer email"
            else:
                step_offset, channel = 0, "all-hands then written broadcast"
            steps.append({
                "offset_days": step_offset,
                "step": f"Brief {aud.get('name', 'audience')}",
                "audience": f"{aud.get('name', 'audience')} "
                            f"({aud.get('headcount', 0)} people, {impact} impact)",
                "channel": channel,
                "note": "High-impact group: deliver live, not in writing first."
                        if impact == "high" else "Written delivery is sufficient.",
            })

    if band["manager_enablement"] and not embargoed:
        steps.append({
            "offset_days": -max(lead - 2, 1),
            "step": "Manager enablement session",
            "audience": "all people managers in scope",
            "channel": "60-min live session + written FAQ",
            "note": "Cover the talk track, what may and may not be repeated, "
                    "and the three questions they will be asked first.",
        })

    steps.extend([
        {"offset_days": 3, "step": "FAQ update", "audience": "all recipients",
         "channel": "shared doc + link in original thread",
         "note": "Publish the real questions asked, not the anticipated ones."},
        {"offset_days": 7, "step": "Manager check-in", "audience": "people managers",
         "channel": "existing manager forum",
         "note": "Surface where the message did not land."},
        {"offset_days": 14, "step": "Progress note", "audience": "all recipients",
         "channel": "written, short", "note": "Under 150 words. What has happened since."},
        {"offset_days": 28, "step": "Close-out", "audience": "all recipients",
         "channel": "written", "note": "Confirm the change is done and retire the FAQ."},
    ])
    return sorted(steps, key=lambda s: s["offset_days"])


def plan(data: Dict[str, Any]) -> Dict[str, Any]:
    """Assemble the full communication plan from the input payload."""
    validate(data)
    change = data["change"]
    audiences = data["audiences"]

    radius = blast_radius(audiences)
    band = radius_band(radius)
    ctype = str(change.get("type", "")).lower()
    reversible = change["reversible"]
    feedback = "none - do not solicit input on a settled decision"
    if reversible and ctype not in IRREVERSIBLE_TYPES:
        feedback = "5-10 business days, scoped to what is genuinely still open"

    warnings: List[str] = []
    if reversible and ctype in IRREVERSIBLE_TYPES:
        warnings.append(
            f"change.type '{ctype}' is marked reversible; fix: set reversible to false and "
            "remove any feedback invitation, or change the type if it really is reversible")
    if change["embargoed"] and band["manager_enablement"]:
        names = ", ".join(a["name"] for a in audiences if str(a["role"]).lower() == "manager") \
            or "people managers"
        warnings.append(
            f"embargo removes the manager-first cascade a blast radius of {radius} "
            f"(band {band['band']}) normally needs; fix: state in the message that {names} "
            "could not be briefed first, and why; give them the FAQ in the same hour")
    if not change.get("effective_date"):
        warnings.append("no effective_date supplied; fix: add change.effective_date "
                        "(YYYY-MM-DD) so the message can answer 'what changed and when'")

    return {
        "change": change.get("name", "(unnamed change)"),
        "type": ctype or "unspecified",
        "effective_date": change.get("effective_date", "unspecified"),
        "total_recipients": sum(int(a.get("headcount", 0)) for a in audiences),
        "blast_radius": radius,
        "radius_band": band["band"],
        "pattern": band["pattern"],
        "lead_days": 0 if change.get("embargoed") else band["lead_days"],
        "manager_enablement_required": band["manager_enablement"],
        "feedback_window": feedback,
        "warnings": warnings,
        "sequence": build_sequence(change, audiences),
    }


def output(result: Dict[str, Any], fmt: str) -> None:
    """Print the plan as JSON or human-readable text."""
    n = len(result["warnings"])
    result["verdict"] = ("PASS: plan built, no warnings" if not n else
                         f"FIX {n} issue{'s' if n != 1 else ''}: see warnings")
    if fmt == "json":
        print(json.dumps(result, indent=2))
        return

    print(f"Communication plan: {result['change']}  [{result['type']}]")
    print(f"  effective {result['effective_date']}")
    print(f"  recipients={result['total_recipients']}  blast radius={result['blast_radius']} "
          f"(band {result['radius_band']})")
    print(f"  pattern: {result['pattern']}")
    print(f"  lead time before broadcast: {result['lead_days']} day(s)")
    print(f"  manager enablement: "
          f"{'REQUIRED' if result['manager_enablement_required'] else 'not needed'}")
    print(f"  feedback window: {result['feedback_window']}")
    if result["warnings"]:
        print("\nWarnings:")
        for w in result["warnings"]:
            print(f"  ! {w}")
    print("\nSequence (T = broadcast day):")
    for step in result["sequence"]:
        off = step["offset_days"]
        label = f"T{off:+d}" if off else "T+0"
        print(f"  {label:>5}  {step['step']}")
        print(f"         audience: {step['audience']}")
        print(f"         channel:  {step['channel']}")
        print(f"         note:     {step['note']}")
    print("\nBands, weights and offsets are internal planning heuristics.")
    print(result["verdict"])


def main() -> None:
    """Parse arguments, build the plan, and emit it."""
    parser = argparse.ArgumentParser(
        description="Sequence an internal change communication by audience and blast radius.")
    parser.add_argument("path", nargs="?", help="JSON file with 'change' and 'audiences'")
    parser.add_argument("--input", help="same as the positional path")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="output format (default: text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format
    path = args.input or args.path
    if not path:
        print("Error: no input file given (pass a path or --input)", file=sys.stderr)
        sys.exit(2)

    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        result = plan(data)
    except OSError as exc:
        print(f"Error: cannot read {path}: {exc.strerror}", file=sys.stderr)
        sys.exit(2)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"Error: {path} is not valid JSON ({exc})", file=sys.stderr)
        sys.exit(2)
    except (ValueError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)

    output(result, fmt)
    sys.exit(1 if result["warnings"] else 0)


if __name__ == "__main__":
    main()
