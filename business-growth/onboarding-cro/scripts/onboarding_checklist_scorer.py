#!/usr/bin/env python3
"""Onboarding Checklist Auditor

Audit an onboarding checklist design: item count, quick first win, impact ordering,
CTAs, time estimates, rationale text and UX configuration. No letter grade: each
failed check is a finding that quotes your input and gives a fix.

Input JSON:
  {"items": [{"label": "...", "estimated_minutes": 1, "impact": "high|medium|low",
              "has_cta": true, "rationale": "why it matters"}],
   "config": {"has_progress_indicator": true, "has_completion_celebration": true,
              "is_dismissable": true, "pre_checks_completed": true,
              "persistent_not_blocking": true, "allows_back_navigation": true}}
Config flags you leave out are reported as "not stated", never as pass or fail.
Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 scripts/onboarding_checklist_scorer.py assets/sample_checklist.json
    python3 scripts/onboarding_checklist_scorer.py assets/flawed_checklist.json --format json
"""
import argparse
import json
import sys

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from cro_io import InputError, HEURISTIC_NOTE, load_json, number  # noqa: E402

# Internal heuristics (no published benchmark behind these numbers).
MIN_ITEMS, MAX_ITEMS = 3, 7
FIRST_ITEM_MAX_MINUTES = 2
RATIONALE_SHARE = 0.7
IMPACT = {"high": 3, "medium": 2, "low": 1}

CONFIG_RULES = [
    ("has_progress_indicator", "no progress indicator", "show 'N of M done' with a bar above the list"),
    ("has_completion_celebration", "no completion celebration", "show a short confirmation message when the last item is checked"),
    ("is_dismissable", "checklist cannot be dismissed", "add an 'I'll do this later' control that collapses it to a sidebar card"),
    ("pre_checks_completed", "completed items are not pre-checked", "tick items the user already did (e.g. profile filled at signup) on first render"),
    ("persistent_not_blocking", "checklist is not persistent-and-non-blocking", "render it as a sidebar or card, not a modal"),
    ("allows_back_navigation", "users cannot revisit finished items", "keep completed items clickable"),
]


def _ranked(items):
    """One ordering for both the [ordering] fix and the suggested order: impact, then time."""
    return sorted(items, key=lambda i: (-(IMPACT.get(i["impact"], 2)), i["minutes"] if i["minutes"] is not None else 99))


def audit(data):
    raw = data.get("items")
    if not isinstance(raw, list) or not raw:
        raise InputError('"items" must be a non-empty list')
    items = []
    for i, it in enumerate(raw):
        if not isinstance(it, dict):
            raise InputError(f"item {i + 1} must be an object")
        label = it.get("label")
        if not isinstance(label, str) or not label.strip():
            raise InputError(f"item {i + 1} is missing a \"label\"")
        mins = it.get("estimated_minutes")
        if mins is not None:
            mins = number(mins, f'item "{label}" estimated_minutes')
        impact = it.get("impact")
        if impact is not None and impact not in IMPACT:
            raise InputError(f'item "{label}" impact must be high, medium or low, got {json.dumps(impact)}')
        for flag in ("has_cta",):
            if flag in it and not isinstance(it[flag], bool):
                raise InputError(f'item "{label}" {flag} must be true or false')
        items.append({"label": label.strip(), "minutes": mins, "impact": impact,
                      "has_cta": it.get("has_cta"), "rationale": (it.get("rationale") or "").strip() if isinstance(it.get("rationale"), str) else ""})
    config = data.get("config", {})
    if not isinstance(config, dict):
        raise InputError('"config" must be an object')
    for k, v in config.items():
        if not isinstance(v, bool):
            raise InputError(f'config "{k}" must be true or false')

    F, notes = [], []
    def add(rule, quote, msg, fix):
        F.append({"rule": rule, "quote": quote, "message": msg, "fix": fix})

    n = len(items)
    if n < MIN_ITEMS:
        add("item-count", f"{n} item(s)", f"{n} items is below {MIN_ITEMS}; a checklist adds little at that size",
            "fold these into the first-run screen, or add the missing steps between signup and first value")
    elif n > MAX_ITEMS:
        tail = ", ".join(f'"{i["label"]}"' for i in items[MAX_ITEMS:])
        add("item-count", f"{n} items", f"{n} items exceeds {MAX_ITEMS}",
            f"move these out of the checklist (defer or drop): {tail}")

    first = items[0]
    if first["minutes"] is None:
        notes.append(f'first item "{first["label"]}" has no estimated_minutes; quick-win check not assessed')
    elif first["minutes"] > FIRST_ITEM_MAX_MINUTES:
        fast = [i for i in items[1:] if i["minutes"] is not None and i["minutes"] <= 1]
        fix = (f'put "{fast[0]["label"]}" ({fast[0]["minutes"]:g} min) first' if fast
               else f'split "{first["label"]}" so its first part takes under a minute, or prefill it')
        add("quick-win", f'"{first["label"]}": {first["minutes"]:g} min',
            f"first item takes {first['minutes']:g} min (limit {FIRST_ITEM_MAX_MINUTES})", fix)

    known = [i for i in items if i["impact"]]
    if len(known) < n:
        notes.append(f"{n - len(known)} item(s) have no impact; ordering judged on the {len(known)} that do")
    nums = [IMPACT[i["impact"]] for i in known]
    if any(nums[k] < nums[k + 1] for k in range(len(nums) - 1)):
        order = _ranked(known)
        add("ordering", " > ".join(f'{i["label"]}({i["impact"]})' for i in known),
            "a lower-impact item comes before a higher-impact one",
            "reorder: " + " > ".join(i["label"] for i in order))

    no_cta = [i["label"] for i in items if i["has_cta"] is False]
    if no_cta:
        add("cta", ", ".join(f'"{l}"' for l in no_cta), f"{len(no_cta)}/{n} items have no CTA",
            "give each item one verb-led button (e.g. 'Invite a teammate')")
    unk = [i["label"] for i in items if i["has_cta"] is None]
    if unk:
        notes.append(f"has_cta not stated for: {', '.join(unk)}")
    no_time = [i["label"] for i in items if i["minutes"] is None]
    if no_time:
        add("time-estimate", ", ".join(f'"{l}"' for l in no_time), f"{len(no_time)}/{n} items show no time estimate",
            'add "estimated_minutes" and display it next to each item (e.g. "2 min")')
    with_why = sum(1 for i in items if i["rationale"])
    if with_why < n * RATIONALE_SHARE:
        missing = [i["label"] for i in items if not i["rationale"]]
        add("rationale", f"{with_why}/{n} items explain why", f"fewer than {int(RATIONALE_SHARE*100)}% of items say why they matter",
            "add one sentence of benefit to: " + ", ".join(f'"{l}"' for l in missing))

    for key, msg, fix in CONFIG_RULES:
        if key not in config:
            notes.append(f"config.{key} not stated; not assessed")
        elif config[key] is False:
            add("ux-config", f"{key}=false", msg, fix)

    total = sum(i["minutes"] for i in items if i["minutes"] is not None)
    suggested = [i["label"] for i in _ranked(items)]
    return {
        "verdict": f"FIX {len(F)} issue{'s' if len(F) != 1 else ''}" if F else "PASS",
        "read": {"items": n, "items_with_time": n - len(no_time), "config_flags": len(config)},
        "total_estimated_minutes": total,
        "heuristic_note": HEURISTIC_NOTE,
        "findings": F, "notes": notes,
        "suggested_order": suggested,
        "next_actions": [f["fix"] for f in F[:3]],
    }


def render(r):
    out = [f"VERDICT: {r['verdict']}",
           f"Read {r['read']['items']} items ({r['read']['items_with_time']} with time estimates), "
           f"{r['read']['config_flags']} config flags; stated time {r['total_estimated_minutes']:g} min", ""]
    for f in r["findings"]:
        out += [f"- [{f['rule']}] {f['message']}", f"    input: {f['quote']}", f"    fix: {f['fix']}"]
    for n in r["notes"]:
        out.append(f"note: {n}")
    out += ["", "Suggested order (impact, then time):"] + [f"{i}. {l}" for i, l in enumerate(r["suggested_order"], 1)]
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", r["heuristic_note"], "", r["verdict"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Audit an onboarding checklist design.")
    p.add_argument("input", nargs="?", help="JSON file with items and config")
    p.add_argument("--input", dest="input_opt", help="same as positional")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    try:
        path = a.input_opt or a.input
        if not path:
            raise InputError("no input file given (see assets/sample_checklist.json)")
        result = audit(load_json(path))
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if (a.json or a.format == "json") else render(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
