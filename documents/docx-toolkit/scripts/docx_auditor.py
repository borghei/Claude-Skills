#!/usr/bin/env python3
"""
Docx Auditor — audit a Microsoft Word .docx file using the Python standard
library only. Reads the underlying OOXML directly via zipfile + xml.etree.

Usage:
    python3 docx_auditor.py document.docx
    python3 docx_auditor.py document.docx --format json
    python3 docx_auditor.py document.docx --allowed-styles Normal,Heading1,Heading2

Exit codes: 0 clean, 1 pre-handoff findings, 2 unusable input.
"""

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def load(path):
    if not zipfile.is_zipfile(path):
        raise ValueError(f"not a .docx file (not a ZIP archive): {path}")
    with zipfile.ZipFile(path) as zf:
        return {name: zf.read(name) for name in zf.namelist()}


def parse_xml(blob):
    try:
        return ET.fromstring(blob)
    except ET.ParseError:
        return None


def text_of(element):
    return "".join(element.itertext())


def audit(path):
    files = load(path)

    document_xml = files.get("word/document.xml")
    if not document_xml:
        raise ValueError("Missing word/document.xml — file may be corrupt")
    doc = parse_xml(document_xml)
    if doc is None:
        raise ValueError("Could not parse word/document.xml")

    paragraphs = doc.findall(f".//{W_NS}p")
    paragraph_count = len(paragraphs)
    if paragraph_count == 0:
        raise ValueError("word/document.xml has no paragraphs; nothing to audit")

    full_text = " ".join(text_of(p) for p in paragraphs)
    word_count = len([w for w in re.split(r"\s+", full_text) if w.strip()])
    if word_count == 0 and not doc.findall(f".//{W_NS}tbl"):
        raise ValueError("document contains no text; nothing to audit")

    # Heading hierarchy
    headings = []
    style_usage = {}
    for p in paragraphs:
        pPr = p.find(f"{W_NS}pPr")
        if pPr is None:
            continue
        pStyle = pPr.find(f"{W_NS}pStyle")
        if pStyle is None:
            continue
        style = pStyle.get(f"{W_NS}val", "")
        style_usage[style] = style_usage.get(style, 0) + 1
        if style.lower().startswith("heading"):
            try:
                level = int(re.findall(r"\d+", style)[0])
                headings.append({"level": level, "text": text_of(p).strip()[:80]})
            except (IndexError, ValueError):
                pass

    # Detect heading gaps
    gaps = []
    prev_level = 0
    for h in headings:
        if prev_level and h["level"] > prev_level + 1:
            gaps.append({
                "from_level": prev_level,
                "to_level": h["level"],
                "at_heading": h["text"],
            })
        prev_level = h["level"]

    # Comments
    comments_xml = files.get("word/comments.xml")
    comment_count = 0
    comments = []
    if comments_xml:
        comments_doc = parse_xml(comments_xml)
        if comments_doc is not None:
            for c in comments_doc.findall(f"{W_NS}comment"):
                comments.append({
                    "author": c.get(f"{W_NS}author", ""),
                    "text": text_of(c).strip()[:120],
                })
            comment_count = len(comments)

    # Tracked changes
    tracked_change_tags = (
        f"{W_NS}ins",
        f"{W_NS}del",
        f"{W_NS}cellIns",
        f"{W_NS}cellDel",
        f"{W_NS}moveFrom",
        f"{W_NS}moveTo",
    )
    tracked_changes = sum(len(doc.findall(f".//{tag}")) for tag in tracked_change_tags)
    tracked_samples = []
    for p in paragraphs:
        if any(p.find(f".//{tag}") is not None for tag in tracked_change_tags):
            tracked_samples.append(text_of(p).strip()[:80] or "(deleted text only)")
    tracked_paragraphs = len(tracked_samples)

    # Hyperlinks
    hyperlink_count = len(doc.findall(f".//{W_NS}hyperlink"))

    # Images
    image_count = sum(1 for name in files if name.startswith("word/media/"))

    # Tables
    table_count = len(doc.findall(f".//{W_NS}tbl"))

    # Paragraphs with no style (default body)
    default_paragraphs = sum(
        1 for p in paragraphs
        if (p.find(f"{W_NS}pPr") is None
            or p.find(f"{W_NS}pPr/{W_NS}pStyle") is None)
    )

    return {
        "file": str(path),
        "word_count": word_count,
        "paragraph_count": paragraph_count,
        "default_style_paragraphs": default_paragraphs,
        "headings": headings,
        "heading_gaps": gaps,
        "styles_used": dict(sorted(style_usage.items(), key=lambda kv: -kv[1])),
        "comment_count": comment_count,
        "tracked_changes_count": tracked_changes,
        "tracked_changes_present": tracked_changes > 0,
        "tracked_change_paragraphs": tracked_paragraphs,
        "tracked_change_samples": tracked_samples[:5],
        "comments": comments[:10],
        "hyperlink_count": hyperlink_count,
        "image_count": image_count,
        "table_count": table_count,
    }


MAX_STYLES = 8  # internal heuristic: more distinct paragraph styles than this reads as sprawl


def build_findings(result, allowed, max_styles):
    """Each finding: rule, evidence quoted from the file, fix."""
    f = []
    if result["comment_count"]:
        for c in result["comments"][:3]:
            f.append({
                "rule": "open comment",
                "evidence": f'{c["author"] or "unknown"}: "{c["text"]}"',
                "fix": "Resolve or delete this comment in Word (Review > Delete) before sending.",
            })
        extra = result["comment_count"] - min(3, len(result["comments"]))
        if extra > 0:
            f.append({"rule": "open comments",
                      "evidence": f"{extra} more comment(s) not listed above",
                      "fix": "Review > Delete > Delete All Comments in Document, after reading them."})
    if result["tracked_changes_present"]:
        sample = result["tracked_change_samples"][0] if result["tracked_change_samples"] else ""
        f.append({
            "rule": "tracked changes present",
            "evidence": f'{result["tracked_changes_count"]} mark(s) in '
                        f'{result["tracked_change_paragraphs"]} paragraph(s), first near: "{sample}"',
            "fix": "Review > Accept All Changes (or Reject All), then turn Track Changes off.",
        })
    for g in result["heading_gaps"]:
        f.append({
            "rule": "heading level skipped",
            "evidence": f'H{g["from_level"]} -> H{g["to_level"]} at "{g["at_heading"]}"',
            "fix": f'Restyle "{g["at_heading"]}" as Heading {g["from_level"] + 1} '
                   f'or add the missing Heading {g["from_level"] + 1}.',
        })
    hs = result["headings"]
    if hs and hs[0]["level"] > 1:
        f.append({
            "rule": "first heading is not H1",
            "evidence": f'first heading "{hs[0]["text"]}" is H{hs[0]["level"]}',
            "fix": f'Restyle "{hs[0]["text"]}" as Heading 1.',
        })
    for h in hs:
        if not h["text"]:
            f.append({"rule": "empty heading",
                      "evidence": f'an empty H{h["level"]} paragraph',
                      "fix": "Delete the empty heading paragraph or type its text."})
            break
    if allowed is not None:
        bad = [st for st in result["styles_used"] if st not in allowed]
        for st in bad:
            f.append({
                "rule": "style outside allowed set",
                "evidence": f'style "{st}" used by {result["styles_used"][st]} paragraph(s)',
                "fix": f'Reapply an allowed style ({", ".join(sorted(a for a in allowed if a))}) to those paragraphs.',
            })
    elif len(result["styles_used"]) > max_styles:
        f.append({
            "rule": f"style sprawl (> {max_styles} styles, internal heuristic)",
            "evidence": f'{len(result["styles_used"])} styles: ' + ", ".join(result["styles_used"]),
            "fix": "Merge rarely used styles into the core set, or pass --allowed-styles to enforce your style guide.",
        })
    return f


def render_human(result, findings):
    lines = [f"Audit: {result['file']}"]
    lines.append(f"Read: {result['word_count']} words, {result['paragraph_count']} paragraphs, "
                 f"{result['table_count']} tables, {result['hyperlink_count']} hyperlinks, "
                 f"{result['image_count']} images, {result['comment_count']} comments, "
                 f"{result['tracked_changes_count']} tracked-change marks")
    lines.append(f"Default-style paragraphs: {result['default_style_paragraphs']}")
    lines.append("")
    lines.append(f"Heading hierarchy ({len(result['headings'])} headings):")
    for h in result["headings"][:30]:
        lines.append(f"  {'  ' * (h['level'] - 1)}H{h['level']}: {h['text']}")
    if len(result["headings"]) > 30:
        lines.append(f"  ... and {len(result['headings']) - 30} more")
    lines.append("")
    lines.append(f"Styles used ({len(result['styles_used'])}):")
    for style, count in list(result["styles_used"].items())[:15]:
        lines.append(f"  {style:<30} {count}")
    lines.append("")
    if findings:
        for i, x in enumerate(findings, 1):
            lines.append(f"{i}. {x['rule']}: {x['evidence']}")
            lines.append(f"   Fix: {x['fix']}")
        lines.append("")
        lines.append(f"FIX {len(findings)} issue(s) before handoff")
    else:
        lines.append("PASS: no pre-handoff issues")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Audit a .docx file for pre-handoff issues (stdlib only). "
                    "Exit 0 clean, 1 findings, 2 unusable input.")
    parser.add_argument("docx", help="Path to .docx file")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--allowed-styles", default=None,
                        help="comma-separated style ids allowed (e.g. Normal,Heading1,Heading2); "
                             "any other style used is a finding")
    parser.add_argument("--max-styles", type=int, default=MAX_STYLES,
                        help=f"style-sprawl threshold when no allowed list is given (default {MAX_STYLES})")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    path = Path(args.docx)
    if not path.is_file():
        print(f"BLOCKED: file not found: {path}", file=sys.stderr)
        return 2
    try:
        result = audit(path)
    except (ValueError, zipfile.BadZipFile, OSError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    allowed = None
    if args.allowed_styles:
        allowed = {x.strip() for x in args.allowed_styles.split(",") if x.strip()}
        allowed.add("")  # unstyled paragraphs are not counted in styles_used
    findings = build_findings(result, allowed, args.max_styles)
    if fmt == "json":
        print(json.dumps({"verdict": "FIX" if findings else "PASS",
                          "findings": findings, "audit": result}, indent=2))
    else:
        print(render_human(result, findings))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
