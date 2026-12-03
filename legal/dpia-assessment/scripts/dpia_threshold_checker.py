#!/usr/bin/env python3
"""
DPIA Threshold Checker

Evaluates whether a GDPR Article 35 Data Protection Impact Assessment is
required, from a processing-activity description (free text or a JSON file).
Checks the Art. 35(3) mandatory triggers and the nine EDPB (WP 248 rev.01)
criteria with the two-criterion presumption. Keyword matching is a screening
heuristic: every match is quoted from the input so a person can confirm it.

Usage:
    python3 dpia_threshold_checker.py processing.json
    python3 dpia_threshold_checker.py --activity "AI-based credit scoring of retail customers"
    python3 dpia_threshold_checker.py processing.json --format json
    python3 dpia_threshold_checker.py --template > processing.json

Exit codes: 0 = DPIA not required on the information given,
            1 = DPIA required or recommended,
            2 = unusable input (missing, empty, wrong shape, no processing described).
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Tuple

# Art. 35(3) mandatory triggers
ART35_TRIGGERS: Dict[str, Dict[str, Any]] = {
    "automated_decision_making": {"article": "Art. 35(3)(a)", "description": "Systematic and extensive evaluation based on automated processing producing legal/significant effects", "keywords": ["automated decision", "credit scor", "algorithmic decision", "legal effect", "significant effect", "ai-based decision", "machine learning decision", "automated reject", "automated approv", "eligibility determination"]},
    "large_scale_special_category": {"article": "Art. 35(3)(b)", "description": "Large-scale processing of special categories (Art. 9) or criminal data (Art. 10)", "keywords": ["health data", "genetic data", "biometric", "racial", "ethnic origin", "political opinion", "religious belief", "trade union", "sexual orientation", "criminal record", "criminal conviction", "offence data", "medical record", "patient data", "health record", "special category", "sensitive data"]},
    "systematic_monitoring": {"article": "Art. 35(3)(c)", "description": "Systematic monitoring of a publicly accessible area on a large scale", "keywords": ["cctv", "video surveillance", "public area monitoring", "facial recognition", "public space", "smart city", "traffic monitoring", "crowd monitoring", "body camera", "drone surveillance", "public wifi tracking", "location tracking public"]},
}

# 9 EDPB criteria (WP 248 rev.01)
EDPB_CRITERIA: Dict[str, Dict[str, Any]] = {
    "evaluation_scoring": {"number": 1, "description": "Evaluation or scoring, including profiling and predicting", "keywords": ["scoring", "profiling", "rating", "ranking", "evaluation", "prediction", "behavioral analysis", "personality assessment", "credit score", "risk assessment", "performance score"]},
    "automated_decision_legal_effect": {"number": 2, "description": "Automated decision-making with legal or similarly significant effect", "keywords": ["automated decision", "legal effect", "significant effect", "contract denial", "service denial", "automated reject", "credit decision", "insurance pricing", "employment decision"]},
    "systematic_monitoring": {"number": 3, "description": "Systematic monitoring", "keywords": ["monitoring", "surveillance", "tracking", "observation", "cctv", "employee monitoring", "internet monitoring", "gps tracking", "email monitoring", "keystroke logging", "screen monitoring"]},
    "sensitive_data": {"number": 4, "description": "Sensitive data or data of a highly personal nature", "keywords": ["health", "genetic", "biometric", "racial", "ethnic", "political", "religious", "trade union", "sexual", "criminal", "financial", "location data", "communication content", "browsing history", "children", "minor", "vulnerable"]},
    "large_scale": {"number": 5, "description": "Data processed on a large scale", "keywords": ["large scale", "millions", "thousands", "nationwide", "country-wide", "regional", "all customers", "all employees", "all users", "population", "extensive", "mass processing", "bulk"]},
    "matching_combining": {"number": 6, "description": "Matching or combining datasets", "keywords": ["matching", "combining", "merging", "cross-referenc", "data fusion", "data linking", "dataset combination", "enrichment", "augmenting", "multiple sources", "third-party data", "data broker"]},
    "vulnerable_subjects": {"number": 7, "description": "Data concerning vulnerable data subjects", "keywords": ["children", "minor", "elderly", "patient", "mentally ill", "employee", "asylum seeker", "refugee", "student", "disabled", "vulnerable", "power imbalance", "dependent"]},
    "innovative_technology": {"number": 8, "description": "Innovative use or applying new technological or organisational solutions", "keywords": ["ai", "artificial intelligence", "machine learning", "deep learning", "blockchain", "iot", "smart device", "fingerprint", "facial recognition", "voice recognition", "neural network", "generative ai", "llm", "novel", "innovative", "new technology", "emerging technology"]},
    "preventing_right_or_service": {"number": 9, "description": "Processing preventing exercise of a right or use of service/contract", "keywords": ["prevent access", "deny service", "block access", "restrict access", "gatekeeping", "eligibility check", "mandatory processing", "no opt-out", "compulsory", "required processing", "prerequisite"]},
}




# What to do for each criterion that is met (a concrete DPIA action, not generic advice).
CRITERION_ACTIONS: Dict[str, str] = {
    "evaluation_scoring": "In the DPIA, describe the model inputs and output, and add a risk of inaccurate or unfair scoring.",
    "automated_decision_legal_effect": "Provide human review and a route to contest the decision (Art. 22(3)); add the risk 'right-to-not-be-subject-to-automated-decisions'.",
    "systematic_monitoring": "Document what is observed, how often and why; add a proportionality test against less intrusive options.",
    "sensitive_data": "Name the Art. 9 exception next to the Art. 6 basis; add a confidentiality-breach risk at severity 4 or 5.",
    "large_scale": "Record the four scale factors: number of subjects, data volume, geographic extent, duration.",
    "matching_combining": "List every source dataset and confirm the purpose of each still holds after combination.",
    "vulnerable_subjects": "Record the power imbalance and why consent or objection is or is not genuinely free.",
    "innovative_technology": "Describe the technology and its known failure modes; assess training and inference phases separately for AI.",
    "preventing_right_or_service": "State what the subject loses if excluded and what appeal route exists.",
}

# Heuristic personal-data vocabulary: input with none of these does not describe processing.
PERSONAL_DATA_TERMS = [
    "data", "personal", "customer", "client", "employee", "staff", "user", "patient", "student",
    "member", "visitor", "subscriber", "citizen", "child", "minor", "applicant", "candidate",
    "people", "individual", "person", "resident", "driver", "passenger", "resident", "tenant",
    "email", "name", "address", "record", "profile", "account", "biometric", "location",
]

MIN_WORDS = 5


def generate_template() -> Dict[str, Any]:
    """Generate a blank processing activity template."""
    return {"activity_name": "", "description": "", "purpose": "", "legal_basis": "",
            "data_categories": [], "data_subjects": [], "recipients": [],
            "retention_period": "", "international_transfers": False, "transfer_destinations": [],
            "automated_decision_making": False, "special_category_data": False,
            "large_scale": False, "systematic_monitoring": False,
            "innovative_technology": False, "vulnerable_data_subjects": False, "notes": ""}


def _pattern(kw: str) -> "re.Pattern[str]":
    """Word-start match (so 'ai' never matches inside 'retail'); short terms need a word end too."""
    body = re.escape(kw.lower())
    tail = r"(?![a-z0-9])" if len(kw) <= 4 else ""
    return re.compile(r"(?<![a-z0-9])" + body + tail)


def check_keywords(text: str, keywords: List[str]) -> Tuple[bool, List[str]]:
    """Return (matched, [quoted snippets of the input that matched])."""
    low = text.lower()
    found: List[str] = []
    for kw in keywords:
        m = _pattern(kw).search(low)
        if m:
            a = max(0, m.start() - 25)
            b = min(len(text), m.end() + 25)
            found.append(text[a:b].strip().replace("\n", " "))
    return len(found) > 0, found


def build_activity_text(data: Dict[str, Any]) -> str:
    """Build searchable text from the free-text fields of structured input."""
    parts: List[str] = []
    for key in ["activity_name", "description", "purpose", "notes"]:
        val = data.get(key, "")
        if val:
            parts.append(str(val))
    for key in ["data_categories", "data_subjects", "recipients", "transfer_destinations"]:
        val = data.get(key, [])
        if isinstance(val, list):
            parts.extend(str(v) for v in val)
        elif val:
            parts.append(str(val))
    return ". ".join(parts)


# JSON boolean flags are the user's own assertion: they count as evidence directly.
FLAG_TO_CRITERION = {
    "automated_decision_making": "automated_decision_legal_effect",
    "special_category_data": "sensitive_data",
    "large_scale": "large_scale",
    "systematic_monitoring": "systematic_monitoring",
    "innovative_technology": "innovative_technology",
    "vulnerable_data_subjects": "vulnerable_subjects",
}


def assess_criteria(text: str, flags: List[str]) -> List[Dict[str, Any]]:
    """Return the EDPB criteria met, each with evidence quoted from the input."""
    met: Dict[str, Dict[str, Any]] = {}
    for cid, c in EDPB_CRITERIA.items():
        ok, ev = check_keywords(text, c["keywords"])
        if ok:
            met[cid] = {"id": cid, "number": c["number"], "description": c["description"], "evidence": ev[:3]}
    for flag in flags:
        cid = FLAG_TO_CRITERION[flag]
        c = EDPB_CRITERIA[cid]
        entry = met.setdefault(cid, {"id": cid, "number": c["number"], "description": c["description"], "evidence": []})
        entry["evidence"].append(f'input flag "{flag}": true')
    out = sorted(met.values(), key=lambda m: m["number"])
    for m in out:
        m["fix"] = CRITERION_ACTIONS[m["id"]]
    return out


def assess_art35_triggers(text: str, flags: List[str], met_ids: set) -> List[Dict[str, Any]]:
    """Art. 35(3) mandatory triggers. (b) needs special-category data AND large scale."""
    triggered: List[Dict[str, Any]] = []
    for tid, t in ART35_TRIGGERS.items():
        ok, ev = check_keywords(text, t["keywords"])
        if tid == "automated_decision_making" and "automated_decision_making" in flags:
            ok, ev = True, ev + ['input flag "automated_decision_making": true']
        if tid == "large_scale_special_category":
            special = ok or "special_category_data" in flags
            if "special_category_data" in flags:
                ev = ev + ['input flag "special_category_data": true']
            ok = special and "large_scale" in met_ids
        if tid == "systematic_monitoring":
            if "systematic_monitoring" in flags and "large_scale" in met_ids and re.search(r"public|street|station|mall|airport|city", text.lower()):
                ok, ev = True, ev + ['input flag "systematic_monitoring": true']
        if ok:
            triggered.append({"id": tid, "article": t["article"], "description": t["description"], "evidence": ev[:3]})
    return triggered


def determine_verdict(triggers: List[Dict[str, Any]], met: List[Dict[str, Any]]) -> Tuple[str, str]:
    if triggers:
        names = ", ".join(t["article"] for t in triggers)
        return "REQUIRED", f"Art. 35(3) mandatory trigger matched: {names}. The DPIA must be completed before processing starts (Art. 35(1))."
    if len(met) >= 2:
        nums = ", ".join(str(m["number"]) for m in met)
        return "REQUIRED", (f"{len(met)} of 9 EDPB criteria met (criteria {nums}). Two-criterion presumption "
                            "(WP 248 rev.01): a DPIA is presumed required; rebut only with a written justification.")
    if len(met) == 1:
        return "RECOMMENDED", (f"1 of 9 EDPB criteria met (criterion {met[0]['number']}). The presumption is not triggered; "
                               "do the DPIA or record why not.")
    return "NOT_REQUIRED", "No Art. 35(3) trigger and no EDPB criterion matched in the text provided. This is a keyword screen of what you wrote, not proof."


def missing_fields(data: Dict[str, Any]) -> List[str]:
    out = []
    for k in ["purpose", "legal_basis", "retention_period"]:
        if not str(data.get(k, "")).strip():
            out.append(k)
    for k in ["data_categories", "data_subjects"]:
        if not data.get(k):
            out.append(k)
    return out


def next_actions(verdict: str, met: List[Dict[str, Any]], triggers: List[Dict[str, Any]], missing: List[str]) -> List[str]:
    acts: List[str] = []
    if verdict == "REQUIRED":
        acts.append("Complete the DPIA before processing starts: description, necessity and proportionality, risks, measures (Art. 35(7)); log risks with dpia_risk_register.py.")
        acts.append("Seek the DPO's advice and record it (Art. 35(2)).")
    elif verdict == "RECOMMENDED":
        acts.append("Run the DPIA, or file a dated written reason for not running it.")
    else:
        acts.append("File this screen with the date and re-run it when scope, data types or technology change.")
    if missing:
        acts.append("Fill the missing input fields and re-run: " + ", ".join(missing) + ".")
    if verdict != "NOT_REQUIRED":
        acts.append("Check the national supervisory-authority DPIA lists for each country involved (they add to Art. 35(3)).")
    elif len(acts) < 3:
        acts.append("Check the national supervisory-authority DPIA lists for each country involved.")
    return acts[:3]


def build_record(name: str, verdict: str, reasoning: str, triggers, met, missing) -> str:
    lines = [f"## DPIA threshold screen: {name or 'unnamed activity'}",
             f"- Date: {date.today().isoformat()}",
             f"- Outcome: {verdict}",
             f"- Reasoning: {reasoning}",
             "- Art. 35(3) triggers: " + (", ".join(t["article"] for t in triggers) or "none"),
             "- EDPB criteria met: " + (", ".join(f"{m['number']}" for m in met) or "none"),
             "- Not provided: " + (", ".join(missing) or "nothing missing (structured input only; free text is not field-checked)"),
             "- Reviewer / DPO: ____________"]
    return "\n".join(lines)


def format_text(res: Dict[str, Any]) -> str:
    L: List[str] = []
    verdict = res["verdict"]
    label = {"REQUIRED": "DPIA REQUIRED", "RECOMMENDED": "DPIA RECOMMENDED", "NOT_REQUIRED": "PASS: DPIA not required on this input"}[verdict]
    L.append(label)
    L.append(f"Read: {res['read']['words']} words; {res['read']['source']}")
    L.append(f"Reasoning: {res['reasoning']}")
    L.append("")
    if res["art35_triggers"]:
        L.append("Art. 35(3) mandatory triggers:")
        for t in res["art35_triggers"]:
            L.append(f"  - {t['article']} {t['description']}")
            for e in t["evidence"]:
                L.append(f"      input: \"{e}\"")
    L.append(f"EDPB criteria met: {len(res['edpb_criteria']['matched'])} of 9 (heuristic keyword screen, WP 248 rev.01)")
    for m in res["edpb_criteria"]["matched"]:
        L.append(f"  - [{m['number']}] {m['description']}")
        for e in m["evidence"]:
            L.append(f"      input: \"{e}\"")
        L.append(f"      fix: {m['fix']}")
    if res["missing_fields"]:
        L.append("Not provided (not scored): " + ", ".join(res["missing_fields"]))
    L.append("")
    L.append("Next actions:")
    for i, a in enumerate(res["next_actions"], 1):
        L.append(f"  {i}. {a}")
    L.append("")
    L.append("Paste-ready record:")
    L.append(res["record_markdown"])
    return "\n".join(L)


def fail(msg: str) -> None:
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def load_input(args: argparse.Namespace) -> Tuple[str, Dict[str, Any], str]:
    """Return (text, structured data, source label). Exits 2 on unusable input."""
    path_arg = args.input or args.file
    if path_arg:
        path = Path(path_arg)
        if not path.is_file():
            fail(f"file not found: {path_arg}")
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            fail(f"cannot read {path_arg}: {e}")
        if not raw.strip():
            fail(f"{path_arg} is empty")
        if raw.lstrip()[0] in "{[":
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as e:
                fail(f"invalid JSON in {path_arg}: {e}")
            if not isinstance(data, dict):
                fail("JSON input must be an object with the template fields (see --template)")
            return build_activity_text(data), data, f"{path_arg} (JSON)"
        try:
            if not isinstance(json.loads(raw), dict):
                fail(f"{path_arg} is JSON but not an object; see --template")
        except json.JSONDecodeError:
            if len(re.findall(r"\w+", raw)) < MIN_WORDS:
                fail(f"{path_arg} is not valid JSON and is too short to be a plain-text description")
        return raw, {}, f"{path_arg} (text)"
    if args.activity is not None:
        return args.activity, {}, "--activity text"
    fail("give a JSON/text file, --input, --activity or --template")
    return "", {}, ""


def main() -> None:
    parser = argparse.ArgumentParser(description="DPIA threshold checker: Art. 35(3) triggers and EDPB criteria")
    parser.add_argument("file", nargs="?", help="JSON (see --template) or plain-text description of the processing")
    parser.add_argument("--input", help="same as the positional file")
    parser.add_argument("--activity", help="processing activity description text")
    parser.add_argument("--template", action="store_true", help="print a blank JSON input template and exit")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()

    if args.template:
        print(json.dumps(generate_template(), indent=2))
        return

    text, data, source = load_input(args)
    words = len(re.findall(r"\w+", text))
    if words < MIN_WORDS:
        fail(f"only {words} word(s) of description; need at least {MIN_WORDS} describing the processing")
    if not any(_pattern(t).search(text.lower()) for t in PERSONAL_DATA_TERMS):
        fail("the text does not mention personal data or any data subjects; describe what data about whom is processed")

    flags = [f for f in FLAG_TO_CRITERION if data.get(f) is True]
    met = assess_criteria(text, flags)
    met_ids = {m["id"] for m in met}
    triggers = assess_art35_triggers(text, flags, met_ids)
    verdict, reasoning = determine_verdict(triggers, met)
    missing = missing_fields(data) if data else []
    actions = next_actions(verdict, met, triggers, missing)
    name = str(data.get("activity_name", "")) if data else text[:60]
    record = build_record(name, verdict, reasoning, triggers, met, missing)

    res = {"verdict": verdict, "reasoning": reasoning,
           "read": {"words": words, "source": source},
           "art35_triggers": triggers,
           "edpb_criteria": {"total_met": len(met), "two_criterion_presumption": len(met) >= 2, "matched": met},
           "missing_fields": missing, "next_actions": actions, "record_markdown": record}
    if args.json or args.format == "json":
        print(json.dumps(res, indent=2))
    else:
        print(format_text(res))
    sys.exit(0 if verdict == "NOT_REQUIRED" else 1)


if __name__ == "__main__":
    main()
