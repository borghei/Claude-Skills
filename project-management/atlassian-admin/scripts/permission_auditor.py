#!/usr/bin/env python3
"""Permission Auditor - audit an Atlassian access export for security gaps.

Reads a JSON export (see --example). Every finding quotes the offending value
and gives the setting to change. A setting that is absent from the file is
listed under "not assessed", never treated as off. No score is produced: the
findings are the result.

Usage:
    python3 permission_auditor.py config.json
    python3 permission_auditor.py --config config.json --format json
    python3 permission_auditor.py --example
    cat file.json | python3 permission_auditor.py -

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import math
import sys

WRITE_PERMS = {"edit", "create", "delete", "admin", "write", "manage"}
ADMIN_FLOOR = 5  # internal heuristic: max(5, 1% of users); not an Atlassian rule


class BadInput(Exception):
    pass


def load(path):
    try:
        if path == "-":
            data = json.load(sys.stdin)
        else:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
    except OSError as exc:
        raise BadInput(f"cannot read {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise BadInput(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict):
        raise BadInput("top level must be a JSON object (see --example)")
    if not any(k in data for k in ("global_settings", "users", "projects")):
        raise BadInput("none of 'global_settings', 'users', 'projects' present (see --example)")
    if "global_settings" in data and not isinstance(data["global_settings"], dict):
        raise BadInput("'global_settings' must be an object")
    for key in ("users", "projects"):
        if key in data:
            if not isinstance(data[key], list) or any(not isinstance(x, dict) for x in data[key]):
                raise BadInput(f"'{key}' must be a list of objects")
    for i, p in enumerate(data.get("projects", [])):
        if "group_permissions" in p and not isinstance(p["group_permissions"], dict):
            raise BadInput(f"projects[{i}].group_permissions must be an object")
        if "individual_permissions" in p and not isinstance(p["individual_permissions"], list):
            raise BadInput(f"projects[{i}].individual_permissions must be a list")
    gs, us, ps = data.get("global_settings"), data.get("users"), data.get("projects")
    if not (gs or us or ps):
        raise BadInput("nothing to assess: 'global_settings', 'users' and 'projects' are all empty (see --example)")
    return data


def audit(data):
    gs = data.get("global_settings", {})
    users = data.get("users", [])
    projects = data.get("projects", [])
    findings, not_assessed = [], []

    def add(id_, sev, where, found, fix, details=None):
        f = {"id": id_, "severity": sev, "where": where, "found": found, "fix": fix}
        if details:
            f["details"] = details
        findings.append(f)

    settings = [
        ("mfa_enforced", "GLOBAL-MFA", "Critical", "Two-step verification is not enforced",
         "admin.atlassian.com > Security > Authentication policies > enable two-step verification enforcement."),
        ("sso_enabled", "GLOBAL-SSO", "High", "SSO is not configured",
         "admin.atlassian.com > Security > Identity providers > connect your SAML IdP and attach a policy."),
        ("audit_logging", "GLOBAL-AUDIT", "High", "Audit logging is off",
         "Turn on audit log retention (Premium/Enterprise: admin.atlassian.com > Security > Audit log) and export to your SIEM."),
    ]
    for key, id_, sev, msg, fix in settings:
        if key not in gs:
            not_assessed.append(f"global_settings.{key}")
        elif gs[key] is not True:
            add(id_, sev, "global_settings", f"{msg} (\"{key}\": {json.dumps(gs[key])})", fix)

    def uname(u):
        return u.get("email") or u.get("name") or "unknown user"

    admins = [u for u in users if u.get("role") == "admin"]
    limit = max(ADMIN_FLOOR, math.ceil(len(users) * 0.01))
    if users and len(admins) > limit:
        add("USER-ADMIN-COUNT", "High", "users",
            f"{len(admins)} org admins out of {len(users)} users (limit {limit} = max({ADMIN_FLOOR}, 1% of users), internal heuristic)",
            f"Demote at least {len(admins) - limit} admin(s) to a project-level or app-specific role; keep break-glass admins only.",
            [uname(u) for u in admins])

    no_mfa = [u for u in admins if u.get("mfa_enabled") is False]
    unknown_mfa = [u for u in admins if "mfa_enabled" not in u]
    if no_mfa:
        add("USER-ADMIN-NO-MFA", "Critical", "users", f"{len(no_mfa)} admin(s) with \"mfa_enabled\": false",
            "Require two-step verification for each listed admin, or suspend them until enrolled.",
            [uname(u) for u in no_mfa])
    if unknown_mfa:
        not_assessed.append(f"mfa_enabled for {len(unknown_mfa)} admin(s)")

    stale = [u for u in users if u.get("status") == "inactive" and u.get("has_access") is True]
    if stale:
        add("USER-STALE", "Medium", "users",
            f"{len(stale)} user(s) with \"status\": \"inactive\" and \"has_access\": true",
            "Deactivate each listed account in admin.atlassian.com > Directory > Users, or remove its product access.",
            [uname(u) for u in stale])
    if any("has_access" not in u and u.get("status") == "inactive" for u in users):
        not_assessed.append("has_access for inactive users")

    for i, p in enumerate(projects):
        pn = p.get("name") or f"projects[{i}]"
        ind = p.get("individual_permissions") or []
        if ind:
            add("PROJ-INDIVIDUAL", "High", pn, f"{len(ind)} individual grant(s): {', '.join(map(str, ind))}",
                f"In the permission scheme for {pn}, replace each user grant with a group grant, then delete the user entries.", ind)
        if p.get("public_access") is True:
            add("PROJ-PUBLIC", "Medium", pn, "\"public_access\": true (visible to all authenticated users)",
                f"Set browse access on {pn} to the specific groups that need it, unless open access is documented as intended.")
        for g, perms in (p.get("group_permissions") or {}).items():
            if g.strip().lower() == "everyone":
                w = sorted(x for x in (perms if isinstance(perms, list) else []) if str(x).lower() in WRITE_PERMS)
                if w:
                    add("PROJ-EVERYONE-WRITE", "High", pn,
                        f"group \"{g}\" holds write permissions: {', '.join(w)}",
                        f"Remove {', '.join(w)} from \"{g}\" on {pn}; grant them to the owning team group instead.")

    order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    findings.sort(key=lambda f: order[f["severity"]])
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in order}
    n = len(findings)
    actions = []
    seen = set()
    for f in findings:
        if f["fix"] not in seen and len(actions) < 3:
            seen.add(f["fix"])
            actions.append(f"[{f['severity']}] {f['fix']}")
    return {
        "organization": data.get("organization"),
        "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
        "read": {"users": len(users), "projects": len(projects), "global_settings": len(gs)},
        "not_assessed": not_assessed, "severity_counts": counts,
        "findings": findings, "next_actions": actions}


def print_report(r):
    print(f"Permission Audit: {r['organization'] or '(unnamed)'}")
    rd = r["read"]
    print(f"Read {rd['users']} user(s), {rd['projects']} project(s), {rd['global_settings']} global setting(s)")
    if r["not_assessed"]:
        print("Not assessed (absent from file): " + "; ".join(r["not_assessed"]))
    for f in r["findings"]:
        print(f"\n[{f['severity']}] {f['id']} ({f['where']})\n  Found: {f['found']}\n  Fix:   {f['fix']}")
        if f.get("details"):
            print("  Items: " + ", ".join(map(str, f["details"][:8])))
    if r["next_actions"]:
        print("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


EXAMPLE = {
    "organization": "Acme Corp",
    "global_settings": {"mfa_enforced": False, "sso_enabled": True, "audit_logging": True},
    "users": [{"name": "Alice", "role": "admin", "status": "active", "mfa_enabled": True, "has_access": True},
              {"name": "Carol", "role": "user", "status": "inactive", "mfa_enabled": False, "has_access": True}],
    "projects": [{"name": "PROJ-B", "public_access": True, "individual_permissions": ["carol@acme.com"],
                  "group_permissions": {"Everyone": ["view", "edit"], "admins": ["admin"]}}]}


def main():
    ap = argparse.ArgumentParser(description="Audit an Atlassian permissions export for security gaps.")
    ap.add_argument("input", nargs="?", help="permissions JSON file")
    ap.add_argument("--config", dest="config", help="permissions JSON file (same as positional)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--example", action="store_true", help="print the input shape and exit")
    a = ap.parse_args()
    if a.example:
        print(json.dumps(EXAMPLE, indent=2))
        return 0
    path = a.config or a.input
    if not path:
        raise BadInput("no input file given (use --example to see the format)")
    r = audit(load(path))
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BadInput as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
