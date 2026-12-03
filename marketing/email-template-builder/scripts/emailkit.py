"""Shared helpers for the email-template-builder tools (library, not a command).

Input loading, finding records, and the text/json report. Exit codes: 0 clean,
1 findings, 2 unusable input.
"""
import json
import re
import sys
from pathlib import Path

TAG_RE = re.compile(r"<\s*(html|head|body|table|div|p|a|img|td|tr|span|h[1-6]|mjml|mj-\w+)\b", re.I)


def die(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def load_html(path):
    """Read one HTML file or '-' for stdin; exit 2 when it is not usable HTML."""
    try:
        raw = sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()
    except OSError as exc:
        die(f"cannot read {path}: {exc.strerror or exc}")
    try:
        html = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        die(f"{path} is not UTF-8 text")
    if not html.strip():
        die(f"{path} is empty")
    if not TAG_RE.search(html):
        die(f"{path} contains no HTML tags (found plain text); pass a rendered email template")
    return html


def visible_text(html):
    """Text a reader sees: head, style, script and comments removed."""
    t = re.sub(r"<!--.*?-->|<(style|script|head)\b.*?</\1>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def snippet(text, n=90):
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[: n - 3] + "..."


def finding(rule, quote, threshold, fix, source="heuristic", severity="warn"):
    return {"rule": rule, "severity": severity, "quote": quote,
            "threshold": threshold, "source": source, "fix": fix}


def report(tool, read, findings, fmt, extra=None):
    """Print the verdict and findings; return the exit code."""
    order = {"error": 0, "warn": 1}
    findings = sorted(findings, key=lambda f: order.get(f["severity"], 2))
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    nexts = [f["fix"] for f in findings[:3]]
    if fmt == "json":
        print(json.dumps({"tool": tool, "verdict": verdict, "read": read, "findings": findings,
                          "next_actions": nexts, **(extra or {})}, indent=2))
    else:
        print(f"{tool}: {verdict}")
        print("Read: " + "; ".join(f"{k}={v}" for k, v in read.items()))
        for i, f in enumerate(findings, 1):
            print(f"\n{i}. [{f['severity']}] {f['rule']}")
            print(f"   found: {f['quote']}")
            src = "" if f["source"] == "heuristic" and "heuristic" in f["threshold"] else f" ({f['source']})"
            print(f"   limit: {f['threshold']}{src}")
            print(f"   fix:   {f['fix']}")
        if nexts:
            print("\nNext actions (highest impact first):")
            for i, n in enumerate(nexts, 1):
                print(f"  {i}. {n}")
        print(f"\n{verdict}")
    return 1 if findings else 0


def add_common(ap, positional_help="HTML email template ('-' reads stdin)"):
    ap.add_argument("file", nargs="?", help=positional_help)
    ap.add_argument("--input", dest="input", help="same as the positional file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_output", help="alias for --format json")


def fmt_of(args):
    return "json" if args.json_output else args.format
