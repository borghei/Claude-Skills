#!/usr/bin/env python3
"""Contract Clause Checker.

Check a contract (JSON: {"metadata": {...}, "clauses": {name: text}}) against the clause
list for an engagement type and jurisdiction. The clause lists are an internal checklist
(heuristic), not legal advice.

Exit codes: 0 every required clause present and filled, 1 findings, 2 unusable input.
"""
import argparse
import json
import re
import sys

REQUIRED = {
    "fixed-price": ["parties", "scope_of_work", "acceptance_criteria", "payment_terms", "ip_assignment",
                    "pre_existing_ip", "confidentiality", "liability_cap", "termination", "change_order",
                    "governing_law", "force_majeure", "warranties"],
    "hourly": ["parties", "scope_of_work", "rate_schedule", "time_tracking", "payment_terms", "ip_assignment",
               "confidentiality", "liability_cap", "termination", "governing_law"],
    "retainer": ["parties", "services_description", "retainer_amount", "hours_included", "payment_terms", "sla",
                 "ip_assignment", "confidentiality", "termination", "governing_law"],
    "nda": ["parties", "definition", "obligations", "exceptions", "term", "return_destruction", "governing_law"],
    "msa": ["parties", "master_terms", "sow_framework", "payment_terms", "ip_assignment", "confidentiality",
            "liability_cap", "termination", "governing_law", "amendments"],
}

# clause -> (label, fix: model wording to paste, to be adapted by the user)
CLAUSES = {
    "parties": ("Parties and legal names", "This Agreement is between [CLIENT LEGAL NAME], [address] (\"Client\") and [PROVIDER LEGAL NAME], [address] (\"Provider\")."),
    "scope_of_work": ("Scope of work / deliverables", "Provider will deliver: (1) [deliverable] by [date]; (2) [deliverable] by [date]. Anything not listed is out of scope."),
    "services_description": ("Services description", "Provider will perform the following services each month: [list]. Requests outside this list need a written change."),
    "deliverables": ("Deliverables", "List each deliverable with a date and an acceptance test."),
    "acceptance_criteria": ("Acceptance criteria with sign-off", "Client has 10 business days after delivery to accept in writing or list defects; silence counts as acceptance."),
    "payment_terms": ("Payment terms and schedule", "50% on signing, 25% at beta, 25% on acceptance; invoices are due net 30."),
    "rate_schedule": ("Rate schedule and invoicing", "Provider bills [rate] per hour, invoiced monthly in arrears."),
    "time_tracking": ("Time tracking", "Provider records time in [tool] and shares the log with each invoice."),
    "retainer_amount": ("Monthly retainer amount", "Client pays [amount] per month, invoiced on the 1st, in advance."),
    "hours_included": ("Hours included and overflow rate", "The retainer covers [N] hours per month; extra hours are billed at [rate] per hour with prior approval."),
    "sla": ("Response-time SLAs", "Provider responds to urgent requests within [4] business hours and normal requests within [24] business hours."),
    "ip_assignment": ("Intellectual property assignment", "On full payment Provider assigns to Client all rights in the deliverables, excluding Provider's pre-existing IP."),
    "pre_existing_ip": ("Pre-existing IP carve-out", "Provider keeps its pre-existing tools and libraries and grants Client a perpetual, royalty-free licence to use them as embedded in the deliverables."),
    "confidentiality": ("Confidentiality", "Each party keeps the other's confidential information secret for [3] years after termination."),
    "liability_cap": ("Liability limitation", "Each party's total liability is capped at the fees paid under this Agreement; neither is liable for indirect or consequential loss."),
    "termination": ("Termination", "Either party may terminate for uncured material breach after 14 days' notice; Client may terminate for convenience on 30 days' notice and pays for work done."),
    "change_order": ("Change order process", "Changes to scope need a written change order stating the price and date impact, signed by both parties."),
    "governing_law": ("Governing law and disputes", "This Agreement is governed by the laws of [jurisdiction]; disputes go to [court or arbitration forum and venue]."),
    "force_majeure": ("Force majeure", "Neither party is liable for delay caused by events beyond its reasonable control; either may terminate if the event lasts over 30 days."),
    "warranties": ("Warranties and representations", "Provider warrants the work will materially conform to the specification for [90] days after acceptance."),
    "definition": ("Definition of confidential information", "\"Confidential Information\" means non-public information disclosed by either party, in any form, that is marked or reasonably understood to be confidential."),
    "obligations": ("Obligations of the receiving party", "The recipient uses the information only for [purpose] and protects it with at least reasonable care."),
    "exceptions": ("Exceptions to confidentiality", "Excluded: information that is public, already known, independently developed, received from a third party, or required by law to be disclosed."),
    "term": ("Term and duration", "Obligations run for [3] years from the date of disclosure."),
    "return_destruction": ("Return or destruction of materials", "On request or termination the recipient returns or destroys all materials within 30 days and certifies it in writing."),
    "master_terms": ("Master terms and conditions", "State the terms that apply to every SOW."),
    "sow_framework": ("SOW attachment framework", "Each SOW is signed by both parties, refers to this MSA, and the MSA prevails on conflict."),
    "amendments": ("Amendment process", "Amendments are valid only in writing signed by both parties."),
    "dpa": ("Data Processing Addendum (GDPR Art. 28)", "Attach a DPA naming controller, processor, data categories, sub-processors, 72-hour breach notice and deletion on termination."),
    "right_to_withdraw": ("Right to withdraw (14 days, B2C only)", "Add the statutory withdrawal notice for consumer distance contracts."),
    "ip_deed": ("Separate IP assignment deed", "Sign a separate written IP assignment deed alongside the contract."),
    "nutzungsrechte": ("Explicit Nutzungsrechte transfer", "Provider grants Client the exclusive, unlimited-in-time, worldwide right to use, edit and distribute the deliverables (Nutzungsrechte) for all uses."),
    "schriftformklausel": ("Schriftformklausel", "Changes to this Agreement, including this clause, require written form."),
    "kuendigungsfristen": ("Statutory notice periods", "State notice periods that are not below the statutory minimum."),
    "moral_rights": ("Moral-rights acknowledgment", "The parties acknowledge that authors' moral rights (Urheberpersoenlichkeitsrecht) cannot be transferred."),
    "uk_gdpr": ("UK GDPR data-processing terms", "Attach UK GDPR processing terms or the ICO addendum."),
    "cdpa": ("CDPA 1988 IP provisions", "Provider assigns copyright in writing under the Copyright, Designs and Patents Act 1988."),
    "work_for_hire": ("Work-for-hire declaration", "Where legally permitted the deliverables are works made for hire; otherwise Provider assigns all rights."),
    "esign_compliance": ("ESIGN / UETA e-signature clause", "The parties agree electronic signatures are binding under ESIGN and UETA."),
}

EXTRAS = {
    "eu": [("dpa", "personal_data"), ("right_to_withdraw", "b2c"), ("ip_deed", "always")],
    "dach": [("dpa", "personal_data"), ("nutzungsrechte", "always"), ("schriftformklausel", "always"),
             ("kuendigungsfristen", "always"), ("moral_rights", "always")],
    "uk": [("uk_gdpr", "personal_data"), ("cdpa", "always")],
    "us-delaware": [("work_for_hire", "always"), ("esign_compliance", "always")],
}

EMPTY_WORDS = {"", "tbd", "todo", "n/a", "na", "none", "null", "-", "xxx", "..."}
PLACEHOLDER = re.compile(r"\[[^\]]+\]")


class OneLineParser(argparse.ArgumentParser):
    def error(self, message):
        print("ERROR: %s" % message, file=sys.stderr)
        sys.exit(2)


class InputError(Exception):
    pass


def clause_text(value):
    if value is None:
        return ""
    return value.strip() if isinstance(value, str) else None


def check(data, jurisdiction, ctype):
    if not isinstance(data, dict) or not isinstance(data.get("clauses"), dict) or not data["clauses"]:
        raise InputError('expected JSON like {"metadata": {...}, "clauses": {"parties": "..."}} with at least one clause')
    clauses = data["clauses"]
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    known = set(CLAUSES)
    recognised = [k for k in clauses if k in known]
    if not recognised:
        raise InputError("none of the clause names are recognised (e.g. parties, payment_terms, liability_cap): %s"
                         % ", ".join(list(clauses)[:5]))
    unknown = [k for k in clauses if k not in known]
    assumptions = []
    wanted = [(c, "base") for c in REQUIRED[ctype]]
    for c, cond in EXTRAS.get(jurisdiction, []):
        if cond == "personal_data":
            if "personal_data" not in meta:
                assumptions.append("metadata.personal_data not set: assumed false, so %s was not required. Set it to true if you process personal data." % c)
                continue
            if not meta["personal_data"]:
                continue
        if cond == "b2c":
            if "b2c" not in meta:
                assumptions.append("metadata.b2c not set: assumed false, so %s was not required." % c)
                continue
            if not meta["b2c"]:
                continue
        wanted.append((c, "jurisdiction:" + jurisdiction))
    findings = []
    present = 0
    for c, src in wanted:
        label, fix = CLAUSES[c]
        raw = clauses.get(c)
        text = clause_text(raw)
        if c not in clauses:
            findings.append({"clause": c, "label": label, "issue": "missing", "quote": None, "source": src,
                             "rule": "required for %s / %s (internal checklist)" % (ctype, jurisdiction), "fix": fix})
        elif text is None:
            findings.append({"clause": c, "label": label, "issue": "invalid", "quote": str(raw)[:100], "source": src,
                             "rule": "clause value is %s, not text" % type(raw).__name__, "fix": fix})
        elif text.lower() in EMPTY_WORDS:
            findings.append({"clause": c, "label": label, "issue": "empty", "quote": text, "source": src,
                             "rule": "clause present but has no content", "fix": fix})
        elif PLACEHOLDER.search(text):
            findings.append({"clause": c, "label": label, "issue": "placeholder", "quote": text[:100], "source": src,
                             "rule": "unfilled [BRACKETED] placeholder",
                             "fix": "Replace %s with the agreed value before sending." % PLACEHOLDER.search(text).group(0)})
        else:
            present += 1
    # placeholders in clauses outside the required list
    wanted_names = {c for c, _ in wanted}
    for k, v in clauses.items():
        t = clause_text(v) or ""
        if k in known and k not in wanted_names and PLACEHOLDER.search(t):
            findings.append({"clause": k, "label": CLAUSES[k][0], "issue": "placeholder", "quote": t[:100],
                             "source": "extra", "rule": "unfilled [BRACKETED] placeholder",
                             "fix": "Replace %s with the agreed value before sending." % PLACEHOLDER.search(t).group(0)})
    return {"contract_type": ctype, "jurisdiction": jurisdiction,
            "read": {"clauses_in_file": len(clauses), "recognised": len(recognised), "ignored_unknown": unknown},
            "required": len(wanted), "complete": present, "findings": findings, "assumptions": assumptions,
            "next_actions": _next(findings),
            "verdict": "PASS" if not findings else "FIX %d issue%s" % (len(findings), "" if len(findings) == 1 else "s")}


def _next(findings):
    acts = []
    ph = [f for f in findings if f["issue"] == "placeholder"]
    miss = [f for f in findings if f["issue"] != "placeholder"]
    if ph:
        acts.append("Fill the %d placeholder(s): %s." % (len(ph), ", ".join(f["clause"] for f in ph)))
    if miss:
        acts.append("Add the %d missing/empty clause(s): %s." % (len(miss), ", ".join(f["clause"] for f in miss[:6])))
    return acts[:3]


def text_out(r):
    L = ["Contract clause check: %s / %s" % (r["contract_type"], r["jurisdiction"]),
         "Read: %d clauses (%d recognised); ignored unknown names: %s" % (
             r["read"]["clauses_in_file"], r["read"]["recognised"], ", ".join(r["read"]["ignored_unknown"]) or "none"),
         "Complete: %d of %d required clauses" % (r["complete"], r["required"]), ""]
    for f in r["findings"]:
        L.append("[%s] %s (%s): %s" % (f["issue"].upper(), f["clause"], f["label"], f["rule"]))
        if f["quote"]:
            L.append('  Found: "%s"' % f["quote"])
        L.append("  Fix: %s" % f["fix"])
    for a in r["assumptions"]:
        L.append("Note: " + a)
    if r["next_actions"]:
        L.append("\nNext actions:")
        L += ["  %d. %s" % (i, a) for i, a in enumerate(r["next_actions"], 1)]
    L.append("\n" + r["verdict"])
    return "\n".join(L)


def main(argv=None):
    p = OneLineParser(description="Check a contract JSON against the required clauses for a type and jurisdiction.")
    p.add_argument("input_file", nargs="?", help="JSON file with 'clauses' and optional 'metadata' (or use --input)")
    p.add_argument("--input", dest="input_opt", help="same as the positional file")
    p.add_argument("--jurisdiction", choices=sorted(EXTRAS), default="us-delaware")
    p.add_argument("--type", choices=sorted(REQUIRED), default="fixed-price")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    path = a.input_opt or a.input_file
    fmt = "json" if a.json else a.format
    try:
        if not path:
            raise InputError("no input file given")
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except OSError as e:
            raise InputError("cannot read %s: %s" % (path, e.strerror))
        except ValueError as e:
            raise InputError("invalid JSON in %s: %s" % (path, e))
        r = check(data, a.jurisdiction, a.type)
    except InputError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if fmt == "json" else text_out(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
