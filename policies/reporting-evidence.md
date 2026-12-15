# Evidence-Based Reporting Policy

## 1. Commit-Bound Evidence Integrity

Every GQG report MUST bind its results to:
- Repository identifier (sanitized remote URL without credentials)
- Branch name and exact commit `SHA` (plus working-tree dirty state / diff hash if uncommitted changes exist)
- Timestamp (UTC ISO-8601)
- Active project profile(s) and agent host capabilities

Stale test results from an older commit MUST NOT be presented as validation of newer edits.

## 2. Mandatory Redaction

Before writing or displaying any report, redact tokens, API keys, passwords, private keys, bearer headers, and sensitive local absolute paths where appropriate.

## 3. Required Report Fields

1. Project baseline
2. Task scope
3. Detected project profile(s)
4. Agent capabilities & limitations
5. Applied quality gates (`G01`–`G12`) and statuses
6. Executed commands and exit codes
7. Test summary (`passed`, `failed`, `skipped`, `blocked`)
8. Blocked checks & reasons
9. Root causes (15 canonical categories)
10. Remediation actions taken
11. Modified / created files
12. Security findings
13. Package & artifact integrity (checksums / parity)
14. GitHub Actions results (run ID / commit SHA / URL if online)
15. Remaining limitations
16. Final readiness status

## 4. Eight Final Readiness Statuses

- `READY FOR LOCAL COMMIT` — Working changes pass local code/test/security checks (`G01`–`G08` applicable).
- `READY FOR PUSH` — Committed state passes all local pre-push gates (`G01`–`G09`).
- `READY FOR MERGE` — Local gates + required GitHub CI checks pass on the exact target commit/PR (`G01`–`G10`).
- `READY FOR RELEASE` — Version, changelog, docs, reproducible build, artifacts, and SHA-256 checksums verified (`G01`–`G11`).
- `READY FOR DEPLOYMENT` — Release verified and deployment preconditions satisfied (`G01`–`G11` + environment gate).
- `NOT READY` — One or more mandatory gates failed.
- `BLOCKED` — One or more mandatory checks cannot execute due to missing tools, permissions, network, or credentials.
- `PARTIALLY VERIFIED` — Some gates passed, while other applicable gates remain `NOT RUN`, `PENDING VERIFICATION`, or `WARNING`.
