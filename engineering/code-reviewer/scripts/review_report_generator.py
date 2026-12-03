#!/usr/bin/env python3
"""Review Report Generator

Merges a pr_analyzer.py result and a code_quality_checker.py result into one review report with a
verdict, grounded findings (file:line, quoted line, fix) and at most three next actions.

Usage:
    python3 review_report_generator.py --pr-analysis pr.json --quality-analysis quality.json
    python3 review_report_generator.py path/to/repo --format markdown --output review.md

Give pre-computed JSON (the --format json output of the two tools) or a repository/directory path,
in which case the missing analyses are run for you (pr_analyzer on base...HEAD, quality on the tree).

Verdict (counts, no score): any critical -> block; any high -> request_changes; any medium or low ->
approve_with_suggestions; none -> approve.
Exit codes: 0 approve, 1 anything else, 2 unusable input (nothing could be analysed, unreadable JSON).
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SEV_ORDER = ["critical", "high", "medium", "low"]
HERE = Path(__file__).parent


def die(msg: str) -> None:
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def load_json(path: str, label: str) -> Dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        die(f"{label} file not found: {path}")
    except (OSError, ValueError) as exc:
        die(f"{label} file is not valid JSON: {path} ({exc})")
    if not isinstance(data, dict) or data.get("status") not in ("analyzed", "no_changes", "unusable"):
        die(f"{label} file does not look like tool output (missing 'status'): {path}")
    if data["status"] == "analyzed":
        key = "risks" if label.startswith("PR") else "findings"
        want = dict if key == "risks" else list
        if not isinstance(data.get(key), want):
            die(f"{label} file has status 'analyzed' but no valid '{key}' field: {path}")
    return data


def run_tool(script: str, args: List[str]) -> Dict:
    try:
        r = subprocess.run([sys.executable, str(HERE / script)] + args + ["--format", "json"],
                           capture_output=True, text=True, timeout=300)
        return json.loads(r.stdout) if r.stdout.strip() else {"status": "unusable", "message": r.stderr.strip() or "no output"}
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"status": "unusable", "message": str(exc)}


def flatten(pr: Optional[Dict], quality: Optional[Dict]) -> List[Dict]:
    out: List[Dict] = []
    if pr and pr.get("status") == "analyzed":
        for sev in SEV_ORDER:
            for r in pr["risks"].get(sev, []):
                out.append({"source": "pr_analyzer", "severity": sev, "rule": r["rule"], "file": r["file"],
                            "line": r.get("line"), "quote": r.get("quote", ""), "message": r["message"], "fix": r["fix"]})
    if quality and quality.get("status") == "analyzed":
        for f in quality["findings"]:
            sev = "high" if f["severity"] == "high" else f["severity"]
            out.append({"source": "code_quality_checker", "severity": sev, "rule": f["type"], "file": f["file"],
                        "line": f.get("line"), "quote": f.get("quote", ""), "message": f["message"], "fix": f["fix"]})
    out.sort(key=lambda x: (SEV_ORDER.index(x["severity"]), x["file"], x["line"] or 0))
    return out


def verdict_for(counts: Dict[str, int]) -> Tuple[str, str]:
    if counts["critical"]:
        return "block", f"{counts['critical']} critical finding(s) must be fixed before merge"
    if counts["high"]:
        return "request_changes", f"{counts['high']} high-severity finding(s) need changes"
    if counts["medium"] or counts["low"]:
        return "approve_with_suggestions", f"{counts['medium']} medium and {counts['low']} low finding(s); none blocking"
    return "approve", "no findings from the analyses that ran"


def next_actions(findings: List[Dict]) -> List[Dict]:
    groups: Dict[str, Dict] = {}
    for f in findings:
        g = groups.setdefault(f["rule"], {"rule": f["rule"], "severity": f["severity"], "count": 0, "fix": f["fix"], "files": []})
        g["count"] += 1
        if f["file"] not in g["files"]:
            g["files"].append(f["file"])
    ranked = sorted(groups.values(), key=lambda g: (SEV_ORDER.index(g["severity"]), -g["count"]))
    return [{"priority": f"P{min(i, 2)}", **g, "files": g["files"][:3]} for i, g in enumerate(ranked[:3])]


def build(pr: Optional[Dict], quality: Optional[Dict], not_run: List[str], target: str) -> Dict:
    findings = flatten(pr, quality)
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEV_ORDER}
    verdict, why = verdict_for(counts)
    ran = [n for n, d in (("pr_analyzer", pr), ("code_quality_checker", quality)) if d and d.get("status") == "analyzed"]
    report = {"status": "analyzed", "target": target,
              "summary": {"verdict": verdict, "rationale": why, "issue_counts": counts,
                          "analyses_run": ran, "analyses_not_run": not_run,
                          "partial": bool(not_run)},
              "findings": findings, "next_actions": next_actions(findings)}
    if pr and pr.get("status") == "analyzed":
        report["pr_summary"] = pr["summary"]
        report["review_order"] = pr.get("review_order", [])
    if quality and quality.get("status") == "analyzed":
        report["quality_read"] = quality["read"]
    return report


def render_text(r: Dict) -> str:
    s = r["summary"]
    head = f"VERDICT: {s['verdict'].upper()}  ({s['rationale']})"
    out = [f"CODE REVIEW REPORT  target: {r['target']}", head,
           "Analyses run: " + (", ".join(s["analyses_run"]) or "none")]
    if s["analyses_not_run"]:
        out.append("PARTIAL: not run: " + "; ".join(s["analyses_not_run"]))
    out.append("Findings: " + ", ".join(f"{s['issue_counts'][k]} {k}" for k in SEV_ORDER))
    for f in r["findings"][:30]:
        loc = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
        out += [f"[{f['severity'].upper()}] {loc}  {f['rule']}: {f['message']}", f"    > {f['quote']}", f"    fix: {f['fix']}"]
    if len(r["findings"]) > 30:
        out.append(f"... {len(r['findings']) - 30} more in --format json")
    if r["next_actions"]:
        out.append("Next actions:")
        out += [f"  {i}. [{a['priority']}] {a['fix']} ({a['rule']} x{a['count']}: {', '.join(a['files'])})" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def render_markdown(r: Dict) -> str:
    s = r["summary"]
    o = ["# Code Review Report", "", f"**Target:** `{r['target']}`", f"**Verdict:** {s['verdict'].replace('_', ' ').upper()}: {s['rationale']}",
         f"**Analyses run:** {', '.join(s['analyses_run']) or 'none'}"]
    if s["analyses_not_run"]:
        o.append("**Partial:** not run: " + "; ".join(s["analyses_not_run"]))
    o += ["", "| Severity | Count |", "|---|---|"] + [f"| {k} | {s['issue_counts'][k]} |" for k in SEV_ORDER]
    if r["next_actions"]:
        o += ["", "## Next actions", ""]
        o += [f"{i}. **[{a['priority']}]** {a['fix']} (`{a['rule']}` x{a['count']})" for i, a in enumerate(r["next_actions"], 1)]
    if r["findings"]:
        o += ["", "## Findings", ""]
        for f in r["findings"]:
            loc = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
            o += [f"- **{f['severity']}** `{loc}` {f['rule']}: {f['message']}", f"  - quote: `{f['quote']}`", f"  - fix: {f['fix']}"]
    if r.get("review_order"):
        o += ["", "## Suggested review order", ""] + [f"{i}. `{p}`" for i, p in enumerate(r["review_order"][:10], 1)]
    return "\n".join(o)


def main() -> None:
    ap = argparse.ArgumentParser(description="Merge PR analysis and code-quality results into a review report")
    ap.add_argument("repo_path", nargs="?", default=None, help="repository or source directory; runs the analyses not supplied as JSON")
    ap.add_argument("--pr-analysis", help="pr_analyzer.py --format json output")
    ap.add_argument("--quality-analysis", help="code_quality_checker.py --format json output")
    ap.add_argument("--base", default="main", help="base ref for the automatic PR analysis (default: main)")
    ap.add_argument("--format", "-f", choices=["text", "markdown", "json"], default="text", help="output format (default: text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", "-o", help="write the report to this file")
    args = ap.parse_args()

    if not (args.repo_path or args.pr_analysis or args.quality_analysis):
        args.repo_path = "."
    pr = load_json(args.pr_analysis, "PR analysis") if args.pr_analysis else None
    quality = load_json(args.quality_analysis, "quality analysis") if args.quality_analysis else None
    target = args.repo_path
    not_run: List[str] = []
    if target:
        if not Path(target).exists():
            die(f"path does not exist: {target}")
        if pr is None:
            pr = run_tool("pr_analyzer.py", [target, "--base", args.base])
        if quality is None:
            quality = run_tool("code_quality_checker.py", [target])
    for name, d in (("pr_analyzer", pr), ("code_quality_checker", quality)):
        if d is not None and d.get("status") != "analyzed":
            not_run.append(f"{name} ({d.get('message', d.get('status'))})")
    if not any(d and d.get("status") == "analyzed" for d in (pr, quality)):
        print("BLOCKED: nothing could be analysed: " + ("; ".join(not_run) or "no input"), file=sys.stderr)
        sys.exit(2)
    report = build(pr, quality, not_run, target or args.pr_analysis or args.quality_analysis)
    fmt = "json" if args.json else args.format
    out = json.dumps(report, indent=2) if fmt == "json" else render_markdown(report) if fmt == "markdown" else render_text(report)
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
        print(f"report written to {args.output}")
    else:
        print(out)
    sys.exit(0 if report["summary"]["verdict"] == "approve" else 1)


if __name__ == "__main__":
    main()
