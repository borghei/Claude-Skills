#!/usr/bin/env python3
"""GDPR Compliance Checker.

Static scan of a codebase or a single file for privacy findings: hardcoded
personal data, special-category field names, secrets in source, personal data in
log statements, tracking code with no consent signal, indefinite retention and
incomplete deletion. Every finding quotes the line, names the GDPR article and
gives a concrete fix. There is no compliance score: a pattern scan cannot show
that a system is compliant, only that specific things need attention.

Usage:
    python3 gdpr_compliance_checker.py PATH [--format text|json] [--output FILE]

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing path, no
scannable files).
"""

import argparse
import ipaddress
import json
import os
import re
import sys
from pathlib import Path

SCANNABLE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".kt", ".go", ".rb", ".php",
    ".cs", ".swift", ".json", ".yaml", ".yml", ".xml", ".html", ".config",
    ".sql", ".csv", ".txt", ".ini", ".toml", ".properties", ".log",
}
SKIP_DIRS = {"node_modules", "vendor", ".git", "__pycache__", "dist", "build",
             ".venv", "venv"}
MAX_BYTES = 2_000_000

SEV_ORDER = {"critical": 0, "high": 1, "medium": 2}

PLACEHOLDER_EMAIL = re.compile(
    r"@(?:example\.(?:com|org|net)|test\.|localhost|domain\.|email\.com|your)|^(?:noreply|no-reply)@",
    re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
CARD_RE = re.compile(r"(?<![\d-])(?:\d{4}[- ]?){3}\d{4}(?![\d-])")
IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b")
PHONE_RE = re.compile(r"(?<![\w.])\+\d{1,3}[\s.-]?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?!\d)")
IP_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
IP_CONTEXT = re.compile(r"\b(?:ip|client|remote|addr|visitor|user_?ip)", re.I)
ID_CONTEXT = re.compile(r"personalausweis|ausweisnummer|id[_ -]?card[_ -]?(?:no|number)|passport[_ -]?(?:no|number)|reisepass", re.I)
ID_TOKEN = re.compile(r"\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{9}\b")

SPECIAL = {
    "health": r"diagnos\w*|medication|patient\w*|symptom\w*|disease|medical_\w+|health_\w+",
    "biometric": r"fingerprint\w*|facial_\w+|retina\w*|biometric\w*|voice_?print\w*",
    "religion/belief": r"religion|religious\w*|faith|denomination",
    "ethnicity/politics/union/sexuality": r"ethnic\w*|race|political_\w+|union_member\w*|sexual_orientation|trade_union",
    "genetic": r"genetic\w*|dna_\w+",
}
SPECIAL_RE = {k: re.compile(r"\b(?:%s)[\"']?\s*(?::|=(?!=)|\bVARCHAR|\bTEXT\b)" % v, re.I)
              for k, v in SPECIAL.items()}
DOB_RE = re.compile(r"\b(?:date_of_birth|birth_?date|birthday|dob|geburtsdatum|geburtstag)[\"']?\s*(?::|=(?!=))", re.I)

LOG_RE = re.compile(
    r"(?:\b\w*log\w*\s*\.\s*(?:info|debug|warn\w*|error|log)|\bconsole\s*\.\s*\w+|\bprint)\s*\(.*"
    r"\b(?:email|phone|address|ssn|birth\w*|first_?name|last_?name|full_?name|password|ip_?addr\w*)\b", re.I)
SECRET_RE = re.compile(
    r"\b\w*(?P<k>password|passwd|secret|api_?key|token|private_?key)\w*[\"']?\s*[=:]\s*[\"'](?P<v>[^\"'\s]{4,})[\"']", re.I)
SECRET_PLACEHOLDER = re.compile(r"^(?:\$\{.*|<.*>|%\(.*|\{\{.*|x{3,}|\*{3,}|changeme|your[_-].*|example.*|process\.env.*|os\.environ.*)$", re.I)
RETENTION_RE = re.compile(r"\b(?:retention\w*|expire\w*|ttl|lifetime)[\"']?\s*[=:]\s*(?:null|undefined|None|0|never|forever|\"never\"|'never')\b", re.I)
DELETE_RE = re.compile(r"(?:\b(?:TODO|FIXME)\b.*\b(?:delet|eras|purg)\w*|\b(?:delet|eras|purg)\w*.*\b(?:TODO|FIXME)\b)", re.I)
TRACKER_RE = re.compile(
    r"\b(?:gtag\s*\(|ga\s*\(\s*['\"]create|fbq\s*\(|_gaq|mixpanel\.\w+|analytics\.track|hotjar|hj\s*\(|"
    r"google-analytics\.com|googletagmanager\.com|connect\.facebook\.net|segment\.com/analytics)", re.I)
CONSENT_RE = re.compile(r"consent|cookiebot|onetrust|usercentrics|cmp\b|opt[_-]?in|gdpr", re.I)

CONFIG_CHECKS = [
    ("analytics.json", "anonymize_ip", "IP anonymization is not configured for analytics",
     "Art. 5(1)(c), Recital 30", 'Add "anonymize_ip": true to analytics.json'),
    ("cookie.config.js", "consent_required", "Cookie config does not require consent before non-essential cookies",
     "Art. 6(1)(a), ePrivacy Art. 5(3)", "Add consent_required: true to cookie.config.js"),
    ("cookies.json", "consent_required", "Cookie config does not require consent before non-essential cookies",
     "Art. 6(1)(a), ePrivacy Art. 5(3)", 'Add "consent_required": true to cookies.json'),
]


def luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def iban_ok(raw: str) -> bool:
    s = raw.replace(" ", "")
    if not 15 <= len(s) <= 34:
        return False
    rearranged = s[4:] + s[:4]
    num = "".join(str(int(c, 36)) for c in rearranged)
    return int(num) % 97 == 1


def mask(s: str) -> str:
    s = s.strip()
    return s[:4] + "*" * max(0, len(s) - 8) + s[-4:] if len(s) > 8 else "****"


ROOT = Path(".")


def rel(path) -> str:
    try:
        return str(Path(path).relative_to(ROOT))
    except ValueError:
        return str(path)


def finding(path, line, text, rule, article, severity, fix, quote=None):
    q = (quote if quote is not None else text).strip()
    return {"file": rel(path), "line": line, "rule": rule, "article": article,
            "severity": severity, "quote": q[:160], "fix": fix}


def scan_line(path, n, line, out):
    s = line.strip()
    if not s:
        return
    for m in EMAIL_RE.finditer(line):
        if not PLACEHOLDER_EMAIL.search(m.group(0)):
            out.append(finding(path, n, line, "hardcoded_email", "Art. 4(1), Art. 5(1)(c)", "medium",
                               "Remove the real address from source; use a fixture domain such as user@example.com or load it from the data store",
                               quote=line.replace(m.group(0), m.group(0)[0] + "***@" + m.group(0).split("@")[1])))
    for m in CARD_RE.finditer(line):
        digits = re.sub(r"\D", "", m.group(0))
        if luhn(digits):
            out.append(finding(path, n, line, "payment_card_number", "Art. 32(1), Art. 5(1)(f)", "high",
                               "Delete the card number from source and data files; store a processor token instead and keep PANs out of your systems",
                               quote=line.replace(m.group(0), mask(m.group(0)))))
    for m in IBAN_RE.finditer(line):
        if iban_ok(m.group(0)):
            out.append(finding(path, n, line, "iban", "Art. 4(1), Art. 32(1)", "high",
                               "Remove the IBAN from source; keep bank details in an access-controlled store and document them in the Art. 30 record",
                               quote=line.replace(m.group(0), mask(m.group(0)))))
    for m in PHONE_RE.finditer(line):
        out.append(finding(path, n, line, "hardcoded_phone", "Art. 4(1)", "medium",
                           "Remove the number from source; use a fixture number (e.g. +49 30 0000000) or load from the data store"))
    if IP_CONTEXT.search(line):
        for m in IP_RE.finditer(line):
            try:
                ip = ipaddress.ip_address(m.group(0))
            except ValueError:
                continue
            if ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_reserved or ip.is_link_local:
                continue
            out.append(finding(path, n, line, "public_ip_address", "Art. 4(1), Recital 30", "medium",
                               "IP addresses of individuals are personal data: truncate or hash before storing, and set a retention period"))
    if ID_CONTEXT.search(line):
        m = ID_TOKEN.search(line)
        if m:
            out.append(finding(path, n, line, "national_id_number", "Art. 4(1), Art. 87 / BDSG", "high",
                               "Remove the ID number from source; store only if legally required and encrypt at rest",
                               quote=line.replace(m.group(0), mask(m.group(0)))))
    for cat, rx in SPECIAL_RE.items():
        if rx.search(line):
            out.append(finding(path, n, line, "special_category_field:" + cat, "Art. 9(1)", "high",
                               "Document the Art. 9(2) condition (usually explicit consent, 9(2)(a)) in the Art. 30 record; run a DPIA if large scale (Art. 35(3)(b)); restrict access and encrypt this field"))
            break
    if DOB_RE.search(line):
        out.append(finding(path, n, line, "date_of_birth_field", "Art. 4(1), Art. 5(1)(c)", "medium",
                           "Confirm the birth date is necessary; if only an age check is needed, store a boolean over-18 flag instead"))
    if LOG_RE.search(line):
        out.append(finding(path, n, line, "personal_data_in_logs", "Art. 5(1)(c), Art. 5(1)(e)", "high",
                           "Log an opaque user ID instead of the personal value, or mask it before logging; set a log retention period"))
    m = SECRET_RE.search(line)
    if m and not SECRET_PLACEHOLDER.match(m.group("v")):
        out.append(finding(path, n, line, "hardcoded_secret", "Art. 32(1)", "critical",
                           "Move the secret to an environment variable or secret manager and rotate it, since it is in version control",
                           quote=line.replace(m.group("v"), "****")))
    if RETENTION_RE.search(line):
        out.append(finding(path, n, line, "indefinite_retention", "Art. 5(1)(e)", "medium",
                           "Set a finite retention period you can justify and name it in the Art. 30 record"))
    if DELETE_RE.search(line):
        out.append(finding(path, n, line, "incomplete_deletion", "Art. 17", "high",
                           "Implement the deletion path (primary store, replicas, backups, processors) so erasure requests can be met within one month (Art. 12(3))"))


def iter_files(root: Path):
    if root.is_file():
        yield root
        return
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for fn in fns:
            p = Path(dp) / fn
            if p.suffix.lower() in SCANNABLE_EXTENSIONS or fn.startswith(".env"):
                yield p


def analyze(root: Path) -> dict:
    global ROOT
    ROOT = root if root.is_dir() else root.parent
    findings, scanned, skipped = [], 0, []
    trackers, consent_seen = [], False
    for p in iter_files(root):
        try:
            if p.stat().st_size > MAX_BYTES:
                skipped.append({"file": rel(p), "reason": "larger than 2 MB"})
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            skipped.append({"file": rel(p), "reason": str(e)})
            continue
        scanned += 1
        if CONSENT_RE.search(text):
            consent_seen = True
        for n, line in enumerate(text.splitlines(), 1):
            scan_line(p, n, line, findings)
            if TRACKER_RE.search(line):
                trackers.append((p, n, line))
    if trackers and not consent_seen and root.is_dir():
        p, n, line = trackers[0]
        findings.append(finding(p, n, line, "tracking_without_consent", "Art. 6(1)(a), Art. 7, ePrivacy Art. 5(3)", "high",
                                "Load tracking scripts only after the visitor opts in via a consent banner/CMP; no file in the scan mentions consent. (%d tracker reference(s) found)" % len(trackers)))
    if root.is_dir():
        for name, needle, issue, art, fix in CONFIG_CHECKS:
            for cp in root.rglob(name):
                if any(part in SKIP_DIRS for part in cp.parts):
                    continue
                try:
                    content = cp.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if needle not in content.lower():
                    findings.append(finding(cp, 1, issue, "config_" + needle, art, "medium", fix, quote=issue))
    findings.sort(key=lambda f: (SEV_ORDER[f["severity"]], f["file"], f["line"]))
    counts = {k: sum(1 for f in findings if f["severity"] == k) for k in SEV_ORDER}
    actions, seen = [], set()
    for f in findings:
        if f["rule"] not in seen and len(actions) < 3:
            seen.add(f["rule"])
            actions.append("%s:%d [%s] %s" % (f["file"], f["line"], f["rule"], f["fix"]))
    return {
        "files_scanned": scanned,
        "files_skipped": skipped,
        "counts": counts,
        "verdict": ("FIX %d findings" % len(findings)) if findings else "PASS: no findings in %d files (a pattern scan cannot prove compliance)" % scanned,
        "findings": findings,
        "next_actions": actions,
        "note": "Heuristic static scan; it cannot see processing outside the code. Manual review by a DPO is still required.",
    }


def render_text(a: dict, limit: int = 40) -> str:
    out = ["GDPR COMPLIANCE SCAN", "Read %d files, skipped %d." % (a["files_scanned"], len(a["files_skipped"]))]
    for s in a["files_skipped"][:5]:
        out.append("  skipped %s (%s)" % (s["file"], s["reason"]))
    c = a["counts"]
    out.append("Findings: %d critical, %d high, %d medium" % (c["critical"], c["high"], c["medium"]))
    out.append("")
    for f in a["findings"][:limit]:
        out += ["[%s] %s  %s:%d" % (f["severity"].upper(), f["rule"], f["file"], f["line"]),
                "  rule: %s" % f["article"], "  found: %s" % f["quote"], "  fix: %s" % f["fix"], ""]
    if len(a["findings"]) > limit:
        out.append("... %d more findings (use --format json for all)\n" % (len(a["findings"]) - limit))
    if a["next_actions"]:
        out.append("Next actions:")
        out += ["  %d. %s" % (i, x) for i, x in enumerate(a["next_actions"], 1)]
        out.append("")
    out.append(a["note"])
    out.append(a["verdict"])
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Scan a project or file for GDPR privacy findings")
    ap.add_argument("path", nargs="?", help="project directory or single file")
    ap.add_argument("--input", "-i", dest="input", help="same as the positional path")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", "-o", help="write the report to this file")
    args = ap.parse_args(argv)
    target = args.input or args.path
    if not target:
        print("error: give a project directory or file to scan", file=sys.stderr)
        return 2
    root = Path(target)
    if not root.exists():
        print("error: path does not exist: %s" % target, file=sys.stderr)
        return 2
    a = analyze(root.resolve())
    if a["files_scanned"] == 0:
        print("error: no scannable files under %s (looked for %s)" % (target, ", ".join(sorted(SCANNABLE_EXTENSIONS)[:8]) + ", ..."), file=sys.stderr)
        return 2
    fmt = "json" if args.json else args.format
    text = json.dumps(a, indent=2) if fmt == "json" else render_text(a)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
        print("Report written to %s" % args.output)
        print(a["verdict"])
    else:
        print(text)
    return 1 if a["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
