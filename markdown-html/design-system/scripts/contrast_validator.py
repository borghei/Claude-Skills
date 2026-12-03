#!/usr/bin/env python3
"""
Contrast Validator - check every declared foreground/background token pairing
against WCAG 2.1 contrast minimums, in every theme mode (light and dark).

Exit codes: 0 every pairing passes (or --no-gate), 1 at least one pairing fails,
2 unusable input (missing file, bad JSON, no pairings declared, unresolvable colors).

Usage:
    python3 contrast_validator.py assets/sample_tokens.json
    python3 contrast_validator.py --input tokens.json --level AAA --format json
    python3 contrast_validator.py tokens.json --all-pairs
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tokenlib import (TokenError, contrast_ratio, fail, load_tokens,  # noqa: E402
                      relative_luminance, hex_to_rgb, require_palette_roles, resolve_color)

# WCAG 2.1 SC 1.4.3 (text) and 1.4.11 (non-text); "decor" is a house floor, not WCAG.
THRESHOLDS: Dict[str, Dict[str, float]] = {
    "AA": {"body": 4.5, "large": 3.0, "ui": 3.0, "decor": 1.5},
    "AAA": {"body": 7.0, "large": 4.5, "ui": 3.0, "decor": 1.5},
}
USAGE_LABEL = {
    "body": "body text (<18.66px regular)",
    "large": "large text (>=18.66px bold / >=24px regular)",
    "ui": "UI boundary, icon, or graphical object",
    "decor": "decorative rule (house floor 1.5:1, not a WCAG minimum)",
}


def declared_pairings(tokens: Dict[str, Any]) -> List[Dict[str, str]]:
    """Return the explicit pairings block; raise when there is none."""
    pairings = tokens.get("pairings")
    if not isinstance(pairings, list) or not pairings:
        raise TokenError("no 'pairings' block in the token file; declare fg/bg/usage pairs "
                         "or run with --all-pairs")
    out = []
    for i, p in enumerate(pairings):
        if not isinstance(p, dict) or "fg" not in p or "bg" not in p:
            raise TokenError(f"pairings[{i}] must be an object with 'fg' and 'bg'")
        out.append(dict(p))
    return out


def all_pairings(tokens: Dict[str, Any]) -> List[Dict[str, str]]:
    """Cross every non-surface role against every surface-like role (heuristic)."""
    roles = list(tokens["roles"].get("light", {}))
    backgrounds = [r for r in roles if "surface" in r]
    foregrounds = [r for r in roles if r not in backgrounds]
    if not backgrounds or not foregrounds:
        raise TokenError("--all-pairs needs roles.light with at least one '*surface*' role "
                         "and one other role")
    usage = {"border": "decor", "accent": "large"}
    return [{"fg": fg, "bg": bg, "usage": usage.get(fg, "body")}
            for bg in backgrounds for fg in foregrounds]


def suggest_fix(tokens: Dict[str, Any], mode: str, fg_role: str, fg_value: str,
                bg_hex: str, required: float) -> str:
    """Name the palette stop (same ramp as the role's value) that passes, else say none does."""
    palette = tokens["palette"]
    ramp = str(fg_value).split(".", 1)[0] if "." in str(fg_value) and not str(fg_value).startswith("#") else None
    pool = []
    for name, stops in palette.items():
        if ramp and name != ramp:
            continue
        for step, hx in stops.items():
            try:
                h = resolve_color(hx, palette)
                r = contrast_ratio(h, bg_hex)
            except ValueError:
                continue
            if r >= required:
                pool.append((abs(relative_luminance(hex_to_rgb(h))
                                - relative_luminance(hex_to_rgb(resolve_color(fg_value, palette)))),
                             f"{name}.{step}", r))
    if pool:
        _, ref, r = min(pool)
        return f"set roles.{mode}.{fg_role} to '{ref}' ({r}:1 on {bg_hex})"
    where = f"ramp '{ramp}'" if ramp else "the palette"
    return (f"no stop in {where} reaches {required}:1 on {bg_hex}; add a darker/lighter stop "
            f"or change the {mode} surface")


def evaluate(tokens: Dict[str, Any], pairings: List[Dict[str, str]],
             level: str) -> List[Dict[str, Any]]:
    """Score every pairing in every theme mode against the target level."""
    palette = tokens["palette"]
    results: List[Dict[str, Any]] = []
    for mode, role_map in tokens["roles"].items():
        for pair in pairings:
            fg_role, bg_role = str(pair["fg"]), str(pair["bg"])
            usage = pair.get("usage", "body")
            if usage not in THRESHOLDS[level]:
                raise TokenError(f"pairing {fg_role}/{bg_role}: unknown usage '{usage}' "
                                 f"(use body, large, ui or decor)")
            if fg_role not in role_map or bg_role not in role_map:
                absent = fg_role if fg_role not in role_map else bg_role
                results.append({"mode": mode, "fg": fg_role, "bg": bg_role, "usage": usage,
                                "ratio": None, "required": None, "status": "missing",
                                "detail": f"role '{absent}' is not defined in '{mode}' mode",
                                "fix": f"add '{absent}' to roles.{mode}"})
                continue
            try:
                fg_hex = resolve_color(role_map[fg_role], palette)
                bg_hex = resolve_color(role_map[bg_role], palette)
            except ValueError as exc:
                raise TokenError(f"roles.{mode}: {exc}")
            ratio = contrast_ratio(fg_hex, bg_hex)
            required = THRESHOLDS[level][usage]
            ok = ratio >= required
            results.append({
                "mode": mode, "fg": fg_role, "bg": bg_role, "usage": usage,
                "fg_value": str(role_map[fg_role]), "bg_value": str(role_map[bg_role]),
                "fg_hex": fg_hex, "bg_hex": bg_hex, "ratio": ratio, "required": required,
                "status": "pass" if ok else "fail", "detail": USAGE_LABEL[usage],
                "fix": None if ok else suggest_fix(tokens, mode, fg_role, role_map[fg_role],
                                                   bg_hex, required),
            })
    return results


def output(results: List[Dict[str, Any]], level: str, fmt: str, source: str) -> int:
    """Print results and return the number of failures."""
    failures = [r for r in results if r["status"] != "pass"]
    if fmt == "json":
        print(json.dumps({
            "source": source, "level": level, "checked": len(results),
            "failed": len(failures), "gate": "fail" if failures else "pass",
            "results": results,
        }, indent=2))
        return len(failures)
    print(f"Read {source}: {len(results)} pairing checks across "
          f"{len({r['mode'] for r in results})} mode(s), WCAG {level}\n")
    for mode in sorted({r["mode"] for r in results}):
        print(f"[{mode} mode]")
        for r in [x for x in results if x["mode"] == mode]:
            pair = f"{r['fg']} on {r['bg']}"
            if r["status"] == "missing":
                print(f"  MISS  {pair:<34} {r['detail']}")
                continue
            mark = "PASS" if r["status"] == "pass" else "FAIL"
            print(f"  {mark}  {pair:<34} {r['ratio']:>5}:1  "
                  f"(needs {r['required']}:1, {r['usage']}; {r['fg_value']} {r['fg_hex']} "
                  f"on {r['bg_value']} {r['bg_hex']})")
        print()
    if failures:
        print("Fixes:")
        for r in failures[:10]:
            print(f"  - {r['mode']}/{r['fg']} on {r['bg']}: {r['fix']}")
        if len(failures) > 10:
            print(f"  ... and {len(failures) - 10} more (see --format json)")
        print(f"\nFIX {len(failures)} pairing(s) below WCAG {level}")
    else:
        print(f"PASS: all {len(results)} pairing checks meet WCAG {level}")
    return len(failures)


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Validate design-token color pairings against WCAG contrast minimums.")
    parser.add_argument("source", nargs="?", help="path to the design-token JSON file")
    parser.add_argument("--input", help="same as the positional path")
    parser.add_argument("--level", choices=["AA", "AAA"], default="AA",
                        help="WCAG conformance level to enforce (default: AA)")
    parser.add_argument("--all-pairs", action="store_true",
                        help="ignore the 'pairings' block and cross-check every role")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--no-gate", action="store_true",
                        help="always exit 0 even when pairings fail (report-only)")
    args = parser.parse_args(argv)
    path = args.input or args.source
    if not path:
        fail("give a token file: contrast_validator.py tokens.json")
    fmt = "json" if args.json else args.format
    try:
        tokens = load_tokens(Path(path))
        require_palette_roles(tokens)
        pairings = all_pairings(tokens) if args.all_pairs else declared_pairings(tokens)
        results = evaluate(tokens, pairings, args.level)
    except TokenError as exc:
        fail(str(exc))
    failures = output(results, args.level, fmt, path)
    if failures and not args.no_gate:
        sys.exit(1)


if __name__ == "__main__":
    main()
