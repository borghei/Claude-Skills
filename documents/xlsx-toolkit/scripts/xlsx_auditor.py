#!/usr/bin/env python3
"""
Xlsx Auditor — audit a Microsoft Excel .xlsx file using the Python standard
library only. Reads OOXML directly via zipfile + xml.etree.

Usage:
    python xlsx_auditor.py model.xlsx
    python xlsx_auditor.py model.xlsx --format json

Exit codes: 0 no handoff issues, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


X_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def parse_xml(blob):
    try:
        return ET.fromstring(blob)
    except ET.ParseError:
        return None


def list_sheets_from_workbook(workbook_xml, rels_xml):
    """Return list of (name, sheetId, relId, hidden, target) by joining workbook.xml + rels."""
    wb = parse_xml(workbook_xml)
    if wb is None:
        return []

    rels_targets = {}
    if rels_xml:
        rels = parse_xml(rels_xml)
        if rels is not None:
            for rel in rels:
                rels_targets[rel.attrib.get("Id", "")] = rel.attrib.get("Target", "")

    sheets = []
    for sheet in wb.findall(f"{X_NS}sheets/{X_NS}sheet"):
        rel_id = sheet.attrib.get(
            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", ""
        )
        sheets.append({
            "name": sheet.attrib.get("name", "(unnamed)"),
            "sheet_id": sheet.attrib.get("sheetId", ""),
            "rel_id": rel_id,
            "hidden": sheet.attrib.get("state", "visible") in ("hidden", "veryHidden"),
            "target": rels_targets.get(rel_id, ""),
        })
    return sheets


def audit_sheet(sheet_xml):
    doc = parse_xml(sheet_xml)
    if doc is None:
        return {"cell_count": 0, "formula_count": 0, "errors": [], "ref_formulas": [], "unparsed": True}
    cells = doc.findall(f".//{X_NS}c")
    cell_count = len(cells)
    formula_count = sum(1 for c in cells if c.find(f"{X_NS}f") is not None)
    errors = []
    ref_formulas = []
    for c in cells:
        ref = c.attrib.get("r", "?")
        v = c.find(f"{X_NS}v")
        if c.attrib.get("t") == "e":
            errors.append((ref, (v.text or "").strip() if v is not None else "#ERROR"))
        f = c.find(f"{X_NS}f")
        if f is not None and f.text and "#REF!" in f.text:
            ref_formulas.append((ref, f.text))
    return {"cell_count": cell_count, "formula_count": formula_count,
            "errors": errors, "ref_formulas": ref_formulas}


def named_ranges(workbook_xml):
    wb = parse_xml(workbook_xml)
    if wb is None:
        return []
    return [
        {"name": dn.attrib.get("name", ""), "scope": dn.attrib.get("localSheetId", "global"),
         "refers_to": (dn.text or "").strip()}
        for dn in wb.findall(f"{X_NS}definedNames/{X_NS}definedName")
    ]


def external_links(files):
    """Count external link parts; capture targets where possible."""
    targets = []
    for name, blob in files.items():
        if name.startswith("xl/externalLinks/_rels/"):
            doc = parse_xml(blob)
            if doc is not None:
                for rel in doc:
                    target = rel.attrib.get("Target", "")
                    if target:
                        targets.append(target)
    return targets


def data_validation_count(sheet_xml):
    doc = parse_xml(sheet_xml)
    if doc is None:
        return 0
    return len(doc.findall(f".//{X_NS}dataValidation"))


def audit(path):
    if not zipfile.is_zipfile(path):
        raise ValueError(f"not a valid .xlsx (zip) file: {path}")
    with zipfile.ZipFile(path) as zf:
        files = {name: zf.read(name) for name in zf.namelist()}

    workbook_xml = files.get("xl/workbook.xml")
    if not workbook_xml:
        raise ValueError("missing xl/workbook.xml, file may be corrupt")

    rels_xml = files.get("xl/_rels/workbook.xml.rels")
    if parse_xml(workbook_xml) is None:
        raise ValueError("xl/workbook.xml is not valid XML")
    sheets = list_sheets_from_workbook(workbook_xml, rels_xml)
    if not sheets:
        raise ValueError("workbook lists no sheets")

    total_cells = 0
    total_formulas = 0
    total_validations = 0

    for sheet in sheets:
        target = sheet["target"]
        sheet.update({"cell_count": 0, "formula_count": 0, "formula_density_pct": 0,
                      "validations": 0, "errors": [], "ref_formulas": [], "unread": True})
        if not target:
            continue
        target_norm = target.replace("../", "").replace("./", "")
        if target_norm.startswith("xl/"):
            blob = files.get(target_norm)
        else:
            blob = files.get(f"xl/{target_norm}")
        if not blob:
            continue
        sheet_stats = audit_sheet(blob)
        cell_count = sheet_stats["cell_count"]
        formula_count = sheet_stats["formula_count"]
        validations = data_validation_count(blob)
        density = round(100 * formula_count / cell_count, 1) if cell_count else 0
        sheet.update({
            "cell_count": cell_count,
            "formula_count": formula_count,
            "formula_density_pct": density,
            "validations": validations,
            "errors": sheet_stats["errors"],
            "ref_formulas": sheet_stats["ref_formulas"],
            "unread": bool(sheet_stats.get("unparsed")),
        })
        total_cells += cell_count
        total_formulas += formula_count
        total_validations += validations

    result = {
        "file": str(path),
        "size_kb": round(Path(path).stat().st_size / 1024, 1),
        "sheet_count": len(sheets),
        "hidden_sheet_count": sum(1 for s in sheets if s["hidden"]),
        "total_cells": total_cells,
        "total_formulas": total_formulas,
        "total_validations": total_validations,
        "named_ranges": named_ranges(workbook_xml),
        "external_links": external_links(files),
        "sheets": sheets,
    }
    result["findings"] = build_findings(result)
    return result


LOCAL_MARKERS = ["c:\\", "c:/", "users\\", "/users/", "/home/", ".local", "file:///"]


def build_findings(r):
    """Each finding: rule, quote (from the input), fix. Rules are internal handoff heuristics."""
    out = []
    for s in r["sheets"]:
        if s["hidden"]:
            out.append({"rule": "hidden-sheet", "quote": f"sheet '{s['name']}' is hidden",
                        "fix": f"Unhide '{s['name']}' and confirm it is meant to ship, or delete it before sending."})
        if s.get("unread"):
            out.append({"rule": "sheet-unread", "quote": f"sheet '{s['name']}' could not be read (target '{s['target']}')",
                        "fix": "Open the file in Excel and re-save it; the sheet part is missing or malformed."})
        for ref, val in s["errors"][:5]:
            out.append({"rule": "error-value", "quote": f"{s['name']}!{ref} holds {val}",
                        "fix": f"Fix the formula in {s['name']}!{ref} or remove the cell."})
        for ref, f in s["ref_formulas"][:5]:
            out.append({"rule": "broken-reference", "quote": f"{s['name']}!{ref}: ={f}",
                        "fix": f"Re-point the deleted reference in {s['name']}!{ref}."})
    for link in r["external_links"]:
        local = any(m in link.lower() for m in LOCAL_MARKERS)
        out.append({"rule": "external-link-local" if local else "external-link",
                    "quote": f"external link: {link}",
                    "fix": "Data > Edit Links > Break Link (paste values), or re-point to a shared location."
                           if not local else
                           "Local path will not exist on the recipient's machine. Data > Edit Links > Break Link, then paste values."})
    for nr in r["named_ranges"]:
        if "#REF!" in nr.get("refers_to", ""):
            out.append({"rule": "broken-named-range", "quote": f"name '{nr['name']}' = {nr['refers_to']}",
                        "fix": f"Formulas > Name Manager: delete or re-point '{nr['name']}'."})
    return out


def render_human(result):
    lines = [f"Audit: {result['file']}"]
    lines.append("")
    lines.append(f"  Size:                  {result['size_kb']} KB")
    lines.append(f"  Sheets:                {result['sheet_count']} ({result['hidden_sheet_count']} hidden)")
    lines.append(f"  Total cells (non-empty):{result['total_cells']}")
    lines.append(f"  Total formulas:        {result['total_formulas']}")
    lines.append(f"  Data validations:      {result['total_validations']}")
    lines.append(f"  Named ranges:          {len(result['named_ranges'])}")
    lines.append(f"  External links:        {len(result['external_links'])}")
    lines.append("")
    if result["sheets"]:
        lines.append(f"{'Sheet':<32}{'Cells':>8}{'Formulas':>10}{'Density':>10}  Hidden")
        lines.append("-" * 70)
        for s in result["sheets"]:
            density = f"{s.get('formula_density_pct', 0)}%"
            hidden = "yes" if s["hidden"] else ""
            name = s["name"][:30]
            lines.append(f"{name:<32}{s.get('cell_count', 0):>8}{s.get('formula_count', 0):>10}{density:>10}  {hidden}")
    if result["external_links"]:
        lines.append("")
        lines.append("External links (review carefully):")
        for link in result["external_links"][:10]:
            lines.append(f"  • {link}")
    if result["named_ranges"]:
        lines.append("")
        lines.append(f"Named ranges (top 10 of {len(result['named_ranges'])}):")
        for nr in result["named_ranges"][:10]:
            lines.append(f"  • {nr['name']} (scope: {nr['scope']})")
    lines.append("")
    f = result["findings"]
    if f:
        lines.append("Pre-handoff findings:")
        for x in f:
            lines.append(f"  [{x['rule']}] {x['quote']}")
            lines.append(f"      fix: {x['fix']}")
        lines.append("")
        lines.append(f"FIX {len(f)} issue(s)")
    else:
        lines.append("PASS: no hidden sheets, error cells, broken references or external links found.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Audit a .xlsx file (stdlib only). Exit 0 clean, 1 findings, 2 unusable input.")
    parser.add_argument("xlsx", help="Path to .xlsx file")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()

    path = Path(args.xlsx)
    if not path.is_file():
        print(f"BLOCKED: file not found: {path}", file=sys.stderr)
        return 2

    try:
        result = audit(path)
    except (ValueError, zipfile.BadZipFile, OSError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render_human(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
