# GQG Twelve Quality Gates

GQG enforces twelve structured quality gates (`G01`–`G12`). Machine-readable definitions live in [gates.json](gates.json).

## Gate Status Model

Every gate and individual check MUST report exactly one of these seven statuses:

| Status | Meaning | Counts as Success? |
|---|---|---|
| `PASS` | Executed cleanly against the current target revision and passed all criteria | Yes |
| `FAIL` | Executed and failed one or more criteria | No (Blocking) |
| `BLOCKED` | Could not execute due to missing tool, permissions, credentials, or environment gap | No (Blocking if mandatory) |
| `NOT RUN` | Applicable check has not yet been executed on the current revision | No |
| `NOT APPLICABLE` | Verified as genuinely irrelevant to this project type (with documented reason) | Neutral (Never a substitute for unrun/blocked checks) |
| `WARNING` | Non-blocking advisory finding that requires review or follow-up | Conditional |
| `PENDING VERIFICATION` | Triggered remotely (e.g., GitHub Actions) and awaiting completion | No |

## Gate Summary

1. **G01 — Project Discovery and Baseline:** Git state, remote, branch, SHA, profiles, baseline defects.
2. **G02 — Requirements and Scope Validation:** Clear acceptance criteria, operating mode, PR workflow branch strategy (`pr_first`, `auto`, or `direct_main_authorized`), and authorization boundaries.
3. **G03 — Code and Change Integrity:** Syntax, lint, formatting, static types, diff review.
4. **G04 — Functional and Automated Testing:** Unit, integration, regression, edge-case tests.
5. **G05 — Security and Dependency Validation:** Secret scan, dependency audit, GitHub Actions security, prompt-injection safety.
6. **G06 — Build and Runtime Validation:** Clean build/compile/bundle and runtime smoke verification.
7. **G07 — Package and Artifact Integrity:** Smart discovery and verification of plugins, extensions, editions, executables (`.exe`/installers), packages, archives, freshness vs. latest edits, binary headers, and SHA-256 parity.
8. **G08 — Documentation and Version Consistency:** `README.md` sync, conditional HTML docs graph verification (active when HTML/SSG/Pages/config exists; cleanly `NOT APPLICABLE` when absent), version parity, links, license, and honest compatibility matrix.
9. **G09 — Local Pre-Push Readiness:** Unified local runner passing on exact outgoing commits/refs, clean branch prefix, non-empty commit delta, and Issue/PR readiness.
10. **G10 — Remote CI and Integration Validation:** GitHub Actions required checks passing on the exact pushed commit SHA and PR `headRefOid`.
11. **G11 — Release and Deployment Readiness:** Smart audit of all releaseable targets (plugins, `.exe` executables, packages, archives), tag, changelog, SHA256SUMS, and authorized release create/update readiness.
12. **G12 — Post-Release Verification:** Live release/package/Pages verification and rollback readiness.
