#!/usr/bin/env python3
"""Shared helpers for the design-system tools: token loading, shape checks and WCAG math.

Library module, not a command. Every unusable-input problem raises TokenError; the
tools turn it into a one-line message and exit code 2.
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple


class TokenError(Exception):
    """The token file is missing, unreadable or the wrong shape."""


def fail(message: str) -> "None":
    """Print a one-line error and exit 2 (unusable input)."""
    print(f"error: {message}", file=sys.stderr)
    sys.exit(2)


def load_tokens(path: Path) -> Dict[str, Any]:
    """Load a token file and require a non-empty JSON object."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise TokenError(f"token file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise TokenError(f"cannot read {path} ({exc.__class__.__name__})")
    if not text.strip():
        raise TokenError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TokenError(f"{path} is not valid JSON ({exc.msg}, line {exc.lineno})")
    if not isinstance(data, dict):
        raise TokenError("token file must contain a JSON object at the top level")
    if not data:
        raise TokenError(f"{path} is an empty object; see assets/sample_tokens.json for the shape")
    return data


def require_blocks(tokens: Dict[str, Any], keys: List[str]) -> None:
    """Require each key to be present as a JSON object."""
    for key in keys:
        if key not in tokens:
            raise TokenError(f"token file is missing required block '{key}'")
        if not isinstance(tokens[key], dict):
            raise TokenError(f"'{key}' must be a JSON object")


def require_palette_roles(tokens: Dict[str, Any]) -> None:
    """Check palette is {ramp: {step: hex}} and roles is {mode: {role: value}}."""
    require_blocks(tokens, ["palette", "roles"])
    for ramp, stops in tokens["palette"].items():
        if not isinstance(stops, dict):
            raise TokenError(f"palette.{ramp} must be an object of step -> hex")
    for mode, role_map in tokens["roles"].items():
        if not isinstance(role_map, dict):
            raise TokenError(f"roles.{mode} must be an object of role -> value")


def number(value: Any, label: str, default: float = 0.0) -> float:
    """Convert a token value to float or raise TokenError naming the field."""
    if value is None:
        return default
    if isinstance(value, bool):
        raise TokenError(f"{label} must be a number, got {value!r}")
    try:
        return float(value)
    except (TypeError, ValueError):
        raise TokenError(f"{label} must be a number, got {value!r}")


def hex_to_rgb(value: str) -> Tuple[int, int, int]:
    """Convert #rgb or #rrggbb to (r, g, b); ValueError when malformed."""
    text = str(value).strip()
    if not text.startswith("#"):
        raise ValueError(f"'{value}' is not a hex color")
    body = text[1:]
    if len(body) == 3:
        body = "".join(c * 2 for c in body)
    if len(body) != 6:
        raise ValueError(f"'{value}' is not a 3- or 6-digit hex color")
    try:
        return int(body[0:2], 16), int(body[2:4], 16), int(body[4:6], 16)
    except ValueError:
        raise ValueError(f"'{value}' contains non-hex characters")


def relative_luminance(rgb: Tuple[int, int, int]) -> float:
    """WCAG 2.1 relative luminance of an sRGB triple."""
    channels = []
    for raw in rgb:
        c = raw / 255.0
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """WCAG contrast ratio (1.0 - 21.0), rounded to 2 places."""
    a = relative_luminance(hex_to_rgb(fg_hex))
    b = relative_luminance(hex_to_rgb(bg_hex))
    return round((max(a, b) + 0.05) / (min(a, b) + 0.05), 2)


def resolve_color(value: Any, palette: Dict[str, Dict[str, str]]) -> str:
    """Resolve 'ramp.step' or a literal hex to a lowercase #hex; ValueError if not."""
    text = str(value).strip()
    if text.startswith("#"):
        hex_to_rgb(text)
        return text.lower()
    if "." not in text:
        raise ValueError(f"role value '{text}' must be 'ramp.step' or a hex color")
    ramp, step = text.split(".", 1)
    if ramp not in palette:
        raise ValueError(f"role value '{text}' references unknown palette ramp '{ramp}'")
    if step not in palette[ramp]:
        raise ValueError(f"role value '{text}': ramp '{ramp}' has no step '{step}'")
    color = str(palette[ramp][step]).strip()
    hex_to_rgb(color)
    return color.lower()
