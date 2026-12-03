# Tool Reference & Troubleshooting

CLI flag reference for the three audit scripts and a troubleshooting table for common audit issues. Read this when running the tools or diagnosing unexpected audit output.

## Tool Reference

All three tools: `--format text|json|markdown` (text default, `--json` is an alias), `--output FILE`, the input also accepted positionally. Exit codes: `0` nothing failed, `1` at least one failed control, `2` unusable input (one-line message on stderr).

### infra_audit_runner.py

Checks a JSON description of your infrastructure against 169 controls in 11 domains, mapped to 10 frameworks.

| Flag | Description |
|------|-------------|
| `--config <file>` / positional | JSON config. Keys absent or `null` are "not provided" and are not scored |
| `--generate-template` | Print a config with one `null` per control key |
| `--frameworks <list>` | Filter, ids: `soc2`, `iso27001`, `hipaa`, `gdpr`, `pci_dss`, `nis2`, `dora`, `nist_csf`, `fedramp`, `ccpa`. An unknown id exits 2 |

A config with none of the recognised keys exits 2 (it is never scored 0 or 100).

### dns_security_checker.py

SPF, DKIM, DMARC, DNSSEC, CAA, MTA-STS/TLS-RPT and dangling-CNAME checks.

| Flag | Description |
|------|-------------|
| `--domain <domain>` / positional | Live mode: runs `dig` (DNS lookups only). Exits 2 if `dig` is missing, the domain does not resolve, or any lookup fails |
| `--records <file>` | Offline mode: audit a saved JSON snapshot of the records, no lookups (shape in `--help`) |
| `--subdomains <list>` | Subdomains to test for dangling CNAMEs |
| `--dkim-selectors <list>` | DKIM selectors to try (default: 19 common ones; DNS cannot list selectors) |

The MTA-STS policy file is not fetched, so that check is reported as "not verified" and not scored.

### access_control_auditor.py

55 controls on IdP, SSO, MFA, hardware keys, PAM, RBAC, service accounts, SSH/API keys and Zero Trust, plus MFA coverage counts (`mfa.total_users`, `enrolled_users`, `hardware_key_users`, `admin_count`, `admins_with_hardware_keys`) and a `service_accounts.accounts` list that produce their own findings.

| Flag | Description |
|------|-------------|
| `--config <file>` / positional | JSON config; booleans may be `true`/`false` or the strings `"yes"`/`"no"` |
| `--generate-template` | Print a config with one `null` per control key |

---

## Troubleshooting

| Problem | Possible Cause | Resolution |
|---------|---------------|------------|
| Infra audit runner exits 2 or reports many controls as not provided | Config JSON missing required keys or key paths do not match expected `check_key` format | Generate a fresh template with `--generate-template` and verify all key paths match the control registry (e.g., `aws.iam.root_mfa_enabled`); fill in actual values from your infrastructure |
| DNS security checker cannot resolve records | `dig` command not available on the system or DNS resolver blocking queries | Install `dnsutils` (Linux) or `bind` (macOS via Homebrew); alternatively the tool exits 2 rather than guess; save the records to a file and use `--records` |
| Access control auditor shows Critical findings for MFA | SMS/TOTP MFA deployed instead of hardware security keys for admin accounts | Migrate admin accounts to FIDO2/WebAuthn hardware keys (YubiKey 5, Titan); disable SMS MFA for privileged access; use `--generate-template` to review all MFA-related control expectations |
| Framework-filtered report shows zero controls for a specific framework | Framework label mismatch in `--frameworks` flag (e.g., `pci-dss` instead of `pci_dss`) | Use exact framework identifiers: `soc2`, `iso27001`, `hipaa`, `gdpr`, `pci_dss`, `nis2`, `dora`, `nist_csf`, `fedramp`, `ccpa` |
| Overall score low despite strong cloud security | Domain weights distribute score across all 11 domains; weak areas (e.g., physical security, DNS) drag down the average | Review per-domain scores to identify weakest areas; prioritize remediation in highest-weighted domains (Cloud Infrastructure 15%, Access Control 15%, Network Security 12%) |
| Container security audit fails with all controls non-compliant | Organization does not use containers but config JSON contains default/empty container section | Set container controls to `N/A` or remove the container section from the config; tool scores only applicable controls |
| Audit report too large for stakeholder review | Full 169-control audit generates extensive output | Use `--frameworks` flag to filter to relevant frameworks; use `--format markdown` for human-readable summary; generate separate reports per domain for team-specific remediation |

