#!/usr/bin/env python3
"""Cognitive bias checker: finds biases the copy leans on and flags the risky ones.

Flags framings a reader cannot verify (reference prices, scarcity, fear framing) and
shows what to write instead. Biases that are simply not used are listed, not penalised.

Usage:
    python3 cognitive_bias_checker.py page.html
    python3 cognitive_bias_checker.py page.txt --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing/unreadable/under 15 words).
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from psy_common import DATE_RE, add_format_args, emit, finding, load_copy, render_findings, scan  # noqa: E402

I = re.IGNORECASE
BIASES = {
    "anchoring": [re.compile(r"\b(was|originally|usually|compare at|valued at|worth)\s+\$\d[\d,.]*", I)],
    "loss_aversion": [re.compile(r"\b(don't miss|miss out|stop (losing|wasting|missing)|cost of inaction|fall(ing)? behind|left behind|what you'll lose)\b", I)],
    "social_proof": [re.compile(r"\b\d[\d,]*\+?\s+(?:\w+\s+){0,2}(teams|companies|customers|users|businesses|people)\b", I), re.compile(r"\b(most popular|best.?seller|top rated)\b", I)],
    "decoy_effect": [re.compile(r"\$\d[\d,.]*[^$]{0,80}\$\d[\d,.]*[^$]{0,80}\$\d[\d,.]*")],
    "endowment_effect": [re.compile(r"\b(your (dashboard|workspace|account|data)|keep your|save your)\b", I)],
    "framing_effect": [re.compile(r"\b(save|saving)\s+\$?\d[\d,.]*%?", I), re.compile(r"\b\d+%\s*(off|discount|cheaper)\b", I), re.compile(r"\$\d[\d.]*\s*/\s*day\b", I)],
    "zeigarnik_effect": [re.compile(r"\b(step \d+ of \d+|\d+%\s+(complete|done)|almost (done|there)|one step (left|away))\b", I)],
    "scarcity_bias": [re.compile(r"\b(limited|only \d+|last chance|expires|deadline|few (left|remaining|available))\b", I), re.compile(r"\b\d+\s+(spots|seats|slots)\s+(left|remaining)\b", I)],
    "default_effect": [re.compile(r"\b(pre-?selected|recommended|annual (billing|plan))\b", I)],
    "charm_pricing": [re.compile(r"\$\d+\.(99|95|97)\b"), re.compile(r"\$\d*9(?![\d.])")],
}
APPLY = {
    "anchoring": "Show the higher reference price first, with when it applied: 'Was $99 until 1 Jan 2027, now $79'.",
    "loss_aversion": "Name the concrete loss: 'Manual reporting costs your team ~6 hours a week'.",
    "social_proof": "Add a dated customer count or a named quote.",
    "decoy_effect": "Show three tiers so the middle tier is clearly the best value.",
    "endowment_effect": "Let people start with their own data ('Import your CSV') before paying.",
    "framing_effect": "Reframe price per unit of use: '$3.29/day' next to '$99/month'.",
    "zeigarnik_effect": "Show setup progress: 'Step 2 of 3'.",
    "scarcity_bias": "Only if real: state the closing date and the reason for the cap.",
    "default_effect": "Pre-select the plan you would recommend, and say why.",
    "charm_pricing": "Consumer tiers: $49 not $50. Premium positioning: round numbers.",
}
LOSS_AVERSION_BASIS = "Kahneman & Tversky, Prospect Theory (1979); losses weigh roughly 2x gains in lab studies, effect size varies by context"


def check(plain, words):
    detected, findings = {}, []
    for name, pats in BIASES.items():
        hits = scan(plain, pats)
        if hits:
            detected[name] = [h[0] for h in hits][:4]
            if name == "scarcity_bias":
                seen = set()
                for t, sent in hits:
                    if sent not in seen and not DATE_RE.search(sent):
                        seen.add(sent)
                        findings.append(finding("unverifiable-scarcity", sent, f'"{t}" has no date or cause.',
                                                "Write the real constraint with a date: 'Enrolment closes 15 Jan 2027; 20 seats because of live coaching'. Delete it if it is not true.",
                                                "Fake urgency is a dark pattern (FTC 'Bringing Dark Patterns to Light', 2022)"))
            if name == "anchoring":
                for t, sent in hits:
                    if re.search(r"\b(was|originally|usually|compare at|valued at|worth)\b", t, I) and not DATE_RE.search(sent) and not re.search(r"\b(until|since|before)\b", sent, I):
                        findings.append(finding("unverifiable-reference-price", sent, f'"{t}" gives no evidence the higher price was ever charged.',
                                                f"Add when it applied: '{t} until <date>', or remove the reference price.",
                                                "Reference-price claims must reflect a genuine prior price (UK CMA Pricing Practices Guide 2016; FTC 16 CFR 233)"))
            if name == "loss_aversion":
                for t, sent in hits:
                    if not re.search(r"\d", sent):
                        findings.append(finding("vague-loss-framing", sent, f'"{t}" invokes loss without saying what is lost.',
                                                "Quantify the loss: 'Teams without automated reports lose ~<n> hours a week (<your source>)'.",
                                                LOSS_AVERSION_BASIS))
    if "social_proof" not in detected:
        findings.append(finding("missing-social-proof", f"(absent in {words} words read)", "No social proof found.",
                                APPLY["social_proof"], "Cialdini, Influence (1984); internal heuristic"))
    return {
        "read": f"{words} words",
        "biases_detected": detected,
        "biases_not_used": {n: APPLY[n] for n in BIASES if n not in detected},
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


def text_out(r):
    lines = ["Cognitive bias check",
             "Used: " + (", ".join(f"{k} ({v[0]!r})" for k, v in r["biases_detected"].items()) or "none")]
    out = render_findings(r, lines[0], lines[1:])
    unused = list(r["biases_not_used"].items())[:3]
    if unused:
        out += "\nNot used (optional): " + "; ".join(f"{k}: {v}" for k, v in unused)
    return out


def main():
    ap = argparse.ArgumentParser(description="Find cognitive biases in copy and flag unverifiable ones. Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("file", help="text or HTML file with at least 15 words of copy")
    add_format_args(ap)
    a = ap.parse_args()
    plain, words = load_copy(a.file)
    emit(check(plain, words), a.format, text_out)


if __name__ == "__main__":
    main()
