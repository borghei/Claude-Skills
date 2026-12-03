"""Shared helpers for the infrastructure audit scripts (library module, not a command)."""

import json
import sys

TRUE_WORDS = {"true", "yes", "y", "1", "enabled", "on"}
FALSE_WORDS = {"false", "no", "n", "0", "disabled", "off"}

# Heuristic score bands (internal convention, not taken from a standard).
BANDS = [(90, "Excellent"), (80, "Good"), (70, "Fair"), (60, "Poor")]


def die(msg):
    """Unusable input: one-line message on stderr, exit 2."""
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def get_nested_value(data, dotted_key):
    """Retrieve a value from a nested dict using dot notation (None if absent)."""
    current = data
    for k in dotted_key.split("."):
        if isinstance(current, dict) and k in current:
            current = current[k]
        else:
            return None
    return current


def to_bool(value):
    """Return True/False, or None when the value is not a recognisable boolean."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        w = value.strip().lower()
        if w in TRUE_WORDS:
            return True
        if w in FALSE_WORDS:
            return False
    return None


def evaluate(value, expected):
    """Return (result, note). result is pass | fail | not_applicable.

    A missing key (or JSON null) is not_applicable, never a pass or a fail.
    Strings such as "false" are parsed, not treated as truthy.
    """
    if value is None:
        return "not_applicable", "not provided"
    if isinstance(expected, bool):
        b = to_bool(value)
        if b is None:
            return "fail", f"unrecognised value {json.dumps(value)}; expected true/false"
        return ("pass" if b == expected else "fail"), ""
    if isinstance(expected, (int, float)):
        if isinstance(value, bool):
            return "fail", f"value {json.dumps(value)} is not a number"
        try:
            return ("pass" if float(value) >= float(expected) else "fail"), ""
        except (TypeError, ValueError):
            return "fail", f"value {json.dumps(value)} is not a number"
    return ("pass" if value == expected else "fail"), ""


def describe_expected(expected):
    if isinstance(expected, bool):
        return "true" if expected else "false"
    if isinstance(expected, (int, float)):
        return f">= {expected}"
    return json.dumps(expected)


def rating(score):
    for floor, name in BANDS:
        if score >= floor:
            return name
    return "Critical"


def load_config(path):
    """Read a JSON object from path; exit 2 with one line on any problem."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        die(f"cannot read {path}: {e.strerror or e}")
    except UnicodeDecodeError:
        die(f"{path} is not UTF-8 text")
    if not text.strip():
        die(f"{path} is empty; run with --generate-template for the expected shape")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        die(f"{path} is not valid JSON ({e.msg} at line {e.lineno})")
    if not isinstance(data, dict):
        die(f"{path} must contain a JSON object, got {type(data).__name__}")
    return data


def template_from_keys(keys, extra=None):
    """Nested template with null for every control key (null = not provided, not scored)."""
    tpl = {"_description": "Fill in true/false (or a number where noted). null or a missing key means "
                           "'not provided' and the control is not scored."}
    for key in keys:
        node = tpl
        parts = key.split(".")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = None
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(tpl.get(k), dict):
            tpl[k].update(v)
        else:
            tpl[k] = v
    return tpl


def verdict_line(report, n_fail):
    if n_fail == 0:
        return "PASS: no failed controls among the controls evaluated"
    return f"FIX {n_fail} failed control{'s' if n_fail != 1 else ''}"


def render_text(report, title, group_key, group_label):
    """Compact text report: verdict, what was read, findings with quoted values and fixes."""
    m = report["audit_metadata"]
    fails = [f for f in report["findings"] if f["result"] == "fail"]
    extra = report.get("extra_findings", [])
    order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3, "Info": 4}
    fails.sort(key=lambda f: (order.get(f["severity"], 9), f["check_id"]))
    out = [verdict_line(report, len(fails) + len(extra)), "", title,
           f"Read: {m['total_controls_evaluated']} controls evaluated, "
           f"{m['total_controls_skipped']} not provided (not scored)"]
    if m.get("unrecognised_keys"):
        out.append("Unrecognised top-level keys (ignored): " + ", ".join(m["unrecognised_keys"]))
    if report["overall_score"] is None:
        out.append("Score: not assessed (no scored controls provided)")
    else:
        out.append(f"Score: {report['overall_score']}/100 ({report['overall_rating']}; "
                   "severity-weighted share of evaluated controls, internal heuristic)")
    ss = report["severity_summary"]
    out.append(f"Failures: {ss['critical_failures']} Critical, {ss['high_failures']} High, "
               f"{ss['medium_failures']} Medium, {ss['low_failures']} Low")
    out.append("")
    for f in fails:
        out.append(f"[{f['severity']}] {f['check_id']} {f['title']}")
        out.append(f"  {group_label}: {f[group_key]}; frameworks: {', '.join(f['frameworks'])}")
        out.append(f"  found: {f['config_key']} = {json.dumps(f['observed'])} (expected {f['expected']})"
                   + (f" -- {f['note']}" if f.get("note") else ""))
        out.append(f"  fix: {f['remediation']}")
    for e in extra:
        out.append(f"[{e['severity']}] {e['check_id']} {e['title']}")
        out.append(f"  found: {e['found']}")
        out.append(f"  fix: {e['fix']}")
    if fails or extra:
        out.append("")
        out.append("Next actions:")
        top = [(f["check_id"], f["remediation"]) for f in fails[:3]]
        top = [(e["check_id"], e["fix"]) for e in extra] + top
        for i, (cid, fix) in enumerate(top[:3], 1):
            out.append(f"  {i}. {cid}: {fix}")
    return "\n".join(out)
