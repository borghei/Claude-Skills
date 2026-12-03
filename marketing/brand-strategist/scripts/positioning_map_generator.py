#!/usr/bin/env python3
"""Positioning Map Generator - place your brand among competitors on two axes.

Input is a JSON file: two labelled axes (0-100 scale, low/high end names), the
name of your brand, and each brand's x/y score. The tool draws a text map and
checks the "only-we" test spatially: is anyone positioned on top of you, and
where is the empty space.

Input shape:
    {"our_brand": "Us",
     "x_axis": {"label": "Innovation", "low": "Traditional", "high": "Innovative"},
     "y_axis": {"label": "Price", "low": "Affordable", "high": "Premium"},
     "brands": [{"name": "Us", "x": 75, "y": 60}, {"name": "CompA", "x": 30, "y": 80}]}

Usage:
    python positioning_map_generator.py map.json [--format text|json]
    python positioning_map_generator.py --demo

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import math
import sys

# Heuristics on a 0-100 scale, not external benchmarks.
CROWDED_DISTANCE = 15   # a rival closer than this does not hold a distinct position
MIN_WHITE_SPACE = 20    # an empty point must be at least this far from every brand


class InputError(Exception):
    pass


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise InputError(f"invalid JSON in {path}: {e}")
    except OSError as e:
        raise InputError(f"cannot read {path}: {e}")


def dist(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def read_axis(data, key):
    ax = data.get(key)
    if not isinstance(ax, dict) or not all(isinstance(ax.get(k), str) and ax.get(k).strip() for k in ("label", "low", "high")):
        raise InputError(f'"{key}" needs non-empty label, low and high strings')
    return ax


def validate(data):
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object")
    xa, ya = read_axis(data, "x_axis"), read_axis(data, "y_axis")
    raw = data.get("brands")
    if not isinstance(raw, list) or len(raw) < 2:
        raise InputError('"brands" must be a list of at least 2 brands (yours plus one rival)')
    brands, names = [], set()
    for i, b in enumerate(raw):
        if not isinstance(b, dict) or not isinstance(b.get("name"), str) or not b["name"].strip():
            raise InputError(f"brands[{i}] needs a name")
        for k in ("x", "y"):
            v = b.get(k)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100:
                raise InputError(f"brands[{i}] ({b['name']}).{k} = {v!r} must be a number from 0 to 100")
        if b["name"] in names:
            raise InputError(f"duplicate brand name: {b['name']}")
        names.add(b["name"])
        brands.append({"name": b["name"], "x": b["x"], "y": b["y"]})
    us = data.get("our_brand")
    if us not in names:
        raise InputError(f'"our_brand" must name one of the brands (got {us!r})')
    return us, xa, ya, brands


def white_space(brands):
    pts = []
    for x in range(10, 91, 10):
        for y in range(10, 91, 10):
            d = min(math.hypot(x - b["x"], y - b["y"]) for b in brands)
            if d >= MIN_WHITE_SPACE:
                pts.append({"x": x, "y": y, "distance_to_nearest": round(d, 1)})
    pts.sort(key=lambda p: -p["distance_to_nearest"])
    return pts[:3]


def text_map(brands, us, xa, ya, width=60, height=21):
    grid = [[" "] * width for _ in range(height)]
    for b in brands:
        gx = min(width - 1, int(b["x"] / 100 * (width - 1)))
        gy = min(height - 1, int((100 - b["y"]) / 100 * (height - 1)))
        label = ("*" if b["name"] == us else "") + b["name"][:7]
        for i, ch in enumerate(label):
            if gx + i < width:
                grid[gy][gx + i] = ch
    out = [f"  {ya['label']}: {ya['high']} (top)", "  +" + "-" * width + "+"]
    out += ["  |" + "".join(r) + "|" for r in grid]
    out.append("  +" + "-" * width + "+")
    pad = max(1, width - len(xa["low"]) - len(xa["high"]))
    out.append(f"   {xa['low']}{' ' * pad}{xa['high']}   ({xa['label']}; {ya['low']} at bottom; * = you)")
    return "\n".join(out)


def analyze(data):
    us_name, xa, ya, brands = validate(data)
    us = next(b for b in brands if b["name"] == us_name)
    rivals = [b for b in brands if b["name"] != us_name]
    near = sorted(((round(dist(us, r), 1), r) for r in rivals), key=lambda t: t[0])
    ws = white_space(brands)
    findings = []
    for d, r in near:
        if d < CROWDED_DISTANCE:
            tgt = ws[0] if ws else None
            fix = (f"Your claim is not 'only-we' against {r['name']}. Pick the axis where you can prove a "
                   f"difference and move there: nearest open point is ({tgt['x']}, {tgt['y']}), "
                   f"{tgt['distance_to_nearest']} units from any brand. "
                   f"Rewrite the positioning statement's 'Unlike {r['name']}, we ...' line around that move."
                   if tgt else "Choose a different axis pair where you and this rival differ.")
            findings.append({
                "rule": "crowded_position",
                "quote": f"{us_name} ({us['x']:g}, {us['y']:g}) vs {r['name']} ({r['x']:g}, {r['y']:g}): distance {d}",
                "threshold": f"rival closer than {CROWDED_DISTANCE} units on the 0-100 map (internal heuristic)",
                "fix": fix})
    if not ws:
        findings.append({
            "rule": "no_white_space", "quote": f"{len(brands)} brands leave no point 20+ units from all of them",
            "threshold": f"open point at least {MIN_WHITE_SPACE} units from every brand (internal heuristic)",
            "fix": "Replace one axis with a dimension competitors do not already differ on, then re-score every brand."})
    if len({(b["x"], b["y"]) for b in brands}) == 1:
        findings.append({"rule": "no_spread", "quote": "all brands share one coordinate", "threshold": "brands must differ on the axes",
                         "fix": "Re-score each brand from evidence (reviews, price pages); identical scores mean the axes do not discriminate."})
    clusters = []
    seen = set()
    for i, a in enumerate(brands):
        if i in seen:
            continue
        grp = [a["name"]]
        for j, b in enumerate(brands):
            if j != i and j not in seen and dist(a, b) < CROWDED_DISTANCE:
                grp.append(b["name"])
                seen.add(j)
        if len(grp) > 1:
            seen.add(i)
            clusters.append(grp)
    return {
        "read": {"brands": len(brands), "rivals": len(rivals), "our_brand": us_name},
        "map": text_map(brands, us_name, xa, ya),
        "nearest_rivals": [{"name": r["name"], "distance": d} for d, r in near[:3]],
        "clusters": clusters, "white_space": ws, "findings": findings,
        "axes": {"x": xa, "y": ya},
    }


def next_actions(res):
    acts = []
    for f in res["findings"]:
        if f["fix"] not in acts:
            acts.append(f["fix"])
    if not res["findings"] and res["white_space"]:
        w = res["white_space"][0]
        acts.append(f"Validate the open area near ({w['x']}, {w['y']}) with 5+ customer interviews before moving there.")
    return acts[:3]


def render_text(res):
    r = res["read"]
    L = [f"POSITIONING MAP: {r['our_brand']} vs {r['rivals']} rival{'s' if r['rivals'] != 1 else ''}", res["map"], ""]
    L.append("Nearest rivals: " + "; ".join(f"{n['name']} ({n['distance']})" for n in res["nearest_rivals"]))
    if res["clusters"]:
        L.append("Clusters: " + " | ".join(", ".join(c) for c in res["clusters"]))
    if res["white_space"]:
        L.append("White space: " + "; ".join(f"({w['x']}, {w['y']}) {w['distance_to_nearest']} from nearest" for w in res["white_space"]))
    L.append("")
    for i, f in enumerate(res["findings"], 1):
        L += [f"{i}. [{f['rule']}] {f['quote']}", f"   rule: {f['threshold']}", f"   fix:  {f['fix']}"]
    acts = next_actions(res)
    if acts:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(acts, 1)]
    n = len(res["findings"])
    L += ["", f"FIX {n} issue{'s' if n != 1 else ''}" if n else "PASS: your position is distinct on these axes"]
    return "\n".join(L)


def demo():
    return {"our_brand": "Us",
            "x_axis": {"label": "Innovation", "low": "Traditional", "high": "Innovative"},
            "y_axis": {"label": "Price", "low": "Affordable", "high": "Premium"},
            "brands": [{"name": "Us", "x": 75, "y": 60}, {"name": "CompA", "x": 30, "y": 80},
                       {"name": "CompB", "x": 80, "y": 85}, {"name": "CompC", "x": 25, "y": 30},
                       {"name": "CompD", "x": 60, "y": 40}]}


def main(argv=None):
    p = argparse.ArgumentParser(description="Map brands on two axes; flag rivals sitting on your position and list white space.")
    p.add_argument("input", nargs="?", help="JSON file with axes, our_brand and brands")
    p.add_argument("--input", dest="input_opt", help="same as the positional file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    p.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA (labelled)")
    a = p.parse_args(argv)
    fmt = "json" if a.json_alias else a.format
    path = a.input_opt or a.input
    try:
        if a.demo:
            data = demo()
        elif path:
            data = load(path)
        else:
            raise InputError("no input file given (pass a JSON file or --demo)")
        res = analyze(data)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    code = 1 if res["findings"] else 0
    res["verdict"] = f"FIX {len(res['findings'])} issues" if code else "PASS"
    res["next_actions"] = next_actions(res)
    if a.demo:
        res["demo"] = True
    if fmt == "json":
        print(json.dumps(res, indent=2))
    else:
        if a.demo:
            print("DEMO DATA (not your market)")
        print(render_text(res))
    return code


if __name__ == "__main__":
    sys.exit(main())
