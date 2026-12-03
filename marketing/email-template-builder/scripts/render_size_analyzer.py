#!/usr/bin/env python3
"""Email size analyzer: HTML weight against Gmail's ~102 KB clipping point.

Usage:
    python3 scripts/render_size_analyzer.py template.html [--format text|json]
    python3 scripts/render_size_analyzer.py --dir assets/size_demo

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty, not HTML, no .html in --dir).
Gmail clips messages whose HTML exceeds about 102 KB (long-documented behavior); images are
fetched separately and do not count, but inline base64 images do.
"""
import argparse
import re
import sys
from pathlib import Path

import emailkit as ek

CLIP_KB, WARN_KB = 102, 80  # WARN_KB is a heuristic safety margin


def analyze(name, html):
    raw = len(html.encode())
    kb = raw / 1024
    comments = sum(len(c.encode()) for c in re.findall(r"<!--.*?-->", html, re.S))
    b64 = sum(len(s.encode()) for s in re.findall(r'src\s*=\s*"(data:[^"]*)"', html, re.I))
    ws = raw - len(re.sub(r"\s+", " ", html).encode())
    styles = sum(len(s.encode()) for s in re.findall(r'\bstyle\s*=\s*"([^"]*)"', html))
    tags = len(re.findall(r"<\w+", html))
    out = []
    if not re.search(r"<(html|body|table)\b", html, re.I):
        out.append(ek.finding("not-an-email", f"{name}: {raw} bytes, no <html>, <body> or <table>", "a full email document",
                              "pass the rendered email file, not a fragment; a small size does not make a fragment sendable"))
    if kb > CLIP_KB:
        out.append(ek.finding("gmail-clip", f"{name}: {kb:.1f} KB", f"under {CLIP_KB} KB", f"remove {kb - CLIP_KB:.1f} KB (see the breakdown); "
                              "the footer and unsubscribe link are what gets clipped", "Gmail clipping behavior (long-documented)", "error"))
    elif kb > WARN_KB:
        out.append(ek.finding("near-clip", f"{name}: {kb:.1f} KB", f"under {WARN_KB} KB leaves headroom (heuristic)",
                              f"trim about {kb - WARN_KB:.1f} KB before adding content"))
    if b64:
        out.append(ek.finding("base64-images", f"{name}: {b64 / 1024:.1f} KB of data: URIs", "no inline base64 images",
                              "host the images and reference them by https URL"))
    if comments > 500:
        out.append(ek.finding("html-comments", f"{name}: {comments / 1024:.1f} KB of comments", "under 500 bytes (heuristic)",
                              "strip <!-- --> comments in the build step"))
    if ws > raw * 0.15:
        out.append(ek.finding("whitespace", f"{name}: {ws / 1024:.1f} KB whitespace ({ws * 100 // raw}% of file)", "15% or less (heuristic)",
                              "minify the HTML in the build step"))
    if tags > 500:
        out.append(ek.finding("element-count", f"{name}: {tags} elements", "500 or fewer (heuristic)",
                              "simplify nested tables and repeated wrappers"))
    return out, {"file": name, "html_kb": round(kb, 2), "headroom_kb": round(CLIP_KB - kb, 2), "elements": tags,
                 "inline_style_kb": round(styles / 1024, 2), "comments_kb": round(comments / 1024, 2),
                 "base64_kb": round(b64 / 1024, 2), "whitespace_kb": round(ws / 1024, 2)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ek.add_common(ap)
    ap.add_argument("--dir", help="analyze every .html file in this directory")
    args = ap.parse_args()
    if args.dir:
        d = Path(args.dir)
        if not d.is_dir():
            ek.die(f"{args.dir} is not a directory")
        files = sorted(d.glob("*.html"))
        if not files:
            ek.die(f"no .html files in {args.dir}")
        paths = [str(f) for f in files]
    elif args.input or args.file:
        paths = [args.input or args.file]
    else:
        ap.error("give a template file or --dir")
    findings, rows = [], []
    for p in paths:
        f, row = analyze(Path(p).name if p != "-" else "stdin", ek.load_html(p))
        findings += f
        rows.append(row)
    read = rows[0] if len(rows) == 1 else {"files": len(rows), "largest_kb": max(r["html_kb"] for r in rows)}
    sys.exit(ek.report("render_size_analyzer", read, findings, ek.fmt_of(args), {"files": rows} if len(rows) > 1 else None))


if __name__ == "__main__":
    main()
