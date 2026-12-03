#!/usr/bin/env python3
"""Shared helpers for the NDA triage tools (library module, not a command)."""

import os
import re
import sys

MIN_WORDS = 40

CARVEOUT_FIXES = {
    "public_knowledge": 'Add: "Confidential Information excludes information that is or becomes publicly available through no fault of the Receiving Party."',
    "prior_possession": 'Add: "Confidential Information excludes information the Receiving Party already knew, as shown by written records, before disclosure."',
    "independent_development": 'Add: "Confidential Information excludes information the Receiving Party independently develops without use of or reference to the Confidential Information."',
    "third_party_receipt": 'Add: "Confidential Information excludes information the Receiving Party rightfully receives from a third party that owes no duty of confidence."',
    "legal_compulsion": 'Add: "The Receiving Party may disclose Confidential Information where required by law or court order, after giving prompt notice to the Disclosing Party where lawful."',
}

_NEG = re.compile(r"\b(?:no|without|neither|nor|not\s+contain|not\s+include|excludes?|free\s+of)\s+(?:\w+[\s,-]+){0,3}$")


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def read_nda(path):
    """Read an NDA; exit 2 on missing, empty or non-NDA input."""
    if not os.path.isfile(path):
        fail(f"file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except UnicodeDecodeError:
        with open(path, "r", encoding="latin-1") as f:
            text = f.read()
    words = len(text.split())
    if words == 0:
        fail(f"{path} is empty")
    if words < MIN_WORDS:
        fail(f"{path} has only {words} word{'' if words == 1 else 's'}; need at least {MIN_WORDS} to screen an NDA")
    if "confidential" not in text.lower():
        fail(f"{path} never uses the word 'confidential'; it does not look like an NDA")
    if len({w.lower().strip(".,;:()\"'") for w in text.split()}) < 15:
        fail(f"{path} repeats too few distinct words to be an NDA")
    return text


def search(patterns, text_lower, text, skip_negated=False):
    """Return (matched, quote) for the first pattern hit; optionally skip negated mentions."""
    for pattern in patterns:
        for m in re.finditer(pattern, text_lower):
            if skip_negated and _NEG.search(text_lower[max(0, m.start() - 40):m.start()]):
                continue
            s, e = max(0, m.start() - 50), min(len(text), m.end() + 50)
            return True, " ".join(text[s:e].split())[:200]
    return False, ""


def write_output(output, path):
    if not path:
        print(output)
        return
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(output)
        print(f"Output written to {path}")
    except OSError as e:
        fail(f"cannot write {path}: {e}")
