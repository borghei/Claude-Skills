#!/usr/bin/env python3
"""
Color Parse — parse CSS colours and compute WCAG 2.x relative luminance and contrast.

Shared layer of color_contrast_checker.py. Run alone to see how a colour string is read
(hex #RGB/#RRGGBB, rgb()/rgba(), hsl()/hsla(), a few named colours) and, with --against,
the contrast ratio between two colours. Translucent colours are composited (a foreground over
the --against colour, anything else over white), so the ratio is the one a reader sees.

Usage:
    python color_parse.py --color "#777"
    python color_parse.py --color "hsl(200, 50%, 40%)" --against "#fff" --format json

Exit codes: 0 parsed, 2 a colour could not be parsed.
"""

import argparse
import json
import math
import os
import re
import sys

_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", "wcag-contrast.json")
with open(_DATA, "r", encoding="utf-8") as _f:
    _MODEL = json.load(_f)

NAMED_COLORS = {k: tuple(v) for k, v in _MODEL["named_colors"].items()}


_ANGLE = {"deg": 1.0, "turn": 360.0, "grad": 0.9, "rad": 57.29577951308232}  # grad before rad: "200grad" ends in "rad"
_FUNC_RE = re.compile(r"(rgba?|hsla?|oklch|oklab)\s*\((.*)\)", re.IGNORECASE | re.DOTALL)


def _channel(tok: str, scale: float) -> float:
    """A colour channel: '50%' is half of scale, a bare number is taken as is."""
    tok = tok.strip()
    if tok.lower() == "none":
        return 0.0
    if tok.endswith("%"):
        return float(tok[:-1]) / 100 * scale
    return float(tok)


def _alpha(tok: str) -> float:
    return max(0.0, min(1.0, _channel(tok, 1.0))) if tok.strip() else 1.0


def _hue(tok: str) -> float:
    tok = tok.strip().lower()
    if tok == "none":
        return 0.0
    for unit, factor in _ANGLE.items():
        if tok.endswith(unit):
            return float(tok[: -len(unit)]) * factor
    return float(tok)


def parse_hex(color: str) -> tuple[int, int, int]:
    """Parse hex color (#RGB, #RGBA, #RRGGBB, #RRGGBBAA) to opaque (R, G, B)."""
    return _composite(_parse_hex_rgba(color), WHITE)


def _parse_hex_rgba(color: str) -> tuple[float, float, float, float]:
    h = color.strip().lstrip("#")
    if len(h) in (3, 4):
        h = "".join(c * 2 for c in h)
    if len(h) not in (6, 8) or not re.fullmatch(r"[0-9a-fA-F]+", h):
        raise ValueError(f"Invalid hex color: #{h}")
    a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def hsl_to_rgb(h: float, s: float, l: float) -> tuple[int, int, int]:
    """Convert HSL values to RGB. h in degrees (any sign), s and l in [0,1]."""
    h = h % 360
    c = (1 - abs(2 * l - 1)) * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = l - c / 2

    if h < 60:
        r1, g1, b1 = c, x, 0
    elif h < 120:
        r1, g1, b1 = x, c, 0
    elif h < 180:
        r1, g1, b1 = 0, c, x
    elif h < 240:
        r1, g1, b1 = 0, x, c
    elif h < 300:
        r1, g1, b1 = x, 0, c
    else:
        r1, g1, b1 = c, 0, x

    r = round((r1 + m) * 255)
    g = round((g1 + m) * 255)
    b = round((b1 + m) * 255)
    return (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)))


def _oklab_to_rgb(L: float, a: float, b: float) -> tuple[int, int, int]:
    """OKLab (L 0-1) to gamut-clipped sRGB 0-255."""
    l_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    lin = (4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
           -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
           -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_)

    def encode(v: float) -> int:
        v = max(0.0, min(1.0, v))
        v = 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
        return round(v * 255)
    return tuple(encode(v) for v in lin)  # type: ignore[return-value]


def _parse_func_rgba(color: str) -> tuple[float, float, float, float]:
    m = _FUNC_RE.fullmatch(color.strip())
    if not m:
        raise ValueError(f"Invalid color function: {color}")
    fn = m.group(1).lower()
    main, _, alpha = m.group(2).replace(",", " ").partition("/")
    t = main.split()
    if len(t) == 4 and not alpha:
        t, alpha = t[:3], t[3]
    if len(t) != 3:
        raise ValueError(f"Expected three channels in {color}")
    try:
        a = _alpha(alpha)
        if fn.startswith("rgb"):
            rgb = [_channel(x, 255) for x in t]
            if not all(0 <= v <= 255 for v in rgb):
                raise ValueError(f"rgb channel out of range (0-255) in {color}")
            return (round(rgb[0]), round(rgb[1]), round(rgb[2]), a)
        if fn.startswith("hsl"):
            s_, l_ = (_channel(x, 1.0) if x.endswith("%") else float(x) / 100 for x in t[1:])
            return hsl_to_rgb(_hue(t[0]), max(0.0, min(1.0, s_)), max(0.0, min(1.0, l_))) + (a,)
        lightness = _channel(t[0], 1.0)
        if fn == "oklch":
            chroma, hue = _channel(t[1], 0.4), math.radians(_hue(t[2]))
            return _oklab_to_rgb(lightness, chroma * math.cos(hue), chroma * math.sin(hue)) + (a,)
        return _oklab_to_rgb(lightness, _channel(t[1], 0.4), _channel(t[2], 0.4)) + (a,)
    except (ValueError, ZeroDivisionError) as e:
        raise ValueError(f"Invalid {fn}() color: {color} ({e})") from None


def parse_rgb(color: str) -> tuple[int, int, int]:
    """Parse rgb()/rgba() in comma, space or slash syntax to opaque (R, G, B)."""
    return _composite(_parse_func_rgba(color), WHITE)


def parse_hsl(color: str) -> tuple[int, int, int]:
    """Parse hsl()/hsla() (deg, turn, rad, grad hues) to opaque (R, G, B)."""
    return _composite(_parse_func_rgba(color), WHITE)


WHITE = (255, 255, 255)


def _composite(rgba: tuple, under: tuple[int, int, int]) -> tuple[int, int, int]:
    """Source-over: a translucent colour as it is actually seen on `under`."""
    a = rgba[3]
    return tuple(max(0, min(255, round(c * a + u * (1 - a)))) for c, u in zip(rgba[:3], under))  # type: ignore[return-value]


def parse_color_rgba(color: str) -> tuple[float, float, float, float]:
    """Parse any supported colour to (R, G, B, alpha) without compositing."""
    # Accept a value pasted straight from a stylesheet: "rgb(0 0 0) !important;"
    color = re.sub(r"\s*(?:!important)?\s*;?\s*$", "", color.strip(), flags=re.IGNORECASE)
    lower = color.lower()
    if lower == "transparent":
        return (0, 0, 0, 0.0)
    if lower in NAMED_COLORS:
        return tuple(NAMED_COLORS[lower]) + (1.0,)
    if color.startswith("#") or re.fullmatch(r"[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8}", color):
        return _parse_hex_rgba(color)
    if _FUNC_RE.fullmatch(color):
        return _parse_func_rgba(color)
    raise ValueError(
        f"Unsupported color format: '{color}'. "
        "Use hex (#RGB/#RGBA/#RRGGBB/#RRGGBBAA), rgb(), hsl(), oklch(), oklab() or a named colour"
    )


def parse_color(color: str, background: tuple[int, int, int] = WHITE) -> tuple[int, int, int]:
    """Parse any supported colour to the opaque (R, G, B) it shows over `background`.

    Alpha is composited, not dropped: rgba(0,0,0,.1) on white is a light grey, not black.
    """
    return _composite(parse_color_rgba(color), background)


def rgb_to_hex(r: int, g: int, b: int) -> str:
    """Convert RGB to hex string."""
    return f"#{r:02x}{g:02x}{b:02x}"


def relative_luminance(r: int, g: int, b: int) -> float:
    """Relative luminance per WCAG 2.x (sRGB linearisation, BT.709 coefficients)."""
    def linearize(channel: int) -> float:
        srgb = channel / 255
        if srgb <= 0.04045:
            return srgb / 12.92
        else:
            return ((srgb + 0.055) / 1.055) ** 2.4

    return 0.2126 * linearize(r) + 0.7152 * linearize(g) + 0.0722 * linearize(b)


def contrast_ratio(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    """Calculate contrast ratio between two colors."""
    l1 = relative_luminance(*fg)
    l2 = relative_luminance(*bg)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def describe(color: str, background: tuple[int, int, int] = WHITE) -> dict:
    """Parsed view of one colour string (translucent colours composited over background)."""
    alpha = parse_color_rgba(color)[3]
    rgb = parse_color(color, background)
    out = {"input": color, "rgb": list(rgb), "hex": rgb_to_hex(*rgb),
           "relative_luminance": round(relative_luminance(*rgb), 4)}
    if alpha < 1:
        out["alpha"] = round(alpha, 3)
    return out


def main():
    parser = argparse.ArgumentParser(
        description="Color Parse — read a CSS colour and its WCAG luminance; optional contrast ratio",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --color "#777"
  %(prog)s --color "rgb(51,51,51)" --against "hsl(0,0%%,100%%)" --format json
        """,
    )
    parser.add_argument("--color", "-c", required=True, help="Colour to parse (hex, rgb, hsl, named)")
    parser.add_argument("--against", "-a", help="Second colour; adds the contrast ratio between the two")
    parser.add_argument("--format", "-f", choices=["json", "text"], default="text",
                        help="Output format (default: text)")
    args = parser.parse_args()

    try:
        result = {"color": describe(args.color)}
        if args.against:
            result["against"] = describe(args.against)
            under = tuple(result["against"]["rgb"])
            result["color"] = describe(args.color, under)
            ratio = contrast_ratio(tuple(result["color"]["rgb"]), under)
            result["contrast_ratio"] = round(ratio, 2)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)

    if args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        for key in ("color", "against"):
            if key in result:
                c = result[key]
                print(f"{c['input']}: {c['hex']} rgb{tuple(c['rgb'])} luminance {c['relative_luminance']}")
        if "contrast_ratio" in result:
            print(f"Contrast ratio: {result['contrast_ratio']}:1")


if __name__ == "__main__":
    main()
