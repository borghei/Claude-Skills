#!/usr/bin/env python3
"""
PDF Auditor - audit a PDF for pre-handoff leaks and inbound security markers.
Standard library only, read-only, no network.

Usage:
    python3 pdf_auditor.py document.pdf
    python3 pdf_auditor.py document.pdf --expected-author "Jane Doe" --forbid "Acme Corp"
    python3 pdf_auditor.py document.pdf --format json

Exit codes: 0 clean, 1 findings, 2 unusable input (missing, unreadable, empty, not a PDF).
"""

import argparse
import json
import re
import sys
from pathlib import Path

VERSION_RE = re.compile(rb"%PDF-(\d\.\d)")
PAGE_OBJ_RE = re.compile(rb"/Type\s*/Page(?![s\w])")
ENCRYPT_RE = re.compile(rb"/Encrypt\b")
JS_RE = re.compile(rb"/(?:JS|JavaScript)\b")
AA_RE = re.compile(rb"/AA\b")
LAUNCH_RE = re.compile(rb"/Launch\b")
EMBEDDED_RE = re.compile(rb"/(?:EmbeddedFiles|EmbeddedFile)\b")
OBJSTM_RE = re.compile(rb"/Type\s*/ObjStm\b")
INFO_RE = re.compile(rb"/Info\s+(\d+)\s+(\d+)\s+R")
XMP_RE = re.compile(rb"<x:xmpmeta[^>]*>(.+?)</x:xmpmeta>", re.DOTALL)
INFO_KEYS = ["Title", "Author", "Subject", "Keywords", "Creator", "Producer", "CreationDate", "ModDate"]
WORKING_TITLE_RE = re.compile(r"\b(draft|wip|internal|tbd|untitled|do not (?:send|share))\b", re.I)

ESCAPES = {ord("n"): b"\n", ord("r"): b"\r", ord("t"): b"\t", ord("b"): b"\b", ord("f"): b"\f",
           ord("("): b"(", ord(")"): b")", ord("\\"): b"\\"}


def read_literal(buf, i):
    """buf[i] is '('. Return (decoded bytes, index after closing paren); handles nesting and escapes."""
    depth, out, i = 1, bytearray(), i + 1
    while i < len(buf) and depth:
        c = buf[i]
        if c == 0x5C and i + 1 < len(buf):
            n = buf[i + 1]
            if n in ESCAPES:
                out += ESCAPES[n]
                i += 2
            elif 0x30 <= n <= 0x37:
                j = i + 1
                while j < len(buf) and j < i + 4 and 0x30 <= buf[j] <= 0x37:
                    j += 1
                out.append(int(buf[i + 1:j], 8) & 0xFF)
                i = j
            else:
                i += 2
            continue
        if c == 0x28:
            depth += 1
        elif c == 0x29:
            depth -= 1
            if depth == 0:
                i += 1
                break
        out.append(c)
        i += 1
    return bytes(out), i


def to_text(raw):
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace")
    return raw.decode("latin-1", errors="replace")


def read_hex(buf, i):
    end = buf.find(b">", i)
    if end < 0:
        return b"", len(buf)
    h = re.sub(rb"\s+", b"", buf[i + 1:end])
    if len(h) % 2:
        h += b"0"
    try:
        return bytes.fromhex(h.decode("ascii")), end + 1
    except ValueError:
        return b"", end + 1


def extract_info(data):
    m = INFO_RE.search(data)
    if not m:
        return {}
    om = re.search(rb"(?<!\d)" + m.group(1) + rb"\s+" + m.group(2) + rb"\s+obj\b(.+?)\bendobj\b", data, re.DOTALL)
    if not om:
        return {}
    body, fields = om.group(1), {}
    for key in INFO_KEYS:
        km = re.search(rb"/" + key.encode() + rb"\s*([(<])", body)
        if not km:
            continue
        start = km.end() - 1
        raw = read_literal(body, start)[0] if km.group(1) == b"(" else read_hex(body, start)[0]
        fields[key] = to_text(raw)
    return fields


def extract_xmp(data):
    m = XMP_RE.search(data)
    if not m:
        return {}
    xmp, fields = m.group(1).decode("utf-8", errors="replace"), {}
    for tag in ["dc:title", "dc:creator", "dc:description", "xmp:CreatorTool",
                "xmp:CreateDate", "xmp:ModifyDate", "pdf:Producer"]:
        t = re.search(rf"<{re.escape(tag)}[^>]*>(.+?)</{re.escape(tag)}>", xmp, re.DOTALL)
        if t:
            fields[tag] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t.group(1))).strip()
    return fields


def snippet(data, rx):
    m = rx.search(data)
    if not m:
        return ""
    s = data[m.start():m.end() + 50]
    return re.sub(r"\s+", " ", s.decode("latin-1", errors="replace")).strip()


def audit(path, expected_author=None, forbid=()):
    p = Path(path)
    if not p.exists():
        raise ValueError(f"file not found: {path}")
    if not p.is_file():
        raise ValueError(f"not a file: {path}")
    try:
        data = p.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc.strerror}")
    if not data:
        raise ValueError(f"empty file: {path}")
    if not data.lstrip(b"\x00 \t\r\n")[:5] == b"%PDF-":
        raise ValueError(f"not a PDF (no %PDF- header): {path}")

    vm = VERSION_RE.search(data[:1024])
    info, xmp = extract_info(data), extract_xmp(data)
    objstm = len(OBJSTM_RE.findall(data))
    read = {
        "file": str(path),
        "size_bytes": len(data),
        "pdf_version": vm.group(1).decode() if vm else "unknown",
        "page_count": len(PAGE_OBJ_RE.findall(data)),
        "encrypted": bool(ENCRYPT_RE.search(data)),
        "info_dictionary": info,
        "xmp_metadata": xmp,
        "compressed_object_streams": objstm,
    }
    not_read = []
    if objstm:
        not_read.append(f"{objstm} compressed object stream(s) were not decompressed; "
                        "pages, metadata or markers inside them are not counted")
    if "Title" not in info and not xmp:
        not_read.append("no Info dictionary or XMP packet found in plain text")

    findings = []

    def add(rule, value, threshold, fix, severity="high"):
        findings.append({"rule": rule, "value": value, "threshold": threshold, "fix": fix, "severity": severity})

    if read["encrypted"]:
        add("encrypted", snippet(data, ENCRYPT_RE), "any /Encrypt entry",
            "Contents cannot be inspected: ask the sender for an unencrypted copy over a separate channel, "
            "or decrypt it yourself (qpdf --decrypt in.pdf out.pdf) and re-run this audit.")
    if JS_RE.search(data):
        add("javascript", snippet(data, JS_RE), "any /JS or /JavaScript key",
            "Do not open on a managed laptop. Inspect in a sandbox; for outbound files re-export from the "
            "source document (or as PDF/A, which forbids JavaScript).")
    if AA_RE.search(data):
        add("additional-actions", snippet(data, AA_RE), "any /AA key",
            "Remove event actions by re-exporting from source; inbound: review in a sandbox.")
    if LAUNCH_RE.search(data):
        add("launch-action", snippet(data, LAUNCH_RE), "any /Launch action",
            "Quarantine: /Launch starts external programs. Re-export outbound files from source.")
    if EMBEDDED_RE.search(data):
        add("embedded-files", snippet(data, EMBEDDED_RE), "any /EmbeddedFile(s) key",
            "Verify the attachment is expected; otherwise re-export from source without attachments.", "medium")
    if not re.search(rb"%%EOF\s*$", data[-64:]):
        add("truncated", "no %%EOF marker at end of file", "file must end with %%EOF",
            "Re-download or re-export the file; it may be cut off.", "medium")
    title = info.get("Title", "")
    if title and WORKING_TITLE_RE.search(title):
        add("working-title", f"Title = {title!r}", "Title contains draft/wip/internal/tbd/untitled (heuristic)",
            "Set the document title in the source app (Word: File > Info > Title) and re-export.", "medium")
    author = info.get("Author") or xmp.get("dc:creator", "")
    if expected_author is not None and author.strip().lower() != expected_author.strip().lower():
        add("author-mismatch", f"Author = {author!r}" if author else "Author missing", f"expected {expected_author!r}",
            f"Set the author to {expected_author!r} in the source document properties and re-export.", "medium")
    haystack = {**{f"Info/{k}": v for k, v in info.items()}, **{f"XMP/{k}": v for k, v in xmp.items()}}
    for term in forbid:
        for field, val in haystack.items():
            if term.lower() in val.lower():
                add("forbidden-term", f"{field} = {val!r} contains {term!r}", f"term {term!r} must not appear in metadata",
                    f"Remove {term!r} from the document properties at the source and re-export.", "high")
    return read, not_read, findings


def next_actions(findings):
    order = {"high": 0, "medium": 1}
    acts, seen = [], set()
    for f in sorted(findings, key=lambda f: order[f["severity"]]):
        if f["rule"] not in seen:
            seen.add(f["rule"])
            acts.append(f"{f['rule']}: {f['fix']}")
    return acts[:3]


def verdict_line(findings):
    return "PASS: no findings" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"


def render_text(read, not_read, findings):
    L = [f"Audit: {read['file']}", "",
         f"Read: PDF {read['pdf_version']}, {read['page_count']} page object(s), {read['size_bytes']} bytes, "
         f"{len(read['info_dictionary'])} Info field(s), {len(read['xmp_metadata'])} XMP field(s)"]
    for k, v in read["info_dictionary"].items():
        L.append(f"  {k:<13} {v}")
    for k, v in read["xmp_metadata"].items():
        L.append(f"  {k:<13} {v}")
    for n in not_read:
        L.append(f"Not read: {n}")
    L.append("")
    for i, f in enumerate(findings, 1):
        L += [f"{i}. [{f['severity']}] {f['rule']}: {f['value']}", f"   rule: {f['threshold']}", f"   fix:  {f['fix']}"]
    if findings:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(next_actions(findings), 1)]
        L.append("")
    L.append(verdict_line(findings))
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Audit a .pdf for metadata leaks, encryption, JavaScript and attachments (stdlib only).")
    ap.add_argument("pdf", nargs="?", help="Path to .pdf file")
    ap.add_argument("--input", dest="input", help="Path to .pdf file (alternative to positional)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--expected-author", help="flag when the Author metadata differs from this name")
    ap.add_argument("--forbid", action="append", default=[], metavar="TERM",
                    help="flag metadata containing TERM (e.g. a prior client name); repeatable")
    args = ap.parse_args()
    path = args.pdf or args.input
    fmt = "json" if args.json else args.format
    if not path:
        print("BLOCKED: no PDF given (pass a path)", file=sys.stderr)
        return 2
    try:
        read, not_read, findings = audit(path, args.expected_author, args.forbid)
    except ValueError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    if fmt == "json":
        print(json.dumps({"verdict": verdict_line(findings), "read": read, "not_read": not_read,
                          "findings": findings, "next_actions": next_actions(findings)}, indent=2))
    else:
        print(render_text(read, not_read, findings))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
