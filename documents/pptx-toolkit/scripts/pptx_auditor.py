#!/usr/bin/env python3
"""Pptx Auditor - audit a .pptx deck for handoff using only the standard library.

Reads OOXML via zipfile + xml.etree. Every finding quotes the slide and gives a fix.
Thresholds come from references/deck_density_rubric.md (internal heuristics, not a study).

Usage:
    python3 pptx_auditor.py deck.pptx [--purpose talk|investor|board|sales|internal|training]
                                      [--format text|json]

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, not a deck, no slides).
"""

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

P_NS = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

# Internal heuristics from references/deck_density_rubric.md:
# purpose -> (max words per slide, notes coverage target %, max animation effects per slide on average)
PURPOSES = {
    "talk": (15, 90, 1.0),
    "investor": (30, 70, 0.0),
    "board": (50, 70, 1.0),
    "sales": (25, 70, 1.0),
    "internal": (60, 0, 1.0),
    "training": (80, 0, 1.0),
}
DEFAULT_PURPOSE = None  # no purpose given: generic caps below
GENERIC = (60, 70, 1.0)


class Unusable(Exception):
    pass


def parse_xml(blob):
    try:
        return ET.fromstring(blob)
    except ET.ParseError:
        return None


def natural_key(name):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]


def slide_text(doc):
    runs = doc.findall(f".//{A_NS}t")
    return " ".join((r.text or "").strip() for r in runs if (r.text or "").strip())


def effect_count(doc):
    """Animation effects = timing nodes that carry a preset class (entr/exit/emph/path)."""
    return sum(1 for n in doc.findall(f".//{P_NS}timing//{P_NS}cTn") if n.attrib.get("presetClass"))


def rels_for(files, slide_path):
    rel_path = slide_path.replace("slides/", "slides/_rels/") + ".rels"
    blob = files.get(rel_path)
    doc = parse_xml(blob) if blob else None
    return list(doc) if doc is not None else []


def notes_text(files, slide_path):
    for rel in rels_for(files, slide_path):
        if "notesSlide" in rel.attrib.get("Type", ""):
            target = rel.attrib.get("Target", "").replace("../", "")
            blob = files.get(f"ppt/{target}")
            doc = parse_xml(blob) if blob else None
            if doc is None:
                return ""
            txt = " ".join((r.text or "") for r in doc.findall(f".//{A_NS}t"))
            return re.sub(r"\d+", "", txt).strip()  # drop slide-number placeholder
    return ""


def theme_name(files):
    for name in sorted(files):
        if name.startswith("ppt/theme/theme") and name.endswith(".xml"):
            doc = parse_xml(files[name])
            if doc is not None:
                return doc.attrib.get("name", "(unnamed)")
    return "(unknown)"


def load(path):
    p = Path(path)
    if not p.is_file():
        raise Unusable(f"file not found: {p}")
    if not zipfile.is_zipfile(p):
        raise Unusable(f"not a .pptx (not a zip archive): {p}")
    try:
        with zipfile.ZipFile(p) as zf:
            files = {n: zf.read(n) for n in zf.namelist()}
    except (zipfile.BadZipFile, OSError) as exc:
        raise Unusable(f"cannot read archive: {exc}")
    if "ppt/presentation.xml" not in files:
        raise Unusable("not a PowerPoint deck: ppt/presentation.xml is missing")
    return files


def audit(path, purpose=None):
    files = load(path)
    max_words, notes_target, max_anim = PURPOSES.get(purpose, GENERIC)
    names = sorted((n for n in files if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=natural_key)
    if not names:
        raise Unusable("deck has no slides (no ppt/slides/slideN.xml)")

    slides, unparsed = [], []
    for i, name in enumerate(names, 1):
        doc = parse_xml(files[name])
        if doc is None:
            unparsed.append(name.split("/")[-1])
            continue
        text = slide_text(doc)
        rels = rels_for(files, name)
        slides.append({
            "number": i,
            "name": name.split("/")[-1],
            "words": len(text.split()),
            "text_start": text[:60],
            "hidden": doc.attrib.get("show") == "0",
            "animation_effects": effect_count(doc),
            "image_count": sum(1 for r in rels if "/media/" in r.attrib.get("Target", "")),
            "has_notes": len(notes_text(files, name)) > 5,
        })
    if not slides:
        raise Unusable("no slide XML could be parsed")

    n = len(slides)
    notes_n = sum(s["has_notes"] for s in slides)
    notes_pct = round(100 * notes_n / n, 1)
    total_words = sum(s["words"] for s in slides)
    total_anim = sum(s["animation_effects"] for s in slides)

    findings = []
    for s in slides:
        label = f"slide {s['number']} ({s['name']})"
        quote = f"\"{s['text_start']}\"" if s["text_start"] else "(no text)"
        if s["words"] > max_words:
            parts = math.ceil(s["words"] / max_words)
            findings.append({
                "rule": "density", "slide": s["number"],
                "finding": f"{label} has {s['words']} words, over the {max_words}-word cap; starts {quote}",
                "fix": f"Split into {parts} slides of at most {max_words} words, or move detail to speaker notes.",
            })
        if s["hidden"]:
            findings.append({
                "rule": "hidden", "slide": s["number"],
                "finding": f"{label} is hidden; starts {quote}",
                "fix": "Delete it if it is leftover, or confirm it ships as intentional backup (Slide Show > Hide Slide to unhide).",
            })
    if notes_target and notes_pct < notes_target:
        missing = [s["number"] for s in slides if not s["has_notes"] and not s["hidden"]][:10]
        findings.append({
            "rule": "notes", "slide": None,
            "finding": f"speaker-notes coverage is {notes_pct}% ({notes_n}/{n}), target {notes_target}% for this purpose; missing on slides {missing}",
            "fix": "Add a 30-second talk track per slide (purpose, key line, transition) to the listed slides.",
        })
    if n and total_anim / n > max_anim:
        findings.append({
            "rule": "animation", "slide": None,
            "finding": f"{total_anim} animation effects over {n} slides = {round(total_anim / n, 2)} per slide, above {max_anim}",
            "fix": "Remove builds that do not narrate a number; split reveal-by-reveal slides instead.",
        })
    if unparsed:
        findings.append({
            "rule": "unreadable", "slide": None,
            "finding": f"{len(unparsed)} slide file(s) could not be parsed and were skipped: {unparsed}",
            "fix": "Open and re-save the deck in PowerPoint, then re-run.",
        })

    findings = findings[:50]
    return {
        "file": str(path),
        "purpose": purpose or "generic (no --purpose given)",
        "thresholds": {"max_words_per_slide": max_words, "notes_target_pct": notes_target,
                       "max_animation_effects_per_slide": max_anim,
                       "source": "internal heuristics, references/deck_density_rubric.md"},
        "read": {"slides_parsed": n, "slides_unparsed": len(unparsed)},
        "theme": theme_name(files),
        "slide_count": n,
        "hidden_slide_count": sum(s["hidden"] for s in slides),
        "slides_with_notes": notes_n,
        "notes_coverage_pct": notes_pct,
        "words_total": total_words,
        "words_per_slide_mean": round(total_words / n, 1),
        "words_per_slide_max": max(s["words"] for s in slides),
        "animation_effects_total": total_anim,
        "images_total": sum(s["image_count"] for s in slides),
        "embedded_media_total": sum(1 for f in files if f.startswith("ppt/media/")),
        "findings": findings,
        "next_actions": next_actions(findings),
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "slides": slides,
    }


def next_actions(findings):
    order = ["density", "notes", "hidden", "animation", "unreadable"]
    seen = []
    for rule in order:
        for f in findings:
            if f["rule"] == rule:
                seen.append(f["fix"])
                break
    return seen[:3]


def render_text(r):
    out = [f"Audit: {r['file']}  (purpose: {r['purpose']})",
           f"Read {r['read']['slides_parsed']} slides ({r['read']['slides_unparsed']} unparsed). Theme: {r['theme']}",
           f"  Words/slide: mean {r['words_per_slide_mean']}, max {r['words_per_slide_max']} (cap {r['thresholds']['max_words_per_slide']})",
           f"  Speaker notes: {r['slides_with_notes']}/{r['slide_count']} ({r['notes_coverage_pct']}%)",
           f"  Hidden slides: {r['hidden_slide_count']}   Animation effects: {r['animation_effects_total']}"
           f"   Images: {r['images_total']}   Media files: {r['embedded_media_total']}", ""]
    for f in r["findings"]:
        out.append(f"- [{f['rule']}] {f['finding']}\n    fix: {f['fix']}")
    if r["next_actions"]:
        out.append("\nNext actions:")
        out += [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out.append(f"\n{r['verdict']}")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Audit a .pptx deck (stdlib only).")
    ap.add_argument("pptx", help="path to a .pptx file")
    ap.add_argument("--purpose", choices=sorted(PURPOSES),
                    help="deck purpose; sets density/notes/animation thresholds (default: generic caps)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args(argv)
    try:
        r = audit(args.pptx, args.purpose)
    except Unusable as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # corrupt XML structure etc.
        print(f"Error: cannot audit deck: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (args.json or args.format == "json") else render_text(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
