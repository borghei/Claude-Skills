#!/usr/bin/env python3
"""
PCI DSS v4.0 Scope Analyzer

Determines the SAQ type from the payment flow you describe, classifies the systems you list
(CDE, connected-to, security-impacting, out of scope) and flags contradictions in the input.
Anything it cannot decide from your answers is reported as UNDETERMINED with the field to
supply; nothing is defaulted. Merchant levels follow the Visa merchant-level table; other brands
and your acquirer can differ, so the acquirer has the final word on the validation path.

Usage:
    python3 pci_scope_analyzer.py business_model.json
    python3 pci_scope_analyzer.py --input business_model.json --format json
    python3 pci_scope_analyzer.py business_model.json --output scope.md

Exit codes: 0 SAQ determined and no findings, 1 findings or SAQ undetermined, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import datetime
from typing import Any

# ---------------------------------------------------------------------------
# SAQ Type Definitions
# ---------------------------------------------------------------------------

SAQ_TYPES: dict[str, dict[str, Any]] = {
    "SAQ_A": {
        "name": "SAQ A",
        "title": "Card-not-present — Fully Outsourced",
        "description": (
            "E-commerce or mail/telephone-order merchants that have fully outsourced "
            "all cardholder data functions to PCI DSS validated third parties. "
            "No electronic storage, processing, or transmission of CHD on merchant systems."
        ),
        "eligible": (
            "E-commerce merchants using fully hosted payment page (iFrame/redirect) "
            "with no scripts affecting payment transactions. "
            "MOTO merchants with no electronic CHD storage."
        ),
        "scope_impact": "Minimal — only policies and third-party management",
    },
    "SAQ_A-EP": {
        "name": "SAQ A-EP",
        "title": "E-commerce — Partial Outsource",
        "description": (
            "E-commerce merchants that partially outsource payment processing but whose "
            "website impacts the security of the payment transaction. "
            "Payment page served by third party but merchant has scripts or APIs that could affect payment data."
        ),
        "eligible": (
            "E-commerce merchants with payment page elements from third party, "
            "but merchant website could impact payment transaction security "
            "(e.g., JavaScript on payment page, API calls to processor)."
        ),
        "scope_impact": "Moderate — web servers, APIs, and supporting infrastructure",
    },
    "SAQ_B": {
        "name": "SAQ B",
        "title": "Standalone Terminals — Dial-Out",
        "description": (
            "Merchants using standalone, dial-out terminals (no IP connectivity). "
            "Imprint machines or standalone dial-out terminals. No electronic CHD storage."
        ),
        "eligible": (
            "Merchants with only imprint machines or standalone terminals "
            "that connect via phone line (not IP). No electronic CHD storage."
        ),
        "scope_impact": "Minimal — physical terminal security only",
    },
    "SAQ_B-IP": {
        "name": "SAQ B-IP",
        "title": "Standalone Terminals — IP Connected",
        "description": (
            "Merchants using standalone, IP-connected payment terminals. "
            "Terminals are PTS-approved and connected to processor via IP. No electronic CHD storage."
        ),
        "eligible": (
            "Merchants with standalone PTS-approved terminals connected via IP. "
            "No electronic CHD storage. Terminals are the only devices in CDE."
        ),
        "scope_impact": "Moderate — terminal network and supporting infrastructure",
    },
    "SAQ_C": {
        "name": "SAQ C",
        "title": "Payment Application Systems",
        "description": (
            "Merchants with payment application systems connected to the Internet. "
            "No electronic CHD storage."
        ),
        "eligible": (
            "Merchants with payment application (e.g., POS system) connected to Internet. "
            "No electronic CHD storage. Payment application is the only system in CDE."
        ),
        "scope_impact": "Significant — payment application and supporting infrastructure",
    },
    "SAQ_C-VT": {
        "name": "SAQ C-VT",
        "title": "Virtual Terminal — Web-Based",
        "description": (
            "Merchants manually entering CHD via a virtual terminal provided by the payment processor. "
            "No electronic CHD storage."
        ),
        "eligible": (
            "Merchants that manually enter card data one transaction at a time "
            "via a processor-provided web-based virtual terminal. "
            "No electronic CHD storage."
        ),
        "scope_impact": "Moderate — workstations accessing virtual terminal",
    },
    "SAQ_D_MERCHANT": {
        "name": "SAQ D (Merchant)",
        "title": "All Other Merchants",
        "description": (
            "All merchants that do not qualify for any other SAQ type. "
            "Includes merchants that store CHD electronically."
        ),
        "eligible": "Any merchant not qualifying for SAQ A, A-EP, B, B-IP, C, C-VT, or P2PE.",
        "scope_impact": "Full — all systems storing, processing, transmitting CHD and connected systems",
    },
    "SAQ_D_SP": {
        "name": "SAQ D (Service Provider)",
        "title": "Service Providers",
        "description": "Service providers eligible to complete an SAQ.",
        "eligible": "Service providers that handle fewer than 300,000 transactions annually.",
        "scope_impact": "Full — all systems and additional service provider requirements",
    },
    "SAQ_P2PE": {
        "name": "SAQ P2PE",
        "title": "Hardware Terminals with Validated P2PE",
        "description": (
            "Merchants using validated Point-to-Point Encryption solutions. "
            "No electronic CHD storage. PCI-listed P2PE solution."
        ),
        "eligible": (
            "Merchants using PCI SSC-validated P2PE hardware terminals. "
            "No electronic CHD storage. P2PE solution manages all decryption."
        ),
        "scope_impact": "Minimal — terminal physical security and P2PE management only",
    },
}

# ---------------------------------------------------------------------------
# Merchant Level Definitions
# ---------------------------------------------------------------------------

MERCHANT_LEVELS = {
    1: {
        "name": "Level 1",
        "criteria": "Over 6 million annual Visa/Mastercard transactions",
        "assessment": "Annual ROC by QSA + quarterly ASV scans (Visa levels)",
        "threshold": 6_000_000,
    },
    2: {
        "name": "Level 2",
        "criteria": "1 million to 6 million annual transactions",
        "assessment": "Annual SAQ + quarterly ASV scans (acquirer may require more)",
        "threshold": 1_000_000,
    },
    3: {
        "name": "Level 3",
        "criteria": "20,000 to 1 million annual e-commerce transactions",
        "assessment": "Annual SAQ + quarterly ASV scans (acquirer may require more)",
        "threshold": 20_000,
    },
    4: {
        "name": "Level 4",
        "criteria": "Under 20,000 e-commerce or up to 1 million other transactions",
        "assessment": "Annual SAQ + quarterly ASV scans if internet-facing; acquirer decides what is required",
        "threshold": 0,
    },
}


class InputError(Exception):
    """Unusable input: one-line message, exit code 2."""


BOOL_FIELDS = ["stores_pan", "processes_pan", "transmits_pan", "card_present", "card_not_present",
               "uses_iframe_redirect", "uses_p2pe", "network_segmentation_implemented",
               "tokenization_implemented"]
KNOWN_FIELDS = set(BOOL_FIELDS) | {
    "organization", "business_type", "payment_channels", "payment_processor", "annual_transactions",
    "card_brands", "systems", "terminal_type"}


def load_input(path: str) -> dict:
    """Load and shape-check the business model. Raises InputError."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror or e}")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text")
    if not text.strip():
        raise InputError(f"{path} is empty; expected a JSON object describing the payment flow")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object")
    if not (set(data) & KNOWN_FIELDS):
        raise InputError("no recognised fields (expected e.g. business_type, payment_channels, stores_pan)")
    if not data.get("business_type") and not data.get("payment_channels"):
        raise InputError("need at least business_type or payment_channels to describe how cards are accepted")
    for k in BOOL_FIELDS:
        if k in data and not isinstance(data[k], bool):
            raise InputError(f"{k} must be true or false, got {json.dumps(data[k])}")
    if "business_type" in data and not isinstance(data["business_type"], str):
        raise InputError("business_type must be a string")
    for k in ("payment_channels", "card_brands", "systems"):
        if k in data and not isinstance(data[k], list):
            raise InputError(f"{k} must be a list")
    if "annual_transactions" in data:
        v = data["annual_transactions"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            raise InputError(f"annual_transactions must be a non-negative number, got {json.dumps(v)}")
    for i, s in enumerate(data.get("systems", [])):
        if not isinstance(s, dict):
            raise InputError(f"systems[{i}] must be an object")
    return data


def determine_merchant_level(data: dict, is_ecommerce: bool) -> dict:
    """Merchant level from annual transaction count (Visa table). Missing volume is not guessed."""
    if "annual_transactions" not in data:
        return {"level": None, "name": "Undetermined", "criteria": "annual_transactions not provided",
                "assessment": "Supply annual_transactions (per card brand) to place the merchant level"}
    tx = data["annual_transactions"]
    if data.get("business_type", "").lower() == "service_provider":
        lvl = 1 if tx > 300_000 else 2
        return {"level": lvl, "name": f"Service provider level {lvl}",
                "criteria": "over 300,000 annual transactions" if lvl == 1 else "300,000 or fewer annual transactions",
                "assessment": "Annual ROC by QSA + quarterly ASV scans" if lvl == 1 else "Annual SAQ D (SP) + quarterly ASV scans"}
    if tx > 6_000_000:
        return {**MERCHANT_LEVELS[1], "level": 1}
    if tx > 1_000_000:
        return {**MERCHANT_LEVELS[2], "level": 2}
    if is_ecommerce and tx > 20_000:
        return {**MERCHANT_LEVELS[3], "level": 3}
    return {**MERCHANT_LEVELS[4], "level": 4}


def _saq(key: str, reasons: list[str]) -> dict:
    return {"saq_type": key, **SAQ_TYPES[key], "determination_reasons": reasons}


def _undetermined(reasons: list[str], missing: list[str]) -> dict:
    return {"saq_type": "UNDETERMINED", "name": "Undetermined", "title": "More input needed",
            "description": "The answers given do not decide the SAQ type.", "eligible": "",
            "scope_impact": "", "determination_reasons": reasons, "missing_inputs": missing}


def determine_saq_type(data: dict) -> dict:
    """Pick the SAQ type from the stated payment flow. Never assumes an unanswered flag."""
    btype = data.get("business_type", "").lower()
    channels = [str(c).lower() for c in data.get("payment_channels", [])]
    card_present = data.get("card_present")
    cnp = data.get("card_not_present")

    if btype == "service_provider":
        return _saq("SAQ_D_SP", ["Organization is a service provider (a QSA ROC is required above 300,000 transactions)"])

    if data.get("stores_pan") is True:
        return _saq("SAQ_D_MERCHANT", ["stores_pan is true: electronic PAN storage rules out every shorter SAQ"])

    missing = [k for k in ("stores_pan",) if k not in data]
    if missing:
        return _undetermined(["stores_pan not provided; electronic storage decides whether any shorter SAQ applies"], missing)

    is_ecommerce = "web" in channels or "e-commerce" in btype or "ecommerce" in btype
    is_moto = "moto" in btype or "mail" in channels or "telephone" in channels
    is_vt = "virtual_terminal" in channels
    is_pos = any(c in ("pos", "terminal", "in_store") for c in channels) or card_present is True

    cp_channel = is_pos
    cnp_channel = is_ecommerce or is_moto or is_vt or cnp is True
    if cp_channel and cnp_channel:
        return _saq("SAQ_D_MERCHANT", [
            "Both card-present and card-not-present channels are used",
            "No single shorter SAQ covers both; confirm with your acquirer whether one SAQ per channel is accepted"])

    if data.get("uses_p2pe") is True and cp_channel:
        return _saq("SAQ_P2PE", ["Uses a validated P2PE solution", "Card-present only", "No electronic PAN storage"])

    if is_ecommerce or is_moto:
        need = [k for k in ("uses_iframe_redirect", "processes_pan", "transmits_pan") if k not in data]
        if data.get("uses_iframe_redirect") is True and data.get("processes_pan") is False \
                and data.get("transmits_pan") is False:
            return _saq("SAQ_A", ["E-commerce/MOTO with payment fully outsourced",
                                  "iFrame or redirect to a processor-hosted payment page",
                                  "processes_pan and transmits_pan are both false"])
        if is_ecommerce and data.get("uses_iframe_redirect") is True and (
                data.get("processes_pan") is True or data.get("transmits_pan") is True):
            return _saq("SAQ_A-EP", ["E-commerce site whose own servers or scripts affect the payment transaction",
                                     "processes_pan/transmits_pan is true despite a hosted payment page"])
        if is_ecommerce and need and data.get("uses_iframe_redirect") is not False:
            return _undetermined(["E-commerce channel: SAQ A vs A-EP vs D depends on how the payment page is built"], need)
        if is_ecommerce:
            return _saq("SAQ_A-EP" if data.get("processes_pan") is False and data.get("transmits_pan") is False
                        else "SAQ_D_MERCHANT",
                        ["E-commerce merchant without a fully outsourced payment page",
                         "SAQ A-EP applies only if the merchant never receives card data on its own systems; "
                         "otherwise SAQ D"])
        return _undetermined(["MOTO channel: SAQ A needs a fully outsourced flow (uses_iframe_redirect true, "
                              "no processing/transmission); otherwise a terminal-based SAQ or SAQ D"], need)

    if is_vt:
        return _saq("SAQ_C-VT", ["Web-based virtual terminal from the processor", "Manual entry, one transaction at a time"])

    if cp_channel:
        tt = data.get("terminal_type")
        if tt == "dial_out":
            return _saq("SAQ_B", ["Standalone dial-out terminal (phone line)"])
        if tt == "ip_standalone":
            return _saq("SAQ_B-IP", ["Standalone IP-connected PTS-approved terminal"])
        if tt == "payment_application":
            return _saq("SAQ_C", ["Payment application system connected to the Internet"])
        return _undetermined(["Card-present: SAQ B, B-IP or C depends on the terminal type"], ["terminal_type"])

    return _undetermined(["No payment channel recognised in payment_channels/business_type"],
                         ["payment_channels (web, pos, terminal, in_store, virtual_terminal, mail, telephone)"])


def classify_systems(systems: list[dict]) -> dict:
    """Classify systems. A system whose flags are not stated is Unclassified, not out of scope."""
    out = {"cde_systems": [], "connected_to_systems": [], "security_impacting_systems": [],
           "out_of_scope_systems": [], "unclassified_systems": []}
    for system in systems:
        entry = {"name": system.get("name", "unnamed"), "type": system.get("type", "not provided"),
                 "description": system.get("description", "")}
        flags = [system.get(k) for k in ("handles_cardholder_data", "connected_to_cde", "security_impacting")]
        if system.get("handles_cardholder_data") is True:
            entry["classification"], entry["scope_rationale"] = "CDE", "Stores, processes, or transmits cardholder data"
            out["cde_systems"].append(entry)
        elif system.get("connected_to_cde") is True:
            entry["classification"], entry["scope_rationale"] = "Connected-to", "Direct connectivity to CDE systems"
            out["connected_to_systems"].append(entry)
        elif system.get("security_impacting") is True:
            entry["classification"], entry["scope_rationale"] = "Security-Impacting", "Provides security services to the CDE"
            out["security_impacting_systems"].append(entry)
        elif all(f is False for f in flags):
            entry["classification"] = "Out of Scope"
            entry["scope_rationale"] = "All three flags false: no CHD, no CDE connectivity, no security role"
            out["out_of_scope_systems"].append(entry)
        else:
            entry["classification"] = "Unclassified"
            entry["scope_rationale"] = "Flags not all stated; treated as in scope until answered"
            out["unclassified_systems"].append(entry)
    return out


def find_issues(data: dict, saq: dict, systems: dict) -> list[dict]:
    """Findings: each quotes the input, names the rule and gives a fix."""
    issues: list[dict] = []

    def add(rule: str, quote: str, fix: str) -> None:
        issues.append({"rule": rule, "input": quote, "fix": fix})

    if saq["saq_type"] == "UNDETERMINED":
        add("saq-undetermined", "; ".join(saq["determination_reasons"]),
            f"Add to the input: {', '.join(saq.get('missing_inputs', []))}")
    if data.get("stores_pan") is True and not data.get("tokenization_implemented"):
        add("pan-storage-without-tokenization", 'stores_pan: true, tokenization_implemented: '
            + json.dumps(data.get("tokenization_implemented", "not provided")),
            "Replace stored PANs with processor tokens so the storing systems leave the CDE and a shorter SAQ becomes possible")
    if data.get("uses_iframe_redirect") is True and data.get("stores_pan") is True:
        add("contradiction", "uses_iframe_redirect: true and stores_pan: true",
            "A fully hosted payment page means the merchant does not store PAN; correct whichever flag is wrong")
    if saq["saq_type"] == "SAQ_A" and systems["cde_systems"]:
        names = ", ".join(s["name"] for s in systems["cde_systems"])
        add("contradiction", f"SAQ A flow but handles_cardholder_data is true for: {names}",
            "Either mark those systems handles_cardholder_data false (if true) or drop the claim of a fully outsourced flow")
    if data.get("network_segmentation_implemented") is False and (
            systems["out_of_scope_systems"] or systems["cde_systems"]):
        add("no-segmentation", "network_segmentation_implemented: false",
            "Without segmentation every system on the same network is in scope; isolate the CDE on its own segment "
            "(then confirm by segmentation penetration test, PCI DSS v4.0 11.4.5) or treat all systems as in scope")
    if systems["unclassified_systems"]:
        names = ", ".join(s["name"] for s in systems["unclassified_systems"])
        add("system-flags-missing", f"systems without all three flags: {names}",
            "Set handles_cardholder_data, connected_to_cde and security_impacting to true/false for each")
    if data.get("card_present") is True and data.get("uses_p2pe") is not True and saq["saq_type"] in (
            "SAQ_C", "SAQ_B-IP", "SAQ_D_MERCHANT"):
        add("p2pe-opportunity", f"card_present: true, uses_p2pe: {json.dumps(data.get('uses_p2pe', 'not provided'))}",
            "Move to a PCI-listed P2PE solution: the eligible SAQ becomes SAQ P2PE")
    return issues


def analyze_scope(data: dict) -> dict:
    """Run the full scope analysis."""
    channels = [str(c).lower() for c in data.get("payment_channels", [])]
    is_ecommerce = "web" in channels or "ecommerce" in data.get("business_type", "").lower() \
        or "e-commerce" in data.get("business_type", "").lower()
    merchant_level = determine_merchant_level(data, is_ecommerce)
    saq = determine_saq_type(data)
    systems = classify_systems(data.get("systems", []))
    issues = find_issues(data, saq, systems)
    in_scope = sum(len(systems[k]) for k in ("cde_systems", "connected_to_systems",
                                               "security_impacting_systems", "unclassified_systems"))
    if saq["saq_type"] == "UNDETERMINED":
        verdict = "BLOCKED: SAQ type cannot be determined; " + saq["missing_inputs"][0] + " needed"
    elif issues:
        verdict = f"FIX {len(issues)} scope issue{'s' if len(issues) != 1 else ''}: recommended {saq['name']}"
    else:
        verdict = f"PASS: {saq['name']} determined, no scope issues"
    return {
        "verdict": verdict,
        "metadata": {
            "organization": data.get("organization", "not provided"),
            "analysis_date": datetime.now().strftime("%Y-%m-%d"),
            "business_type": data.get("business_type", "not provided"),
            "payment_channels": data.get("payment_channels", []),
            "payment_processor": data.get("payment_processor", "not provided"),
            "annual_transactions": data.get("annual_transactions", "not provided"),
            "card_brands": data.get("card_brands", []),
        },
        "read": {
            "fields_recognised": sorted(set(data) & KNOWN_FIELDS),
            "fields_ignored": sorted(set(data) - KNOWN_FIELDS),
            "systems_read": len(data.get("systems", [])),
            "flags_not_provided": [k for k in BOOL_FIELDS if k not in data],
        },
        "merchant_level": merchant_level,
        "saq_determination": saq,
        "system_classification": systems,
        "scope_summary": {
            "total_systems_analyzed": len(data.get("systems", [])),
            "cde_systems": len(systems["cde_systems"]),
            "connected_to_systems": len(systems["connected_to_systems"]),
            "security_impacting_systems": len(systems["security_impacting_systems"]),
            "unclassified_systems": len(systems["unclassified_systems"]),
            "out_of_scope_systems": len(systems["out_of_scope_systems"]),
            "total_in_scope": in_scope,
        },
        "findings": issues,
        "next_actions": [f"{i['rule']}: {i['fix']}" for i in issues[:3]],
    }


def format_text(result: dict) -> str:
    """Markdown/text report: verdict first and last."""
    meta, ml, saq, scope, rd = (result["metadata"], result["merchant_level"], result["saq_determination"],
                                 result["scope_summary"], result["read"])
    tx = meta["annual_transactions"]
    L = [result["verdict"], "", "# PCI DSS v4.0 Scope Analysis", ""]
    L.append(f"**Organization:** {meta['organization']}  ")
    L.append(f"**Business type:** {meta['business_type']}  ")
    L.append(f"**Channels:** {', '.join(map(str, meta['payment_channels'])) or 'not provided'}  ")
    L.append(f"**Processor:** {meta['payment_processor']}  ")
    L.append(f"**Annual transactions:** {tx:,}  " if isinstance(tx, (int, float)) else f"**Annual transactions:** {tx}  ")
    L.append(f"**Read:** {len(rd['fields_recognised'])} fields, {rd['systems_read']} systems; "
             f"not provided: {', '.join(rd['flags_not_provided']) or 'none'}")
    L += ["", "## Merchant level", "", f"**{ml['name']}**: {ml['criteria']}. {ml['assessment']}.", ""]
    L += ["## SAQ type", "", f"**{saq['name']}**: {saq['title']}", ""]
    if saq.get("scope_impact"):
        L += [f"Scope impact: {saq['scope_impact']}", ""]
    for r in saq["determination_reasons"]:
        L.append(f"- {r}")
    L.append("")
    L += ["## Systems", "",
          f"{scope['total_systems_analyzed']} analysed, {scope['total_in_scope']} in scope, "
          f"{scope['out_of_scope_systems']} out of scope, {scope['unclassified_systems']} unclassified", ""]
    sc = result["system_classification"]
    for key, label in [("cde_systems", "CDE"), ("connected_to_systems", "Connected-to"),
                       ("security_impacting_systems", "Security-impacting"),
                       ("unclassified_systems", "Unclassified (in scope until answered)"),
                       ("out_of_scope_systems", "Out of scope")]:
        if sc[key]:
            L += [f"### {label}", "", "| System | Type | Rationale |", "|---|---|---|"]
            L += [f"| {s['name']} | {s['type']} | {s['scope_rationale']} |" for s in sc[key]]
            L.append("")
    if result["findings"]:
        L += ["## Findings", ""]
        for f in result["findings"]:
            L.append(f"- **{f['rule']}** ({f['input']})")
            L.append(f"  - Fix: {f['fix']}")
        L += ["", "## Next actions", ""]
        L += [f"{i}. {a}" for i, a in enumerate(result["next_actions"], 1)]
        L.append("")
    L.append(result["verdict"])
    return "\n".join(L)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="PCI DSS v4.0 scope analyzer: SAQ type, merchant level and CDE system classification. "
                    "Exit 0 clean, 1 findings or undetermined, 2 unusable input."
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help="business model JSON (or use --input)")
    parser.add_argument("--input", "-i", help="business model JSON file")
    parser.add_argument("--output", "-o", help="write the report here instead of stdout")
    parser.add_argument("--format", "-f", choices=["text", "json", "markdown"], default="text",
                        help="text (default, markdown) or json; 'markdown' is an alias of text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()

    path = args.input or args.input_pos
    if not path:
        print("error: no input file given (pass INPUT or --input)", file=sys.stderr)
        return 2
    try:
        data = load_input(path)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    result = analyze_scope(data)
    content = json.dumps(result, indent=2) if (args.json or args.format == "json") else format_text(result)
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(content + "\n")
        except OSError as e:
            print(f"error: cannot write {args.output}: {e.strerror}", file=sys.stderr)
            return 2
        print(result["verdict"])
        print(f"Scope analysis written to {args.output}")
    else:
        print(content)
    return 0 if result["verdict"].startswith("PASS") else 1


if __name__ == "__main__":
    sys.exit(main())
