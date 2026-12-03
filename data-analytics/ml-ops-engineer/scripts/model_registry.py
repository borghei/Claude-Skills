#!/usr/bin/env python3
"""Track model versions, metrics and lifecycle stage in a local JSON registry file.

Commands: register, promote, list, compare. The registry is a JSON list of entries
(name, version, stage, metrics, parameters, timestamps). Promoting a version to
production archives the previous production version of the same model.

compare lines versions up metric by metric and flags a regression: the newest listed
version is worse than the best earlier one on a metric. Direction is a heuristic: names
containing loss, error, rmse, mae, mse, latency, drift or fpr are lower-is-better, all
others higher-is-better; override with --lower-better <metric> ...

Usage:
    python3 model_registry.py --registry reg.json register --name fraud --version v2.3 --metrics '{"f1":0.91}'
    python3 model_registry.py --registry reg.json promote --name fraud --version v2.3 --stage production
    python3 model_registry.py --registry reg.json list --stage production --format json
    python3 model_registry.py --registry reg.json compare --name fraud --versions v2.2 v2.3

Exit codes: 0 done / no regression, 1 compare found a regression,
2 unusable input (unreadable or malformed registry, unknown model/version, duplicate version,
bad stage, bad JSON in --metrics/--params, fewer than two versions to compare).
"""

import argparse
import json
import os
import sys
from datetime import datetime

DEFAULT_REGISTRY = "model_registry.json"
VALID_STAGES = {"development", "staging", "production", "archived", "retired"}
LOWER_HINTS = ("loss", "error", "rmse", "mae", "mse", "latency", "drift", "fpr")
REQUIRED = ("name", "version", "stage", "updated_at")


def _fail(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def _now():
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _load_registry(path, create=False):
    if not os.path.exists(path):
        if create:
            return []
        _fail(f"registry {path} not found; create it with the 'register' command")
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError) as e:
        _fail(f"cannot read registry {path}: {e}")
    except json.JSONDecodeError as e:
        _fail(f"registry {path} is not valid JSON: {e}")
    if not isinstance(data, list) or not all(isinstance(e, dict) and all(k in e for k in REQUIRED) for e in data):
        _fail(f"registry {path} must be a JSON list of entries with {', '.join(REQUIRED)}")
    return data


def _save_registry(registry, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(registry, f, indent=2)


def _find_entry(registry, name, version):
    for e in registry:
        if e["name"] == name and e["version"] == version:
            return e
    return None


def _json_arg(text, flag):
    if not text:
        return {}
    try:
        val = json.loads(text)
    except json.JSONDecodeError:
        _fail(f"{flag} must be valid JSON, got: {text}")
    if not isinstance(val, dict):
        _fail(f"{flag} must be a JSON object, got: {text}")
    return val


def _emit(args, obj, text):
    print(json.dumps(obj, indent=2) if args.fmt == "json" else text)


def cmd_register(args):
    registry = _load_registry(args.registry, create=True)
    if _find_entry(registry, args.name, args.version):
        _fail(f"'{args.name}' {args.version} is already registered; use a new version string or 'promote' to change its stage")
    if args.stage not in VALID_STAGES:
        _fail(f"invalid stage '{args.stage}'; valid: {', '.join(sorted(VALID_STAGES))}")
    metrics = _json_arg(args.metrics, "--metrics")
    bad = [k for k, v in metrics.items() if isinstance(v, bool) or not isinstance(v, (int, float))]
    if bad:
        _fail(f"--metrics values must be numbers; not numeric: {', '.join(bad)}")
    entry = {
        "name": args.name, "version": args.version, "stage": args.stage,
        "registered_at": _now(), "updated_at": _now(),
        "metrics": metrics, "parameters": _json_arg(args.params, "--params"),
        "tags": [t.strip() for t in args.tags.split(",") if t.strip()] if args.tags else [],
        "description": args.description or "", "artifact_path": args.artifact or "",
    }
    registry.append(entry)
    _save_registry(registry, args.registry)
    text = f"Registered {args.name} {args.version} (stage {entry['stage']}) in {args.registry}"
    if metrics:
        text += f"\n  metrics: {json.dumps(metrics)}"
    else:
        text += "\n  note: no metrics recorded; compare cannot judge this version"
    _emit(args, entry, text)


def cmd_promote(args):
    registry = _load_registry(args.registry)
    entry = _find_entry(registry, args.name, args.version)
    if not entry:
        known = sorted(e["version"] for e in registry if e["name"] == args.name)
        _fail(f"'{args.name}' {args.version} not found" + (f"; registered versions: {', '.join(known)}" if known else f"; no model named '{args.name}'"))
    if args.stage not in VALID_STAGES:
        _fail(f"invalid stage '{args.stage}'; valid: {', '.join(sorted(VALID_STAGES))}")
    old = entry["stage"]
    archived = []
    if args.stage == "production":
        for e in registry:
            if e["name"] == args.name and e["stage"] == "production" and e["version"] != args.version:
                e["stage"] = "archived"
                e["updated_at"] = _now()
                archived.append(e["version"])
    entry["stage"] = args.stage
    entry["updated_at"] = _now()
    _save_registry(registry, args.registry)
    text = f"Promoted {args.name} {args.version}: {old} -> {args.stage}"
    if archived:
        text += f"\n  archived previous production: {', '.join(archived)}"
    _emit(args, {"entry": entry, "archived_versions": archived}, text)


def cmd_list(args):
    if args.stage and args.stage not in VALID_STAGES:
        _fail(f"invalid stage '{args.stage}'; valid: {', '.join(sorted(VALID_STAGES))}")
    registry = _load_registry(args.registry)
    rows = [e for e in registry if (not args.name or e["name"] == args.name) and (not args.stage or e["stage"] == args.stage)]
    rows.sort(key=lambda e: e["updated_at"], reverse=True)
    if args.fmt == "json":
        print(json.dumps(rows, indent=2))
        return
    print(f"Read {len(registry)} entries from {args.registry}; showing {len(rows)}")
    if not rows:
        print("  (no entries match the filter)")
        return
    print(f"{'Name':<22}{'Version':<10}{'Stage':<13}{'Updated':<20}Metrics")
    for e in rows:
        m = ", ".join(f"{k}={v}" for k, v in (e.get("metrics") or {}).items())
        print(f"{e['name']:<22}{e['version']:<10}{e['stage']:<13}{e['updated_at']:<20}{m}")


def _lower_better(metric, overrides):
    return metric in overrides or any(h in metric.lower() for h in LOWER_HINTS)


def cmd_compare(args):
    registry = _load_registry(args.registry)
    entries = [e for e in registry if e["name"] == args.name and e["version"] in args.versions]
    entries.sort(key=lambda e: args.versions.index(e["version"]))
    missing = [v for v in args.versions if v not in {e["version"] for e in entries}]
    if missing:
        _fail(f"'{args.name}' versions not found: {', '.join(missing)}")
    if len(entries) < 2:
        _fail("need at least two distinct versions to compare")
    metrics = sorted({k for e in entries for k in (e.get("metrics") or {})})
    newest, earlier = entries[-1], entries[:-1]
    regressions, table = [], []
    for m in metrics:
        low = _lower_better(m, set(args.lower_better or []))
        vals = [(e["version"], (e.get("metrics") or {}).get(m)) for e in entries]
        nums = [(v, x) for v, x in vals if isinstance(x, (int, float)) and not isinstance(x, bool)]
        best = (min if low else max)(nums, key=lambda t: t[1]) if nums else None
        table.append({"metric": m, "direction": "lower_is_better" if low else "higher_is_better",
                      "values": dict(vals), "best_version": best[0] if best else None})
        new_v = (newest.get("metrics") or {}).get(m)
        prior = [x for e in earlier for x in [(e.get("metrics") or {}).get(m)] if isinstance(x, (int, float)) and not isinstance(x, bool)]
        if isinstance(new_v, (int, float)) and prior:
            ref = (min if low else max)(prior)
            if (new_v > ref) if low else (new_v < ref):
                regressions.append({"metric": m, "newest_version": newest["version"], "newest": new_v, "best_earlier": ref,
                                    "finding": f"{m} is {new_v} in {newest['version']}, worse than the best earlier value {ref} "
                                               f"({'lower' if low else 'higher'} is better)",
                                    "fix": f"Do not promote {newest['version']} on {m}; retrain or tune it, or accept the trade-off explicitly. "
                                           f"If the metric direction is wrong, rerun with --lower-better {m}."})
    params = sorted({k for e in entries for k in (e.get("parameters") or {})})
    result = {"name": args.name, "versions": [e["version"] for e in entries], "metrics": table,
              "regressions": regressions, "verdict": "FIX" if regressions else "PASS"}
    if args.fmt == "json":
        print(json.dumps(result, indent=2))
    else:
        print(f"Compared {len(entries)} versions of {args.name}: {', '.join(result['versions'])}")
        print(f"{'':<16}" + "".join(f"{e['version']:<14}" for e in entries))
        print(f"{'stage':<16}" + "".join(f"{e['stage']:<14}" for e in entries))
        for row in table:
            cells = "".join(f"{str(row['values'].get(e['version'], '-')):<10}{'*' if row['best_version'] == e['version'] else ' ':<4}" for e in entries)
            print(f"{row['metric']:<16}{cells}({'lower' if row['direction'].startswith('lower') else 'higher'} is better)")
        for p in params:
            print(f"{'param ' + p[:9]:<16}" + "".join(f"{str((e.get('parameters') or {}).get(p, '-')):<14}" for e in entries))
        print("* = best value")
        if not metrics:
            print("note: none of these versions has metrics, nothing to judge")
        for r in regressions:
            print(f"  ! {r['finding']}\n    fix: {r['fix']}")
        print()
        print(f"FIX {len(regressions)} regression(s) in {newest['version']}" if regressions
              else f"PASS {newest['version']} is not worse than earlier versions on any shared metric")
    sys.exit(1 if regressions else 0)


def main():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--registry", default=argparse.SUPPRESS, help=f"registry file (default {DEFAULT_REGISTRY})")
    common.add_argument("--format", dest="fmt", choices=["text", "json"], default=argparse.SUPPRESS, help="output format (default text)")
    common.add_argument("--json", dest="fmt", action="store_const", const="json", default=argparse.SUPPRESS, help="alias for --format json")
    parser = argparse.ArgumentParser(description="Manage a local model version registry.", parents=[common])
    sub = parser.add_subparsers(dest="command")

    reg = sub.add_parser("register", help="register a new model version", parents=[common])
    reg.add_argument("--name", required=True)
    reg.add_argument("--version", required=True)
    reg.add_argument("--metrics", help='metrics as a JSON object of numbers, e.g. \'{"f1":0.91}\'')
    reg.add_argument("--params", help="parameters as a JSON object")
    reg.add_argument("--stage", default="development", help="initial stage (default development)")
    reg.add_argument("--tags", help="comma-separated tags")
    reg.add_argument("--description")
    reg.add_argument("--artifact", help="path or URI of the model artifact")

    pro = sub.add_parser("promote", help="change a version's stage", parents=[common])
    pro.add_argument("--name", required=True)
    pro.add_argument("--version", required=True)
    pro.add_argument("--stage", required=True, help=f"one of: {', '.join(sorted(VALID_STAGES))}")

    lst = sub.add_parser("list", help="list registered versions", parents=[common])
    lst.add_argument("--name")
    lst.add_argument("--stage")

    cmp_ = sub.add_parser("compare", help="compare versions; the last one listed is judged against the rest", parents=[common])
    cmp_.add_argument("--name", required=True)
    cmp_.add_argument("--versions", nargs="+", required=True, help="versions to compare, newest last")
    cmp_.add_argument("--lower-better", nargs="*", help="metrics where lower is better (adds to the name heuristic)")

    args = parser.parse_args()
    if not hasattr(args, "registry"):
        args.registry = DEFAULT_REGISTRY
    if not hasattr(args, "fmt"):
        args.fmt = "text"
    if not args.command:
        parser.print_help()
        sys.exit(2)
    {"register": cmd_register, "promote": cmd_promote, "list": cmd_list, "compare": cmd_compare}[args.command](args)


if __name__ == "__main__":
    main()
