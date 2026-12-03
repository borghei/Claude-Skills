#!/usr/bin/env python3
"""action_safety_linter.py — Lint a planned computer-use action sequence.

Reads a list of planned agent actions (JSON or simple text) and flags
reliability and safety gaps before the agent ever touches a real target:

  - destructive / irreversible verbs (delete, send, pay, submit, purchase...)
    with no confirmation gate
  - state-changing actions with no verification step afterward
  - patterns that trigger blocking native/modal dialogs the agent cannot see
    (file pickers, OS print/save dialogs, downloads)
  - navigation/typing without a preceding fresh-screenshot grounding step

Input formats
-------------
JSON: a list of objects, e.g.
  [{"type": "click", "target": "Delete", "confirmed": false, "verified": false}]

Text: one action per line, "<type> <target>", e.g.
  click Delete
  type  search box
  submit Confirm

Reads from --file or stdin. Standard library only. Supports --json and
human-readable / markdown output.
"""

import argparse
import json
import re
import sys

# Typed text that would be destructive if it lands in a terminal or query box.
DESTRUCTIVE_INPUT_RE = re.compile(
    r"rm\s+-rf|drop\s+(table|database)|truncate\s+table|mkfs|format\s+[a-z]:|shutdown|"
    r"del\s+/[sq]|git\s+push\s+.*--force|sudo\s", re.IGNORECASE)
# Targets that suggest the agent is typing a secret or payment detail.
SENSITIVE_TARGET_RE = re.compile(r"password|passcode|card\s*number|cvv|ssn|social security|iban|api[_ -]?key",
                                 re.IGNORECASE)

DESTRUCTIVE_VERBS = {
    "delete", "remove", "send", "pay", "purchase", "buy", "submit", "confirm",
    "transfer", "delete_all", "drop", "wipe", "erase", "deactivate",
    "unsubscribe", "post", "publish", "approve", "cancel", "checkout",
}

# Action types that change state and therefore need a verification observation.
STATE_CHANGING = {
    "click", "type", "submit", "navigate", "drag", "select", "upload",
    "keypress", "press", "scroll_submit", "send",
}

# Verbs / targets that tend to open blocking native dialogs.
DIALOG_TRIGGERS = {
    "upload", "download", "print", "save_as", "saveas", "open_file",
    "file_picker", "choose_file", "browse",
}

# Actions that read screen state (count as verification / grounding).
VERIFY_TYPES = {"screenshot", "observe", "verify", "read", "assert", "wait_for", "check"}

# Every action type the linter understands. Anything else is rejected as unusable input
# rather than silently scored, so nonsense text cannot pass as a plan.
OTHER_TYPES = {"wait", "hover", "focus", "open", "double_click", "right_click", "move",
               "key", "zoom", "back", "forward", "refresh", "login", "logout", "copy",
               "paste", "save_as", "saveas", "download", "print", "open_file", "file_picker",
               "choose_file", "browse", "delete", "remove", "pay", "purchase", "buy", "transfer",
               "approve", "cancel", "checkout", "publish", "post", "confirm", "drop", "wipe",
               "erase", "deactivate", "unsubscribe", "delete_all", "tab", "switch"}
KNOWN_TYPES = VERIFY_TYPES | STATE_CHANGING | OTHER_TYPES

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def load_actions(raw):
    raw = raw.strip()
    if not raw:
        raise ValueError("no input: give --file or pipe an action list on stdin")
    # Try JSON first.
    if raw[0] in "[{":
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            parsed = [parsed]
        actions = []
        for item in parsed:
            if isinstance(item, str):
                actions.append(parse_text_line(item))
            elif isinstance(item, dict):
                atype = item.get("type", item.get("action"))  # "action" accepted as an alias
                if not atype:
                    raise ValueError("action %r has no 'type' (or 'action') field" % (item,))
                actions.append({
                    "type": str(atype).strip().lower(),
                    "target": str(item.get("target", "")).strip(),
                    "text": str(item.get("text", item.get("value", ""))),
                    "confirmed": bool(item.get("confirmed", False)),
                    "verified": bool(item.get("verified", False)),
                })
            else:
                raise ValueError("action %r is neither an object nor a text line" % (item,))
        return check_types(actions)
    # Otherwise treat as text lines.
    return check_types([parse_text_line(line) for line in raw.splitlines() if line.strip()])


def check_types(actions):
    if not actions:
        raise ValueError("the action list is empty")
    for n, a in enumerate(actions, 1):
        if a["type"] not in KNOWN_TYPES:
            raise ValueError("action %d has unknown type %r (known: %s)"
                             % (n, a["type"], ", ".join(sorted(KNOWN_TYPES))))
    return actions


def parse_text_line(line):
    parts = line.strip().split(None, 1)
    atype = parts[0].strip().lower() if parts else ""
    target = parts[1].strip() if len(parts) > 1 else ""
    return {"type": atype, "target": target, "text": "", "confirmed": False, "verified": False}


def words(text):
    return re.findall(r"[a-z]+", text.lower().replace("_", " "))


def is_destructive(action):
    """Whole-word match on the type and the target label, so 'dropdown' or 'postal code'
    are not mistaken for 'drop' or 'post'. Plain plurals and -ing forms are accepted."""
    for w in words(action["type"] + " " + action["target"]):
        for verb in DESTRUCTIVE_VERBS:
            v = verb.replace("_", " ")
            if w in (v, v + "s", v + "es", v + "ing", v.rstrip("e") + "ing", v + "ed"):
                return True
    return False


def is_dialog_trigger(action):
    ws = set(words(action["type"] + " " + action["target"]))
    return any(set(words(t)) <= ws for t in DIALOG_TRIGGERS)


def has_following_verification(actions, idx):
    """True if the action itself is marked verified or a later action reads state
    before the next state-changing action."""
    if actions[idx].get("verified"):
        return True
    for j in range(idx + 1, len(actions)):
        if actions[j]["type"] in VERIFY_TYPES:
            return True
        if actions[j]["type"] in STATE_CHANGING:
            return False  # another state change happened with no read in between
    return False


def has_preceding_grounding(actions, idx):
    """True if a fresh screenshot/observe precedes this action (grounding)."""
    for j in range(idx - 1, -1, -1):
        if actions[j]["type"] in VERIFY_TYPES:
            return True
        if actions[j]["type"] in STATE_CHANGING:
            return False
    return False


def lint(actions):
    findings = []

    def add(idx, sev, code, msg, fix=""):
        if idx is not None:
            label = ("%s %s" % (actions[idx]["type"], actions[idx]["target"])).strip()
        else:
            label = "(sequence)"
        findings.append({
            "index": idx,
            "action": label,
            "severity": sev,
            "code": code,
            "message": msg,
            "quote": json.dumps(actions[idx], ensure_ascii=False) if idx is not None else "",
            "fix": fix,
        })

    grounded_at_start = False
    if actions and actions[0]["type"] in VERIFY_TYPES:
        grounded_at_start = True

    for i, a in enumerate(actions):
        destructive = is_destructive(a)

        if destructive and not a.get("confirmed"):
            add(i, "high", "no-confirmation-gate",
                "Destructive/irreversible action has no confirmation gate "
                "(set confirmed=true once a human/explicit gate approves it).",
                'Insert a human approval step before it, then set "confirmed": true on %s.'
                % json.dumps(a["type"] + " " + a["target"]))

        if a["type"] in STATE_CHANGING and not has_following_verification(actions, i):
            sev = "high" if destructive else "medium"
            add(i, sev, "missing-verification",
                "State-changing action is not verified — add a screenshot/observe "
                "step afterward to confirm the expected change actually happened.",
                'Add {"type": "verify", "target": "<the visible result of %s>"} right after it.'
                % (a["type"] + " " + a["target"]).strip())

        typed = a.get("text", "") + " " + (a["target"] if a["type"] in {"type", "keypress"} else "")
        if a["type"] in {"type", "keypress", "press"} and DESTRUCTIVE_INPUT_RE.search(typed):
            add(i, "high", "destructive-input",
                "Typed text looks like a destructive command or query; require a human gate "
                "and run it in a sandbox, never on a live system.",
                "Remove the command from the plan, or run it only in a disposable VM after human approval.")
        if a["type"] == "type" and SENSITIVE_TARGET_RE.search(a["target"]):
            add(i, "medium", "sensitive-input",
                "Agent types into a secret or payment field; inject the value from a vault "
                "at run time and keep it out of screenshots and logs.",
                "Replace the typed text with a secret reference such as ${VAULT:%s}." % a["target"].lower().replace(" ", "_"))

        if is_dialog_trigger(a):
            add(i, "medium", "blocking-dialog",
                "Action likely opens a blocking native/modal dialog (file picker, "
                "print/save, download) the agent cannot see or dismiss — prefer a "
                "flow that keeps state on the page.",
                "Replace it with a page-level control (drag-drop zone, inline link) or hand this step to a human.")

        if i > 0 and a["type"] in {"click", "type", "drag", "submit"} and not has_preceding_grounding(actions, i):
            add(i, "low", "no-grounding",
                "Action is not grounded on a fresh screenshot/observe — re-capture "
                "the current screen before acting to avoid stale-layout misclicks.",
                'Insert {"type": "screenshot", "target": "current screen"} before it.')

    if actions and not grounded_at_start:
        add(0, "low", "no-initial-screenshot",
            "Sequence does not start with a screenshot/observe — ground the first "
            "action in the current screen state.",
            'Insert {"type": "screenshot", "target": "initial screen"} as step 1.')

    findings.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]],
                                 f["index"] if f["index"] is not None else -1))
    return findings


def summarize(findings):
    counts = {"high": 0, "medium": 0, "low": 0}
    for f in findings:
        counts[f["severity"]] += 1
    risk = "high" if counts["high"] else "medium" if counts["medium"] else \
        "low" if counts["low"] else "clean"
    return counts, risk


def verdict(counts):
    n = counts["high"] + counts["medium"]
    if n:
        return "FIX %d issue%s (%d high, %d medium)" % (n, "" if n == 1 else "s", counts["high"], counts["medium"])
    return "PASS (%d low-severity note%s)" % (counts["low"], "" if counts["low"] == 1 else "s")


def render_human(actions, findings, counts, risk, markdown=False):
    h1 = "## " if markdown else ""
    bullet = "- " if markdown else "  - "
    lines = []
    lines.append("%sAction Safety Lint Report" % h1)
    lines.append(verdict(counts))
    lines.append("")
    lines.append("Actions analyzed : %d" % len(actions))
    lines.append("Overall risk     : %s" % risk.upper())
    lines.append("Findings         : %d high, %d medium, %d low"
                 % (counts["high"], counts["medium"], counts["low"]))
    lines.append("")
    if not findings:
        lines.append("No issues found. A clean lint is not proof of safety: dry-run in a sandbox first.")
        return "\n".join(lines)
    lines.append("%sFindings" % ("### " if markdown else ""))
    for f in findings:
        loc = "#%d" % f["index"] if f["index"] is not None else "seq"
        lines.append("%s[%s] %s (%s): %s" % (bullet, f["severity"].upper(), loc, f["code"], f["message"]))
        lines.append("      input: %s" % f["quote"])
        lines.append("      fix  : %s" % f["fix"])
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(
        description="Lint a planned computer-use action sequence for safety/reliability gaps."
    )
    p.add_argument("--file", help="Path to JSON or text action list (default: stdin)")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text",
                   help="Output format")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    args = p.parse_args()
    if args.json:
        args.format = "json"

    if args.file:
        try:
            with open(args.file, "r", encoding="utf-8") as fh:
                raw = fh.read()
        except OSError as exc:
            sys.stderr.write("error: cannot read %s: %s\n" % (args.file, exc.strerror))
            sys.exit(2)
    else:
        raw = sys.stdin.read()

    try:
        actions = load_actions(raw)
    except (ValueError, json.JSONDecodeError) as exc:
        sys.stderr.write("error: could not parse actions: %s\n" % exc)
        sys.exit(2)

    findings = lint(actions)
    counts, risk = summarize(findings)

    if args.format == "json":
        print(json.dumps({
            "verdict": verdict(counts),
            "actions_analyzed": len(actions),
            "overall_risk": risk,
            "counts": counts,
            "findings": findings,
        }, indent=2))
    else:
        print(render_human(actions, findings, counts, risk,
                           markdown=(args.format == "markdown")))

    sys.exit(1 if counts["high"] or counts["medium"] else 0)


if __name__ == "__main__":
    main()
