---
name: atlassian-admin
description: >
  Plans and audits Atlassian Cloud or Data Center administration: users, SSO,
  permissions, licences and instance health. Use when onboarding or offboarding users,
  auditing access, cutting licence cost or planning a DC exit.
license: MIT + Commons Clause
metadata:
  version: 1.0.1
  author: borghei
  category: project-management
  domain: atlassian
  updated: 2026-11-08
  tags: [atlassian, jira, confluence, administration, permissions]
---
# Atlassian Administrator Expert

System administrator with deep expertise in Atlassian Cloud/Data Center management, user provisioning, security, integrations, and org-wide configuration and governance.

## Core Capabilities

- **User & access management** — provision/deprovision users, manage groups, configure SSO/SAML, implement RBAC, audit access
- **Product administration** — Jira global settings and schemes, Confluence templates/blueprints, performance optimization, health monitoring, upgrades
- **Security & compliance** — security policies, IP allowlisting and 2FA, API token/webhook management, security audits, GDPR/SOC 2 compliance
- **Integration & automation** — org-wide integrations (Slack, GitHub, Teams), marketplace app/license management, enterprise automation, identity-provider SSO

## Data Center End of Life (as of September 2026)

Atlassian is retiring Data Center ([official timeline](https://www.atlassian.com/licensing/data-center-end-of-life)):

| Date (23:59 PST) | Milestone |
|------------------|-----------|
| 30 Mar 2026 | New Data Center subscriptions no longer sold to **new** customers |
| 30 Mar 2028 | Existing customers can no longer buy new DC subscriptions or expansions (more users, new apps) |
| 28 Mar 2029 | End of life: DC subscriptions expire and instances become **read-only** |

Until end of life Atlassian provides technical support, critical security fixes and cloud connectors. Exceptions: **Bitbucket Data Center is not retired** (existing customers get a hybrid DC + Cloud license); government customers get FedRAMP High / IL5 cloud environments before EOL; extended maintenance is available only by exception. Jira, Jira Service Management, Confluence, Bamboo and Crowd follow the standard timeline.

**What this means for your plan:** treat 30 Mar 2028 as the real deadline -- after it you cannot add seats or apps, so growth stalls on DC. Size headcount growth to that date, start the Cloud migration assessment now (app parity, data residency, compliance scope, identity/SCIM), and target cut-over well before 28 Mar 2029 with read-only archives as the fallback. If you rely on an exception, get it confirmed in writing from Atlassian.

## When to Use

- Onboarding or offboarding users and reassigning their owned content
- Designing or auditing Jira/Confluence permission schemes and groups
- Configuring SSO/SAML, SCIM provisioning, or org security policies
- Evaluating, installing, or governing marketplace apps
- Optimizing system performance, planning backups, or running DR drills
- Setting org-wide governance, naming conventions, and change management

## Clarify First

What most shapes this skill's output is the deployment type, the plan tier and the scope of the admin change. Settle the inputs below before producing anything. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Cloud or Data Center:** admin screens, backup options and provisioning differ between them. On Data Center, the end-of-life dates above can turn a configuration question into a migration question.
- **Plan tier and identity provider:** Free, Standard, Premium and Enterprise unlock different controls. Data residency and advanced audit logs need Premium or Enterprise, and SCIM provisioning depends on how much of SCIM 2.0 the IdP supports.
- **Scope and blast radius:** a single group change is low risk. Org-wide permission schemes and bulk operations need a change record with a JQL preview, backup and rollback plan. Project-level configuration belongs to `jira-expert/`.
- **Compliance drivers:** SOC 2, ISO 27001 or GDPR obligations decide how strict the admin count, authentication policies and audit logging need to be.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflow

1. Settle the Clarify First inputs, then pick the procedure in `references/administration-playbook.md`.
2. Measure before changing: run the tool that matches the request (below) on an export from the admin console.
3. For any bulk or org-wide change, write the change record (JQL preview, sample check, backup, rollback) before running it.
4. Done when the tool's findings are either fixed or accepted in writing with an owner, and a re-run shows the change.

## Tools

Each tool reads one JSON export (positional path, or the legacy `--usage` / `--config` / `--health`).
`--example` prints the input shape; `--format text|json` (`--json` is an alias).
Samples ship in `assets/`: `sound_*` (exit 0), `flawed_*` (exit 1), `malformed_*` (exit 2).
Missing fields are listed as "not assessed", never defaulted. The 90-day, 70% and threshold figures are
internal heuristics, not Atlassian rules, and each finding says so.

```bash
python3 project-management/atlassian-admin/scripts/license_analyzer.py project-management/atlassian-admin/assets/flawed_license_usage.json
python3 project-management/atlassian-admin/scripts/permission_auditor.py project-management/atlassian-admin/assets/flawed_permissions.json
python3 project-management/atlassian-admin/scripts/system_health_checker.py project-management/atlassian-admin/assets/flawed_health.json
```

Real output of the last command (trimmed):

```text
System Health: Acme Corp  (2 product(s))
  [WARNING] Jira
    storage             76.0%  WARNING
    api_rate            72.0%  WARNING
    response_time      1200ms  OK
    error_rate           0.3%  OK
...
    automation          20.0%  OK

[Medium] HEALTH-STORAGE (Jira)
...
FIX 3 issues
```

| Tool | What it does |
|------|--------------|
| `license_analyzer.py` | Inactive (over 90 days) and never-active seats, each with the user and the removal step; recoverable cost when `cost_per_user_month` is given. "As of" is the file's `as_of`, else its latest `last_active`. Give `licenses_in_use` from the admin console: without it, a user list under half the licence count is flagged as partial and no downsize is suggested |
| `permission_auditor.py` | Findings (no score): MFA not enforced, SSO/audit logging off, admins without MFA, too many admins, inactive users with access, individual grants, public projects, `everyone` with write access |
| `system_health_checker.py` | Storage, API rate, response time, error rate and automation-allowance usage against warning/critical thresholds |

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | No findings (`PASS`) |
| 1 | Findings (`FIX n issues`); each has the quoted input value and a fix |
| 2 | Unusable input: missing file, invalid JSON, wrong shape, empty `{}` (one-line `error:` on stderr) |

## Anti-Patterns

### Admin rights as the default
**Mistake:** Dozens of users hold org or site admin "because they sometimes need to change things."
**Why it happens:** Granting admin is faster than working out the narrower permission someone needs.
**Instead:** As a working heuristic (not an Atlassian rule), keep org admins to 5 or 1% of users, whichever is larger (what `permission_auditor.py` checks). Above that, audit and remove. Every extra admin widens the blast radius, and SOC 2 and ISO 27001 auditors will flag it.

### SSO with password login still on
**Mistake:** SAML SSO is enabled, but Atlassian-account password login stays on "as a backup."
**Why it happens:** Admins fear being locked out if the IdP fails.
**Instead:** Audit the authentication policies. Users who can log in with a password bypass the IdP's MFA, IP allowlists and conditional access. Allow a second method only with a written reason and an audit log entry.

### Bulk changes with no dry run
**Mistake:** A bulk reassign or permission-scheme change runs straight in production.
**Why it happens:** The JQL looks right, and running it once feels quicker than testing it.
**Instead:** Write a change record before any bulk operation: JQL preview, sample check, backup and rollback plan. Jira's undo support is limited, so a wrong filter can change thousands of issues for good.

Nine more, each with a bad and a good example: `references/red-flags.md`.

## References

Load the reference that matches the task — keep this file lean and pull detail on demand:

- **[references/administration-playbook.md](references/administration-playbook.md)** — full administrative detail: step-by-step workflows (provisioning, deprovisioning, groups, SSO, marketplace apps, performance, integrations), global configuration, governance, disaster recovery, metrics, decision/handoff protocols, MCP operations, troubleshooting table, and success criteria. Read when executing or designing any admin procedure.
- **[references/red-flags.md](references/red-flags.md)** — common ways a permission scheme, workflow design, provisioning plan, or governance recommendation goes wrong, with bad/good examples. Read before shipping any admin artifact.

## Scope & Limitations

**In Scope:** User provisioning and deprovisioning, group and permission management, SSO/SAML configuration, marketplace app lifecycle management, system performance optimization, security policy enforcement, backup and disaster recovery, audit logging and compliance, global configuration of Jira and Confluence settings, integration management.

**Out of Scope:** Project-specific Jira configuration (hand off to `jira-expert/`), space-specific Confluence setup (hand off to `confluence-expert/`), sprint execution (hand off to `scrum-master/`), strategic planning (hand off to `senior-pm/`), template content design (hand off to `atlassian-templates/`).

**Limitations:** Atlassian Cloud admin capabilities are constrained by plan tier (Free, Standard, Premium, Enterprise). Some admin operations (data residency, advanced audit logs) require Premium or Enterprise plans. SCIM auto-provisioning depends on IdP compatibility -- not all identity providers support the full SCIM 2.0 spec. Backup frequency and granularity differ between Cloud and Data Center editions.

## Files

| File | Purpose |
|------|---------|
| `scripts/license_analyzer.py`, `scripts/permission_auditor.py`, `scripts/system_health_checker.py` | See Tools |
| `assets/{sound,flawed,malformed}_*.json`, `assets/contract.json` | Samples per tool and the checker contract |
| `references/administration-playbook.md`, `references/red-flags.md` | See References |
