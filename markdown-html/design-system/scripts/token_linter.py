#!/usr/bin/env python3
"""
Token Linter — structural audit of a design-token JSON file before it is
compiled into CSS. Catches the drift that makes a theme feel inconsistent:
off-scale spacing, non-monotonic color ramps, roles missing from one mode,
orphaned palette stops, and naming that will not survive a rename.

Usage:
    python3 token_linter.py assets/sample_tokens.json
    python3 token_linter.py --input tokens.json
    python3 token_linter.py --input tokens.json --format json
    python3 token_linter.py --input tokens.json --max-severity warning

Exit codes: 0 no findings at or above --max-severity, 1 blocking findings,
2 unusable input (missing/empty/not JSON/wrong shape).
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tokenlib import (TokenError, fail, hex_to_rgb, load_tokens,  # noqa: E402
                      number, relative_luminance)

SEVERITY_ORDER = {"info": 0, "warning": 1, "error": 2}
ROLE_NAME_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")


def finding(severity: str, code: str, message: str, fix: str) -> Dict[str, str]:
    """Build a single lint finding record."""
    return {"severity": severity, "code": code, "message": message, "fix": fix}


def check_typography(tokens: Dict[str, Any]) -> List[Dict[str, str]]:
    """Validate the modular type scale definition."""
    out: List[Dict[str, str]] = []
    typo = tokens.get("typography")
    if not isinstance(typo, dict):
        return [finding("error", "TYPO_MISSING", "no 'typography' block",
                        "add typography with base_px, ratio, and steps")]
    ratio = number(typo.get("ratio"), "typography.ratio")
    if not 1.05 <= ratio <= 1.7:
        out.append(finding("error", "TYPO_RATIO",
                           f"type ratio {ratio} is outside the usable 1.05-1.7 range",
                           "use 1.2 (minor third) for dense docs, 1.25 for reports, 1.333 for decks"))
    base = number(typo.get("base_px"), "typography.base_px")
    if base < 16:
        out.append(finding("warning", "TYPO_BASE",
                           f"base font size {base}px is below the 16px readable minimum",
                           "set typography.base_px to 16-18 for body copy"))
    steps = typo.get("steps", [])
    if not isinstance(steps, list):
        raise TokenError("typography.steps must be a list")
    if "base" not in steps:
        out.append(finding("error", "TYPO_ANCHOR", "type scale has no step named 'base'",
                           "add 'base' to typography.steps to anchor the scale"))
    measure = number(typo.get("measure_ch"), "typography.measure_ch")
    if measure and not 55 <= measure <= 85:
        out.append(finding("warning", "TYPO_MEASURE",
                           f"line measure {measure}ch is outside the 55-85ch comfort band",
                           "set typography.measure_ch to 66-75 for long-form documents"))
    return out


def check_spacing(tokens: Dict[str, Any]) -> List[Dict[str, str]]:
    """Validate that every spacing step is a clean multiple of the base unit."""
    out: List[Dict[str, str]] = []
    spacing = tokens.get("spacing", {})
    if not isinstance(spacing, dict):
        raise TokenError("spacing must be a JSON object")
    base = number(spacing.get("base_px"), "spacing.base_px")
    if base not in (4.0, 8.0):
        out.append(finding("warning", "SPACE_BASE",
                           f"spacing base is {base}px; 4px or 8px grids compose best",
                           "set spacing.base_px to 8 (or 4 for dense UI-like documents)"))
    steps = [number(s, "spacing.steps entry") for s in spacing.get("steps", [])]
    if steps != sorted(steps):
        out.append(finding("error", "SPACE_ORDER", "spacing steps are not in ascending order",
                           "sort spacing.steps ascending so the scale reads predictably"))
    for step in steps:
        if step and (step * 2) % 1 != 0:
            out.append(finding("warning", "SPACE_FRACTION",
                               f"spacing step {step} is not a half-unit multiple",
                               "keep steps at whole or half multiples of the base unit"))
    return out


def check_ramps(tokens: Dict[str, Any]) -> List[Dict[str, str]]:
    """Validate that each color ramp darkens monotonically as its step rises."""
    out: List[Dict[str, str]] = []
    palette = tokens.get("palette", {})
    if not palette:
        return [finding("error", "PALETTE_MISSING", "no 'palette' block",
                        "add palette ramps, e.g. \"neutral\": {\"0\": \"#ffffff\", \"900\": \"#0f172a\"}")]
    for ramp, stops in palette.items():
        if len(stops) < 2:
            out.append(finding("warning", "RAMP_THIN", f"ramp '{ramp}' has {len(stops)} stop(s)",
                               "a ramp needs at least a light and a dark stop to theme both modes"))
            continue
        try:
            ordered = sorted(stops.items(), key=lambda kv: float(kv[0]))
        except ValueError:
            out.append(finding("error", "RAMP_KEYS", f"ramp '{ramp}' has non-numeric step keys",
                               "name ramp stops numerically (50, 100, ... 900)"))
            continue
        lums: List[float] = []
        for name, value in ordered:
            try:
                lums.append(relative_luminance(hex_to_rgb(value)))
            except ValueError as exc:
                out.append(finding("error", "RAMP_HEX", f"ramp '{ramp}.{name}': {exc}",
                                   "use #rgb or #rrggbb hex values"))
                lums.append(lums[-1] if lums else 1.0)
        for i in range(1, len(lums)):
            if lums[i] > lums[i - 1]:
                out.append(finding("error", "RAMP_ORDER",
                                   f"ramp '{ramp}' brightens from {ordered[i-1][0]} to {ordered[i][0]}",
                                   "higher step numbers must be darker; swap the two hex values"))
                break
    return out


def check_roles(tokens: Dict[str, Any]) -> List[Dict[str, str]]:
    """Validate role naming, mode parity, and palette references."""
    out: List[Dict[str, str]] = []
    roles = tokens.get("roles", {})
    palette = tokens.get("palette", {})
    if not roles:
        return [finding("error", "ROLES_MISSING", "no 'roles' block",
                        "add roles.light and roles.dark mapping role names to 'ramp.step' values")]
    modes = list(roles)
    if "light" not in modes or "dark" not in modes:
        out.append(finding("error", "ROLE_MODES", f"roles define modes {modes}",
                           "define both a 'light' and a 'dark' role map"))
    for required in ("surface", "text", "border", "link"):
        for mode in modes:
            if required not in roles[mode]:
                out.append(finding("error", "ROLE_REQUIRED",
                                   f"'{mode}' mode is missing the '{required}' role",
                                   f"add a '{required}' entry to roles.{mode}"))
    if len(modes) == 2:
        a, b = modes
        for missing in set(roles[a]) ^ set(roles[b]):
            out.append(finding("error", "ROLE_PARITY",
                               f"role '{missing}' exists in only one mode",
                               "every role must be defined in both modes or theming will fall back"))
    used: set = set()
    for mode, role_map in roles.items():
        for name, value in role_map.items():
            if not ROLE_NAME_RE.match(name):
                out.append(finding("warning", "ROLE_NAME",
                                   f"role '{name}' is not lowercase-kebab-case",
                                   "rename to kebab-case so it maps cleanly to --color-<name>"))
            if isinstance(value, str) and "." in value and not value.startswith("#"):
                used.add(value)
                ramp, step = value.split(".", 1)
                if ramp not in palette or step not in palette.get(ramp, {}):
                    out.append(finding("error", "ROLE_REF",
                                       f"roles.{mode}.{name} points at missing '{value}'",
                                       "add the stop to the palette or repoint the role"))
            elif isinstance(value, str) and value.startswith("#"):
                out.append(finding("warning", "ROLE_LITERAL",
                                   f"roles.{mode}.{name} uses a literal hex",
                                   "point roles at palette stops so a ramp edit propagates"))
    for ramp, stops in palette.items():
        for step in stops:
            if f"{ramp}.{step}" not in used:
                out.append(finding("info", "PALETTE_ORPHAN",
                                   f"palette stop '{ramp}.{step}' is not used by any role",
                                   "delete it or bind it to a role; unused stops invite ad-hoc use"))
    return out


def lint(tokens: Dict[str, Any]) -> List[Dict[str, str]]:
    """Run every check and return the combined findings."""
    return (check_typography(tokens) + check_spacing(tokens)
            + check_ramps(tokens) + check_roles(tokens))


def output(findings: List[Dict[str, str]], threshold: str, fmt: str, source: str) -> int:
    """Print findings and return the count at or above the gate threshold."""
    limit = SEVERITY_ORDER[threshold]
    blocking = [f for f in findings if SEVERITY_ORDER[f["severity"]] >= limit]
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITY_ORDER}
    if fmt == "json":
        print(json.dumps({
            "source": source,
            "gate": "fail" if blocking else "pass",
            "threshold": threshold,
            "counts": counts,
            "findings": findings,
        }, indent=2))
        return len(blocking)
    print(f"Read {source}: Token lint - {counts['error']} error, {counts['warning']} warning, "
          f"{counts['info']} info\n")
    for sev in ("error", "warning", "info"):
        for f in [x for x in findings if x["severity"] == sev]:
            print(f"  [{sev.upper():<7}] {f['code']}: {f['message']}")
            print(f"            fix: {f['fix']}")
    if not findings:
        print("  no findings - token file is clean")
    print(f"\n{'FIX ' + str(len(blocking)) + ' blocking finding(s)' if blocking else 'PASS'} "
          f"(threshold: {threshold}+)")
    return len(blocking)


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Lint a design-token JSON file for scale, ramp, and role consistency.")
    parser.add_argument("source", nargs="?", help="path to the design-token JSON file")
    parser.add_argument("--input", help="same as the positional path")
    parser.add_argument("--max-severity", choices=["info", "warning", "error"],
                        default="error", dest="threshold",
                        help="lowest severity that fails the gate (default: error)")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--no-gate", action="store_true",
                        help="always exit 0, even when findings block (report-only mode)")
    args = parser.parse_args(argv)
    path = args.input or args.source
    if not path:
        fail("give a token file: token_linter.py tokens.json")
    try:
        tokens = load_tokens(Path(path))
        known = ("typography", "spacing", "palette", "roles")
        if not any(k in tokens for k in known):
            raise TokenError(f"{path} has none of the token blocks {', '.join(known)}")
        for k in known:
            if k in tokens and not isinstance(tokens[k], dict):
                raise TokenError(f"'{k}' must be a JSON object")
        for ramp, stops in (tokens.get("palette") or {}).items():
            if not isinstance(stops, dict):
                raise TokenError(f"palette.{ramp} must be an object of step -> hex")
        for mode, rm in (tokens.get("roles") or {}).items():
            if not isinstance(rm, dict):
                raise TokenError(f"roles.{mode} must be an object of role -> value")
        findings = lint(tokens)
    except TokenError as exc:
        fail(str(exc))
    fmt = "json" if args.json else args.format
    blocking = output(findings, args.threshold, fmt, path)
    if blocking and not args.no_gate:
        sys.exit(1)


if __name__ == "__main__":
    main()
