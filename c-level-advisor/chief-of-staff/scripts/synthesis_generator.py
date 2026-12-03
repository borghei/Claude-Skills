#!/usr/bin/env python3
"""
Synthesis Generator - Merge multi-advisor outputs into decision-ready format.

Reads a JSON file of independent advisor contributions, finds consensus and
conflicts, maps dependencies and frames the decision for founder review.

Input shape:
  {"topic": "...", "contributions": {"CFO": {"recommendation": "...",
     "confidence": "High|Medium|Low", "key_points": ["..."], "key_concern": "...",
     "action_items": [{"action": "...", "owner": "...", "deadline": "..."}]}}}

Exit codes: 0 aligned and complete, 1 findings (disagreement, missing owner/
deadline/confidence, low confidence), 2 unusable input.
"""

import argparse
import json
import re
import sys

DIRECTIONS = {
    "proceed": ["proceed", "go ahead", "invest", "approve", "launch", "do it", "move forward", "yes"],
    "wait": ["wait", "delay", "defer", "pause", "postpone", "not yet", "hold off"],
    "modify": ["modify", "adjust", "alternative", "instead", "restructure"],
}
STOP = set("a an the and or of to in on for is are be by at it we our with as that this from not but".split())
DEP_WORDS = ["depends on", "requires", "contingent", "assuming", "if"]
VALID_CONF = {"high", "medium", "low"}


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def has_word(text, phrase):
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None


def direction_of(rec: str) -> str:
    """Direction = the earliest direction phrase in the recommendation (heuristic)."""
    low = rec.lower()
    best, best_pos = "neutral", len(low) + 1
    for d, words in DIRECTIONS.items():
        for w in words:
            m = re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", low)
            if m and m.start() < best_pos:
                best, best_pos = d, m.start()
    return best


def content_words(text):
    return {w for w in re.findall(r"[a-z0-9.%]+", text.lower()) if w not in STOP and len(w) > 1}


def similar(a, b):
    wa, wb = content_words(a), content_words(b)
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= 0.5


def validate(data):
    if not isinstance(data, dict):
        die("input must be a JSON object with 'topic' and 'contributions'")
    contribs = data.get("contributions")
    if not isinstance(contribs, dict) or not contribs:
        die("'contributions' must be a non-empty object keyed by advisor role")
    for role, c in contribs.items():
        if not isinstance(c, dict):
            die(f"contribution for {role} must be an object")
        if not isinstance(c.get("recommendation"), str) or not c["recommendation"].strip():
            die(f"contribution for {role} has no 'recommendation' text")
    if len(contribs) < 2:
        die("need at least 2 advisors to synthesize; one contribution is not a synthesis")


def synthesize(data: dict) -> dict:
    topic = str(data.get("topic") or "").strip()
    contribs = data["contributions"]
    findings = []
    r = {"topic": topic, "advisors_consulted": list(contribs), "consensus_points": [],
         "disagreements": [], "dependencies": [], "action_items": [], "findings": findings}
    if not topic:
        findings.append({"rule": "missing-topic", "quote": "", "fix": 'Add a "topic" string to the input so the decision frame names what is being decided.'})

    conf = {}
    for role, c in contribs.items():
        v = c.get("confidence")
        if v is None:
            findings.append({"rule": "confidence-missing", "quote": role, "fix": f'Add "confidence": "High|Medium|Low" for {role}; it was not assumed.'})
        elif str(v).lower() not in VALID_CONF:
            findings.append({"rule": "confidence-invalid", "quote": f"{role}: {v}", "fix": f'Use High, Medium or Low for {role}.'})
        conf[role] = str(v).capitalize() if v is not None else None

    # Consensus: key points from 2+ advisors sharing >= 50% of content words (Jaccard, heuristic).
    pts = [(role, p) for role, c in contribs.items() for p in c.get("key_points", []) if isinstance(p, str)]
    used = set()
    for i, (ri, pi) in enumerate(pts):
        if i in used:
            continue
        group = [(ri, pi)]
        for j in range(i + 1, len(pts)):
            if j not in used and pts[j][0] not in [g[0] for g in group] and similar(pi, pts[j][1]):
                group.append(pts[j]); used.add(j)
        if len(group) >= 2:
            roles = [g[0] for g in group]
            r["consensus_points"].append({"point": pi, "agreed_by": roles,
                                          "strength": "Strong" if len(roles) >= 3 else "Moderate"})

    # Positions
    clusters = {}
    for role, c in contribs.items():
        clusters.setdefault(direction_of(c["recommendation"]), []).append(role)
    positions = {d: m for d, m in clusters.items() if d != "neutral"}
    if len(positions) >= 2:
        for d, members in positions.items():
            r["disagreements"].append({"position": d, "advisors": members,
                                       "reasoning": [contribs[m]["recommendation"] for m in members],
                                       "concerns": [contribs[m].get("key_concern", "") for m in members]})
        findings.append({"rule": "advisors-disagree",
                         "quote": "; ".join(f"{d}: {', '.join(m)}" for d, m in positions.items()),
                         "fix": "Founder decides between the positions; name what each side is protecting (see decision frame) and log the choice."})
    if "neutral" in clusters:
        for role in clusters["neutral"]:
            findings.append({"rule": "no-clear-position", "quote": f'{role}: "{contribs[role]["recommendation"]}"',
                             "fix": f"Ask {role} to restate as proceed, wait or modify with one condition."})

    for role, c in contribs.items():
        for p in c.get("key_points", []):
            if isinstance(p, str) and any(has_word(p.lower(), w) for w in DEP_WORDS):
                r["dependencies"].append({"from_advisor": role, "dependency": p})

    for role, c in contribs.items():
        for a in c.get("action_items", []) or []:
            if not isinstance(a, dict) or not a.get("action"):
                continue
            item = {"action": a["action"], "owner": a.get("owner") or role,
                    "deadline": a.get("deadline"), "success_criteria": a.get("success_criteria")}
            r["action_items"].append(item)
            if not item["deadline"]:
                findings.append({"rule": "deadline-missing", "quote": a["action"],
                                 "fix": f'Add "deadline" to this action (owner {item["owner"]}); no date was assumed.'})
    if len(r["action_items"]) > 5:
        dropped = len(r["action_items"]) - 5
        r["action_items"] = r["action_items"][:5]
        findings.append({"rule": "too-many-actions", "quote": f"{dropped + 5} actions",
                         "fix": f"Output keeps the first 5; merge or cut {dropped} (SKILL.md: max 5 actions)."})

    low = [x for x, v in conf.items() if v == "Low"]
    if low:
        findings.append({"rule": "low-confidence", "quote": ", ".join(low),
                         "fix": "Name the unvalidated assumption behind the low confidence and assign someone to test it before deciding."})

    # Decision frame
    if len(positions) >= 2:
        r["decision_frame"] = {
            "question": f"Regarding {topic or '(topic missing)'}: choose between " + " or ".join(positions) + ".",
            "options": [{"position": d, "supported_by": m,
                         "stated_concerns": [contribs[x].get("key_concern") for x in m if contribs[x].get("key_concern")]}
                        for d, m in positions.items()]}
    else:
        pos = next(iter(positions), "neutral")
        r["decision_frame"] = {"question": f"Regarding {topic or '(topic missing)'}: advisors align on '{pos}'.",
                               "position": pos, "supported_by": clusters.get(pos, [])}
    r["verdict"] = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    r["next_actions"] = [f["fix"] for f in findings[:3]] or ["Log the decision with owners and deadlines."]
    return r


def format_text(r):
    L = [f"SYNTHESIS: {r['topic'] or '(no topic)'}", f"Advisors: {', '.join(r['advisors_consulted'])}", ""]
    if r["consensus_points"]:
        L.append("Consensus:")
        L += [f"  [{c['strength']}] {c['point']} (agreed: {', '.join(c['agreed_by'])})" for c in r["consensus_points"]]
        L.append("")
    if r["disagreements"]:
        L.append("Disagreements:")
        for d in r["disagreements"]:
            L.append(f"  '{d['position']}': {', '.join(d['advisors'])}")
            L += [f'    "{x}"' for x in d["reasoning"]]
        L.append("")
    if r["dependencies"]:
        L.append("Dependencies:")
        L += [f"  {d['from_advisor']}: {d['dependency']}" for d in r["dependencies"]]
        L.append("")
    if r["action_items"]:
        L.append("Actions:")
        for i, a in enumerate(r["action_items"], 1):
            L.append(f"  {i}. {a['action']} -- Owner: {a['owner']} -- By: {a['deadline'] or 'MISSING'}")
        L.append("")
    L.append("Decision point: " + r["decision_frame"]["question"])
    for o in r["decision_frame"].get("options", []):
        L.append(f"  {o['position']} ({', '.join(o['supported_by'])}); concerns: {'; '.join(o['stated_concerns']) or 'none stated'}")
    if r["findings"]:
        L += ["", "Findings:"]
        L += [f'  - {f["rule"]}: "{f["quote"]}" -> {f["fix"]}' for f in r["findings"]]
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L.append(r["verdict"] if r["verdict"] == "PASS" else r["verdict"])
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Synthesize multi-advisor contributions")
    ap.add_argument("input", nargs="?", help="JSON file with advisor contributions")
    ap.add_argument("--input", "-i", dest="input_opt", help="Same as the positional argument")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    a = ap.parse_args()
    path = a.input_opt or a.input
    if not path:
        die("no input: pass a JSON file of contributions")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError) as e:
        die(f"cannot read {path}: {e}")
    except json.JSONDecodeError as e:
        die(f"{path} is not valid JSON: {e}")
    validate(data)
    r = synthesize(data)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else format_text(r))
    sys.exit(0 if not r["findings"] else 1)


if __name__ == "__main__":
    main()
