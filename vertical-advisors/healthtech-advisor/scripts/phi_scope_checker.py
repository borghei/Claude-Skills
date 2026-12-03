#!/usr/bin/env python3
"""PHI Scope Checker: read a product description and report what it says (and does not
say) about PHI, the HIPAA role and the safeguards, quoting the sentences it relied on.

Keyword scan of YOUR text, not legal advice. Exit codes: 0 scope is stated and covered,
1 open scope findings, 2 unusable input (missing, unreadable, empty, too short).
"""

import argparse
import json
import re
import sys
from pathlib import Path

MIN_WORDS = 15

# Direct identifiers (HIPAA Safe Harbor list, 45 CFR 164.514(b)(2), subset).
IDENTIFIERS = [
    r"patient names?", r"patient identifiers?", r"\bMRN\b", r"medical record numbers?",
    r"\bSSN\b", r"social security", r"dates? of birth", r"\bDOB\b",
    r"(?:home )?address(?:es)? of patients?", r"patients?(?:'s|') (?:home )?address(?:es)?",
    r"(?:email|phone number)s? (?:of|for) patients?", r"patients?(?:'s|') (?:email|phone)s?",
    r"health plan (?:beneficiary|member) (?:numbers?|ids?)", r"member ids?",
    r"device identifiers?", r"\bIP address(?:es)?\b", r"full[- ]face photo(?:graph)?s?",
]
# Health context that is specific enough to mean health information.
HEALTH = [
    r"diagnos(?:is|es)", r"ICD[- ]?1[01]", r"\bCPT\b", r"\bHCPCS\b", r"SNOMED",
    r"medications?", r"prescriptions?", r"lab results?", r"blood tests?", r"imaging",
    r"x[- ]?rays?", r"\bMRI\b", r"CT scans?", r"biops(?:y|ies)", r"symptoms?",
    r"treatment plans?", r"clinical notes?", r"medical records?", r"health records?",
    r"\bEHR\b", r"\bEMR\b", r"electronic (?:health|medical) records?", r"\bHL7\b",
    r"\bFHIR\b", r"claims data", r"insurance claims", r"remote patient monitoring",
    r"\bRPM\b", r"vitals?", r"blood pressure", r"glucose readings?", r"prior authorization",
]
COVERED_ENTITY = [
    r"\bwe (?:are|operate as) (?:a|an) (?:health ?care provider|covered entity|health plan|clearinghouse)\b",
    r"\bwe (?:provide|deliver) (?:medical|clinical|health ?care) (?:services|care)\b",
    r"\bour (?:physicians|doctors|clinicians|nurses)\b",
    r"\b(?:our|we run) (?:a |an )?(?:clinic|hospital|medical practice|health system)\b",
    r"\bwe bill (?:medicare|medicaid|insurance|payors?|insurers?)\b",
]
BUSINESS_ASSOCIATE = [
    r"\bon behalf of (?:our )?(?:hospitals?|clinics?|providers?|payors?|health (?:systems?|plans?)|covered entit(?:y|ies)|customers?|clients?)\b",
    r"\b(?:sell|provide (?:software|services)) to (?:hospitals|clinics|providers|payors|health (?:systems|plans)|covered entities)\b",
    r"\bour (?:customers|clients) are (?:hospitals|clinics|providers|payors|health (?:systems|plans)|covered entities)\b",
    r"\bintegrat\w+ with (?:the )?(?:EHR|Epic|Cerner|athena\w*)\b",
    r"\bbusiness associate\b",
]
CONSUMER = [
    r"\bdirect[- ]to[- ]consumer\b", r"\bD2C\b", r"\bconsumers? (?:wellness|fitness)\b",
    r"\bpersonal (?:health|wellness|fitness)\b", r"\bnot a (?:medical|clinical) (?:product|service)\b",
    r"\bindividuals? (?:track|log|enter)\b", r"\bconsumer app\b",
]
SAFEGUARDS = [
    ("baa", r"\b(?:BAAs?|business associate agreements?)\b",
     "No BAA is mentioned. A business associate needs a signed BAA with every covered entity customer and with every subcontractor that touches PHI (45 CFR 164.504(e), 164.308(b)).",
     "Add: 'We sign a BAA with each customer before receiving PHI, and with each subcontractor (cloud host, support tooling) that can access it.'"),
    ("encryption", r"\bencrypt\w*",
     "No encryption is mentioned. Encryption is an addressable Security Rule specification (45 CFR 164.312(a)(2)(iv), 164.312(e)(2)(ii)); an unstated choice is hard to defend.",
     "Add: 'PHI is encrypted in transit (TLS 1.2 or higher) and at rest (AES-256, keys in a managed KMS).'"),
    ("audit", r"\baudit (?:logs?|trails?|logging)\b|\baccess logs?\b|\blogs? (?:all )?(?:PHI )?access\b",
     "No audit logging of PHI access is mentioned (audit controls are required: 45 CFR 164.312(b)).",
     "Add: 'Every read and write of PHI is logged with user, time and record, and logs are kept for six years.'"),
    ("access", r"\brole[- ]based\b|\bRBAC\b|\bleast privilege\b|\baccess controls?\b|\bMFA\b|\bmulti[- ]factor\b",
     "No access control is mentioned (unique user identification and access control are required: 45 CFR 164.312(a)).",
     "Add: 'Access is role-based with least privilege and MFA for every workforce account.'"),
    ("breach", r"\bbreach(?:es)?\b|\bincident response\b",
     "No breach process is mentioned. A business associate must notify the covered entity without unreasonable delay and within 60 days of discovery (45 CFR 164.410).",
     "Add: 'We notify affected customers of a suspected breach within the contractual window, and no later than 60 days after discovery.'"),
]


def sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p.strip()]


def first_hit(sents, patterns):
    """Return (matched text, sentence) for the first sentence matching any pattern."""
    for s in sents:
        for p in patterns:
            m = re.search(p, s, re.IGNORECASE)
            if m:
                return m.group(0), s
    return None


def all_hits(sents, patterns, limit=4):
    seen, out = set(), []
    for s in sents:
        for p in patterns:
            for m in re.finditer(p, s, re.IGNORECASE):
                k = m.group(0).lower()
                if k not in seen:
                    seen.add(k)
                    out.append(m.group(0))
    return out[:limit]


def quote(s, n=160):
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 3] + "..."


def analyse(text):
    sents = sentences(text)
    ident = all_hits(sents, IDENTIFIERS)
    health = all_hits(sents, HEALTH)
    ce = first_hit(sents, COVERED_ENTITY)
    ba = first_hit(sents, BUSINESS_ASSOCIATE)
    cons = first_hit(sents, CONSUMER)
    deid = first_hit(sents, [r"de-?identif\w+", r"anonymi[sz]\w+"])

    roles = []
    if ce:
        roles.append("Covered Entity")
    if ba:
        roles.append("Business Associate")
    if cons and not (ce or ba):
        roles.append("Consumer wellness (outside HIPAA unless a covered entity is involved)")

    if health and ident:
        phi = "likely"
    elif health:
        phi = "possible"
    else:
        phi = "none-found"

    findings, notes = [], []

    def add(rule, quoted, problem, fix):
        findings.append({"rule": rule, "quote": quoted, "problem": problem, "fix": fix})

    if phi == "none-found" and not roles:
        add("scope-not-described", "(no health or role wording found)",
            "The text names no health data and no HIPAA role, so scope cannot be judged from it.",
            "Write 3 sentences: what data the product collects, whose it is (patients, members, consumers), and who sends it to you (a hospital, a payor, the person themselves).")
    else:
        if not roles:
            q = health and first_hit(sents, HEALTH)
            add("role-unclear", quote(q[1]) if q else "",
                "Health data is described but not who it comes from, so Covered Entity vs Business Associate vs consumer cannot be decided (the status turns on the relationship, 45 CFR 160.103).",
                "Add one sentence of the form 'We receive <data> from <hospitals / payors / the user directly> to <purpose>.'")
        if ce and ba:
            add("dual-role", quote(ce[1]) + " || " + quote(ba[1]),
                "Text signals both Covered Entity and Business Associate; each data flow needs one answer.",
                "List each flow and label it: 'Flow A: we act as CE (own patients)', 'Flow B: we act as BA (data from customer X)'.")
        if cons and (ce or ba):
            add("consumer-vs-provider", quote(cons[1]) + " || " + quote((ce or ba)[1]),
                "Consumer-wellness wording sits next to provider/customer wording; the 'outside HIPAA' position fails once a covered entity sends or receives the data.",
                "State per flow whether a covered entity is involved; remove the 'not a medical product' claim for flows that are.")
        if phi == "possible":
            q = first_hit(sents, HEALTH)
            add("identifiability-unstated", quote(q[1]),
                "Health data is mentioned (" + ", ".join(health) + ") but the text never says whether it is tied to an identifiable person.",
                "Say 'records are linked to patient name / MRN / account' or 'records are de-identified under the Safe Harbor method (45 CFR 164.514(b)(2))'.")
        if deid:
            if not re.search(r"safe harbor|expert determination|164\.514", text, re.IGNORECASE):
                add("deidentification-unproven", quote(deid[1]),
                    "'De-identified' is claimed without a method; only Safe Harbor or Expert Determination (45 CFR 164.514(b)) removes data from HIPAA.",
                    "Name the method: 'De-identified using Safe Harbor (all 18 identifier types removed)' or 'per an Expert Determination dated <date>'.")
        in_scope = phi == "likely" or (phi == "possible" and (ba or ce))
        if in_scope and (ba or ce):
            for key, pat, problem, fix in SAFEGUARDS:
                if key == "baa" and not ba:
                    continue
                if not re.search(pat, text, re.IGNORECASE):
                    q = first_hit(sents, HEALTH)
                    add("missing-" + key, quote(q[1]) if q else "", problem, fix)
        elif in_scope and not (ba or ce):
            pass  # already reported role-unclear
        if cons and not (ce or ba) and phi != "none-found":
            notes.append("Consumer health data can still fall under state laws (Washington My Health My Data Act, California CMIA, Nevada SB 370) and FTC Health Breach Notification Rule even outside HIPAA.")

    order = {"role-unclear": 0, "scope-not-described": 0, "dual-role": 1, "consumer-vs-provider": 1,
             "missing-baa": 2, "identifiability-unstated": 2, "deidentification-unproven": 2}
    ranked = sorted(findings, key=lambda f: order.get(f["rule"], 3))
    actions = [f["fix"] for f in ranked[:3]]

    if not findings:
        verdict = "PASS: scope stated (" + ", ".join(roles) + "), safeguards named"
    else:
        verdict = "FIX %d scope issue%s" % (len(findings), "" if len(findings) == 1 else "s")

    return {
        "verdict": verdict,
        "words_read": len(text.split()),
        "sentences_read": len(sents),
        "likely_roles": roles or ["undetermined"],
        "phi_status": phi,
        "identifiers_found": ident,
        "health_terms_found": health,
        "findings": findings,
        "notes": notes,
        "next_actions": actions,
        "scope_statement": scope_statement(roles, phi, ident, health, findings),
        "disclaimer": "Keyword scan of the supplied text only. Not legal advice; confirm with HIPAA-specialist counsel.",
    }


def scope_statement(roles, phi, ident, health, findings):
    open_items = "; ".join(sorted({f["rule"] for f in findings})) or "none"
    return "\n".join([
        "## HIPAA scope statement (draft)",
        "",
        "- Role: " + (", ".join(roles) or "undetermined"),
        "- PHI handled: " + {"likely": "yes (health terms + identifiers)", "possible": "possible (health terms, identifiability not stated)",
                              "none-found": "none found in the text"}[phi],
        "- Identifiers named: " + (", ".join(ident) or "none"),
        "- Health data named: " + (", ".join(health) or "none"),
        "- Open items: " + open_items,
        "- Counsel confirmation: pending",
    ])


def render_text(r):
    L = ["HIPAA / PHI scope scan (read %d words, %d sentences)" % (r["words_read"], r["sentences_read"]), ""]
    L.append("Role: " + ", ".join(r["likely_roles"]))
    L.append("PHI: " + r["phi_status"])
    if r["identifiers_found"]:
        L.append("Identifiers: " + ", ".join(r["identifiers_found"]))
    if r["health_terms_found"]:
        L.append("Health terms: " + ", ".join(r["health_terms_found"]))
    L.append("")
    for i, f in enumerate(r["findings"], 1):
        L += ["%d. [%s] %s" % (i, f["rule"], f["problem"]), "   Quote: " + (f["quote"] or "(none)"), "   Fix: " + f["fix"], ""]
    for n in r["notes"]:
        L.append("Note: " + n)
    if r["next_actions"]:
        L += ["", "Next actions:"] + ["  %d. %s" % (i, a) for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["scope_statement"], "", r["disclaimer"], "", r["verdict"]]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Scan a healthtech product description for HIPAA / PHI scope.")
    ap.add_argument("description", help="Path to a text file describing the product ('-' reads stdin)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.error = lambda msg: (print("BLOCKED: %s (usage: phi_scope_checker.py DESCRIPTION_FILE|-)" % msg.splitlines()[0], file=sys.stderr), sys.exit(2))
    args = ap.parse_args()

    try:
        if args.description == "-":
            text = sys.stdin.read()
        else:
            text = Path(args.description).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print("BLOCKED: cannot read %s as UTF-8 text (%s)" % (args.description, type(exc).__name__), file=sys.stderr)
        return 2
    if len(text.split()) < MIN_WORDS:
        print("BLOCKED: need at least %d words describing the product and its data; got %d" % (MIN_WORDS, len(text.split())), file=sys.stderr)
        return 2

    r = analyse(text)
    print(json.dumps(r, indent=2) if (args.json or args.format == "json") else render_text(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
