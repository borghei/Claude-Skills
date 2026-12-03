#!/usr/bin/env python3
"""
Terraform Module Analyzer - review module structure, documentation and version pinning.

Reads a module directory (or one .tf file; --recursive walks subdirectories), reports what it
parsed, and gives each finding as file:line, the offending line and the exact text to add.
The complexity number is a heuristic with this tool's own weights, not a published metric.

Exit codes: 0 no warning-or-worse finding, 1 findings, 2 unusable input.
License: MIT
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hcl_lite import HclError, list_tf_files, parse_file  # noqa: E402

SECRET_NAME_RE = re.compile(r"password|secret|token|api_key|private_key|credential", re.I)
SNAKE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
KNOWN_SOURCES = {"aws": "hashicorp/aws", "google": "hashicorp/google", "azurerm": "hashicorp/azurerm",
                 "random": "hashicorp/random", "null": "hashicorp/null", "kubernetes": "hashicorp/kubernetes",
                 "helm": "hashicorp/helm", "archive": "hashicorp/archive", "local": "hashicorp/local",
                 "tls": "hashicorp/tls", "time": "hashicorp/time"}
SEV_RANK = {"critical": 0, "warning": 1, "info": 2}


def infer_type(attr):
    if attr is None:
        return "string"
    v = attr.value
    if v.startswith('"'):
        return "string"
    if re.fullmatch(r"-?\d+(\.\d+)?", v):
        return "number"
    if v in ("true", "false"):
        return "bool"
    if v.startswith("["):
        return "list(string)"
    if v.startswith("{"):
        return "map(string)"
    return "string"


def heuristic_complexity(n_res, n_var, n_mod, n_data, n_out):
    """0-100. Thresholds and weights are this tool's own (heuristic), not from a published source."""
    s = 30 if n_res > 25 else 20 if n_res > 15 else 10 if n_res > 8 else min(n_res, 5)
    s += 25 if n_var > 30 else 15 if n_var > 20 else 8 if n_var > 10 else min(n_var, 4)
    s += min(n_mod * 4, 20) + min(n_data * 3, 15) + min(n_out, 10)
    return min(s, 100)


def add(findings, sev, rule, path, line, evidence, message, fix):
    findings.append({"severity": sev, "rule": rule, "file": str(path), "line": line,
                     "evidence": evidence.strip(), "message": message, "fix": fix})


def analyze_module(directory, files):
    """files: list of Path; returns (result dict, unreadable list)."""
    res = {"resources": [], "data": [], "variables": [], "outputs": [], "modules": []}
    findings, unreadable = [], []
    terraform_blocks = []
    for f in files:
        try:
            blocks = parse_file(f)
        except (HclError, OSError) as e:
            unreadable.append((str(f), str(e)))
            continue
        for b in blocks:
            b.path = f
            if b.kind == "resource" and len(b.labels) == 2:
                res["resources"].append(b)
            elif b.kind == "data" and len(b.labels) == 2:
                res["data"].append(b)
            elif b.kind == "variable" and b.labels:
                res["variables"].append(b)
            elif b.kind == "output" and b.labels:
                res["outputs"].append(b)
            elif b.kind == "module" and b.labels:
                res["modules"].append(b)
            elif b.kind == "terraform":
                terraform_blocks.append(b)

    # variables
    for v in res["variables"]:
        name = v.labels[0]
        if not v.attr("description"):
            add(findings, "warning", "TF-DOC-001", v.path, v.line, v.lines[0][1],
                f"variable '{name}' has no description.",
                f'Add description = "<what {name} controls and its allowed values>" inside the block.')
        if not v.attr("type"):
            t = infer_type(v.attr("default"))
            add(findings, "warning", "TF-TYP-001", v.path, v.line, v.lines[0][1],
                f"variable '{name}' has no type constraint, so any value type is accepted.",
                f"Add type = {t}" + (" (inferred from its default)" if v.attr("default") else " (adjust to the real type)") + ".")
        if SECRET_NAME_RE.search(name):
            s = v.attr("sensitive")
            if not (s and s.literal() == "true"):
                add(findings, "warning", "TF-SEC-001", v.path, v.line, v.lines[0][1],
                    f"variable '{name}' looks like a credential but is not marked sensitive.",
                    "Add sensitive = true so its value is redacted in plan output.")
        if not SNAKE_RE.match(name):
            add(findings, "info", "TF-NAM-001", v.path, v.line, v.lines[0][1],
                f"variable '{name}' is not lower snake_case.", f"Rename to {re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')}.")

    # outputs
    for o in res["outputs"]:
        if not o.attr("description"):
            add(findings, "info", "TF-DOC-002", o.path, o.line, o.lines[0][1],
                f"output '{o.labels[0]}' has no description.",
                f'Add description = "<what {o.labels[0]} returns and who consumes it>".')

    # resources: naming and count
    for r in res["resources"]:
        if not SNAKE_RE.match(r.labels[1]):
            add(findings, "info", "TF-NAM-002", r.path, r.line, r.lines[0][1],
                f"resource name '{r.labels[1]}' is not lower snake_case.",
                f"Rename to {re.sub(r'[^a-z0-9]+', '_', r.labels[1].lower()).strip('_')} (use a moved block to avoid recreation).")
        c = r.attr("count")
        if c and re.match(r"(length\(|var\.|local\.)", c.value) and "?" not in c.value:
            add(findings, "info", "TF-CNT-001", r.path, c.line, c.text,
                f"{r.address} uses count over a collection; removing a middle item shifts indexes and recreates later items.",
                "Use for_each = { for item in <collection> : item.name => item } and key by name; keep count for 0/1 toggles.")

    # version pinning
    if res["resources"] or res["modules"]:
        has_req = any(t.attr("required_version") for t in terraform_blocks)
        if not has_req:
            add(findings, "warning", "TF-VER-001", files[0], 1, "(no terraform { required_version })",
                "No Terraform version constraint.", 'Add terraform { required_version = "~> 1.9" } (pin to the major.minor you tested).')
        providers = sorted({r.labels[0].split("_")[0] for r in res["resources"]})
        rp = {}
        for t in terraform_blocks:
            for rb in t.blocks("required_providers"):
                rp.update(rb.attrs())
        for p in providers:
            if p not in rp:
                src = KNOWN_SOURCES.get(p, f"<namespace>/{p}")
                add(findings, "warning", "TF-VER-002", files[0], 1, f"(resources use provider '{p}', not in required_providers)",
                    f"Provider '{p}' is not declared or pinned.",
                    f'Add to terraform {{ required_providers {{ {p} = {{ source = "{src}", version = "~> <tested major>.0" }} }} }}.')
        for name, a in rp.items():
            v = a.value
            m = re.search(r'version\s*=\s*"([^"]*)"', v)
            if not m:
                add(findings, "warning", "TF-VER-003", next(t.path for t in terraform_blocks), a.line, a.text,
                    f"Provider '{name}' has no version constraint.", f'Add version = "~> <tested major>.0" to {name}.')
            elif m.group(1).strip().startswith(">") and "<" not in m.group(1) and "~>" not in m.group(1):
                tp = next(t.path for t in terraform_blocks)
                add(findings, "warning", "TF-VER-003", tp, a.line, a.text,
                    f"Provider '{name}' constraint '{m.group(1)}' has no upper bound.",
                    f'Use version = "~> <tested major>.0" (or add an upper bound with ", < <next major>").')

    # module sources
    for m in res["modules"]:
        s = m.attr("source")
        src = s.literal() if s else None
        if src is None:
            continue
        local = src.startswith("./") or src.startswith("../")
        if local:
            continue
        if re.match(r"^(git::|github\.com|bitbucket\.org|git@)", src) or ".git" in src:
            if "ref=" not in src:
                add(findings, "warning", "TF-VER-004", m.path, s.line, s.text,
                    f"module '{m.labels[0]}' uses a git source with no ref, so it tracks the default branch.",
                    f'Append ?ref=<tag> to the source, e.g. "{src}?ref=v1.0.0" (use your released tag).')
        elif not m.attr("version") and re.match(r"^[\w-]+/[\w-]+/[\w-]+$", src):
            add(findings, "warning", "TF-VER-004", m.path, s.line, s.text,
                f"module '{m.labels[0]}' from the registry has no version.", 'Add version = "~> <tested major>.0".')

    n = {k: len(v) for k, v in res.items()}
    score = heuristic_complexity(n["resources"], n["variables"], n["modules"], n["data"], n["outputs"])
    if score > 80:
        add(findings, "critical", "TF-CPX-001", files[0], 1, f"complexity {score}/100",
            f"Heuristic complexity {score}/100 is above 80 ({n['resources']} resources, {n['variables']} variables).",
            "Split into focused child modules (one responsibility each) composed from a root module.")
    elif score > 60:
        add(findings, "warning", "TF-CPX-001", files[0], 1, f"complexity {score}/100",
            f"Heuristic complexity {score}/100 is above 60 ({n['resources']} resources, {n['variables']} variables).",
            "Split the largest resource group into its own module.")
    providers_all = {r.labels[0].split("_")[0] for r in res["resources"]}
    if len(providers_all) > 2:
        add(findings, "info", "TF-STR-001", files[0], 1, ", ".join(sorted(providers_all)),
            f"Module mixes {len(providers_all)} providers.", "Separate resources per provider into distinct modules.")

    findings.sort(key=lambda f: (SEV_RANK[f["severity"]], f["file"], f["line"]))
    out = {"path": str(directory), "files": [str(f) for f in files],
           "counts": n, "complexity_heuristic": score,
           "resources": [r.address for r in res["resources"]],
           "variables": [{"name": v.labels[0], "has_type": bool(v.attr("type")),
                          "has_description": bool(v.attr("description"))} for v in res["variables"]],
           "outputs": [o.labels[0] for o in res["outputs"]],
           "modules": [{"name": m.labels[0], "source": (m.attr("source").literal() if m.attr("source") else None)}
                       for m in res["modules"]],
           "data_sources": [d.address for d in res["data"]],
           "findings": findings}
    return out, unreadable


def discover_modules(root, recursive):
    if root.is_file():
        return [(root.parent, [root])] if root.suffix == ".tf" else []
    if not recursive:
        fs = list_tf_files(root, recursive=False)
        return [(root, fs)] if fs else []
    by_dir = {}
    for f in list_tf_files(root, recursive=True):
        by_dir.setdefault(f.parent, []).append(f)
    return sorted(by_dir.items())


def next_actions(modules):
    groups = {}
    for m in modules:
        for f in m["findings"]:
            if f["severity"] == "info":
                continue
            g = groups.setdefault(f["rule"], {"sev": f["severity"], "n": 0, "fix": f["fix"]})
            g["n"] += 1
    ranked = sorted(groups.items(), key=lambda kv: (SEV_RANK[kv[1]["sev"]], -kv[1]["n"]))[:3]
    return [f"{r} ({g['sev']}, {g['n']} finding(s)): {g['fix']}" for r, g in ranked]


def format_text(res):
    out = [res["verdict"], f"Read: {res['read']['modules']} module(s), {res['read']['files']} file(s), "
           f"{res['read']['resources']} resource(s), {res['read']['variables']} variable(s)"
           + (f", {len(res['read']['unreadable'])} unreadable" if res["read"]["unreadable"] else "")]
    for p, why in res["read"]["unreadable"]:
        out.append(f"  could not read {p}: {why}")
    for m in res["modules"]:
        c = m["counts"]
        out += ["", f"Module {m['path']}: {c['resources']} resources, {c['variables']} variables, {c['outputs']} outputs, "
                f"{c['modules']} module calls, {c['data']} data sources; complexity {m['complexity_heuristic']}/100 (heuristic)"]
        for f in m["findings"]:
            out += [f"  [{f['severity'].upper()}] {f['rule']} {f['file']}:{f['line']}",
                    f"    Found: {f['evidence']}", f"    Why:   {f['message']}", f"    Fix:   {f['fix']}"]
        if not m["findings"]:
            out.append("  no findings")
    if res["next_actions"]:
        out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Analyze Terraform modules for documentation, typing, version pinning and "
                                "complexity. Exit 0 clean, 1 findings (warning or worse), 2 unusable input.")
    p.add_argument("input", nargs="?", help="module directory or .tf file")
    p.add_argument("--path", "-p", dest="path", help="same as the positional argument")
    p.add_argument("--recursive", "-r", action="store_true", help="analyze every subdirectory that holds .tf files")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args()
    fmt = "json" if args.json else args.format

    target = args.path or args.input
    if not target:
        print("Error: give a module directory or .tf file", file=sys.stderr)
        return 2
    root = Path(target)
    if not root.exists():
        print(f"Error: path not found: {target}", file=sys.stderr)
        return 2
    mods = discover_modules(root, args.recursive)
    if not mods:
        hint = "" if args.recursive or root.is_file() else " (try --recursive for nested modules)"
        print(f"Error: no .tf files in {target}{hint}", file=sys.stderr)
        return 2

    results, unreadable = [], []
    for d, fs in mods:
        r, u = analyze_module(d, fs)
        unreadable += u
        if r["counts"]["resources"] + r["counts"]["variables"] + r["counts"]["outputs"] + r["counts"]["modules"] + r["counts"]["data"] or r["findings"]:
            results.append(r)
    if not results:
        why = unreadable[0] if unreadable else (target, "no resources, variables, outputs or modules found")
        print(f"Error: nothing analyzable in {target}: {why[0]}: {why[1]}", file=sys.stderr)
        return 2

    actionable = sum(1 for m in results for f in m["findings"] if f["severity"] != "info")
    infos = sum(1 for m in results for f in m["findings"] if f["severity"] == "info")
    verdict = (f"FIX {actionable} issue{'s' if actionable != 1 else ''}" if actionable else "PASS") + \
              (f" ({infos} informational)" if infos else "")
    tot = lambda k: sum(m["counts"][k] for m in results)  # noqa: E731
    res = {"verdict": verdict,
           "read": {"modules": len(results), "files": sum(len(m["files"]) for m in results), "resources": tot("resources"),
                    "variables": tot("variables"), "unreadable": unreadable},
           "modules": results, "next_actions": next_actions(results)}
    print(json.dumps(res, indent=2) if fmt == "json" else format_text(res))
    return 1 if actionable else 0


if __name__ == "__main__":
    sys.exit(main())
