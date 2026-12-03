#!/usr/bin/env python3
"""Email template validator: client compatibility, responsiveness, accessibility.

Usage:
    python3 scripts/template_validator.py template.html [--format text|json]

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty, not HTML).
"""
import argparse
import re
import sys

import emailkit as ek

OUTLOOK = "Outlook (Windows) renders with the Word engine, no flex/grid (long-documented client behavior)"


def line_of(html, m):
    return f"line {html.count(chr(10), 0, m.start()) + 1}: " + ek.snippet(html[m.start(): m.start() + 80].split("\n")[0], 70)


def validate(html):
    out = []
    for pat, rule, fix in [
        (r"<!doctype", "missing-doctype", "start the file with <!DOCTYPE html>"),
        (r"<html\b", "missing-html-tag", 'wrap the document in <html lang="en">'),
        (r"<body\b", "missing-body-tag", "wrap the content in <body>"),
    ]:
        if not re.search(pat, html, re.I):
            out.append(ek.finding(rule, "not present in file", "required document structure", fix, "HTML spec", "error"))
    if re.search(r"<html\b", html, re.I) and not re.search(r"<html[^>]+\blang\s*=", html, re.I):
        out.append(ek.finding("missing-lang", ek.snippet(re.search(r"<html[^>]*>", html, re.I).group(0)),
                              "lang attribute on <html>", 'use <html lang="en"> (your language code)', "WCAG 3.1.1"))
    if not re.search(r'name\s*=\s*["\']viewport', html, re.I):
        out.append(ek.finding("missing-viewport", "no viewport meta tag", "present for mobile scaling",
                              'add <meta name="viewport" content="width=device-width, initial-scale=1">'))
    if not re.search(r"charset\s*=\s*[\"']?utf-8", html, re.I):
        out.append(ek.finding("missing-charset", "no UTF-8 charset declared", "UTF-8 declared",
                              'add <meta charset="utf-8"> inside <head>'))
    for pat, rule, why, fix in [
        (r"display\s*:\s*flex", "css-flexbox", OUTLOOK, "replace with a <table role=\"presentation\"> layout"),
        (r"display\s*:\s*grid", "css-grid", OUTLOOK, "replace with a <table role=\"presentation\"> layout"),
        (r"var\(\s*--", "css-variables", "custom properties are unsupported in many clients (heuristic)", "inline the literal value"),
        (r"calc\(", "css-calc", "calc() is unsupported in Outlook (Windows)", "use a fixed px or % value"),
    ]:
        m = re.search(pat, html, re.I)
        if m:
            out.append(ek.finding(rule, line_of(html, m), why, fix))
    if not re.search(r"<table\b", html, re.I):
        out.append(ek.finding("no-table-layout", "no <table> element", "table layout for broad client support (heuristic)",
                              'build the layout from <table role="presentation" width="100%" cellpadding="0" cellspacing="0">'))
    if re.search(r"<style\b", html, re.I) and not re.search(r'\bstyle\s*=\s*"', html, re.I):
        out.append(ek.finding("no-inline-styles", "<style> block(s) and zero inline style attributes",
                              "critical styles inlined (some clients drop <style>; heuristic)",
                              "run the HTML through a CSS inliner (e.g. juice) or use MJML/React Email, which inline for you"))
    imgs = re.findall(r"<img\b[^>]*>", html, re.I)
    for i in imgs:
        if not re.search(r'\balt\s*=\s*["\'][^"\']+', i, re.I):
            out.append(ek.finding("image-missing-alt", ek.snippet(i), "non-empty alt on content images",
                                  'add alt="<what the image shows>"', "WCAG 1.1.1"))
        if not (re.search(r"\bwidth\s*=", i, re.I) and re.search(r"\bheight\s*=", i, re.I)):
            out.append(ek.finding("image-missing-size", ek.snippet(i), "width and height attributes on every <img>",
                                  "add width=\"N\" height=\"N\" so layout holds while images load"))
    if not re.search(r"@media", html, re.I):
        out.append(ek.finding("no-media-query", "no @media rule", "a mobile breakpoint (heuristic)",
                              "add @media (max-width:600px){ .container{width:100%!important} }"))
    wide = [(m, int(m.group(1))) for m in re.finditer(r'(?<![-\w])(?:max-)?width\s*[:=]\s*"?(\d{3,4})(?:px)?', html, re.I) if int(m.group(1)) > 600]
    if wide:
        m, w = max(wide, key=lambda x: x[1])
        out.append(ek.finding("container-too-wide", f"{w}px: {line_of(html, m)}", "600px or less (common convention)",
                              "set the outer container to width=\"600\" and max-width:600px"))
    if not re.search(r"prefers-color-scheme\s*:\s*dark", html, re.I):
        out.append(ek.finding("no-dark-mode", "no prefers-color-scheme: dark rule", "dark-mode styles present (heuristic)",
                              "add @media (prefers-color-scheme: dark){ body{background:#111!important;color:#eee!important} }"))
    kb = len(html.encode()) / 1024
    if kb > 102:
        out.append(ek.finding("gmail-clip", f"{kb:.0f} KB of HTML", "under 102 KB", "run render_size_analyzer.py for a breakdown and trim",
                              "Gmail clipping behavior (long-documented)", "error"))
    read = {"bytes": len(html.encode()), "images": len(imgs), "tables": len(re.findall(r"<table\b", html, re.I)),
            "inline_styles": len(re.findall(r'\bstyle\s*=\s*"', html, re.I))}
    return out, read


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ek.add_common(ap)
    args = ap.parse_args()
    path = args.input or args.file
    if not path:
        ap.error("give a template file (positional or --input)")
    findings, read = validate(ek.load_html(path))
    sys.exit(ek.report("template_validator", read, findings, ek.fmt_of(args)))


if __name__ == "__main__":
    main()
