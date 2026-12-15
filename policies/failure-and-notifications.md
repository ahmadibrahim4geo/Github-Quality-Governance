# Failure Root Cause Analysis & Notification Governance

## 1. Fifteen Canonical Failure Categories

When a local check, build, or GitHub Actions run fails, classify the root cause into one or more of:

1. `Source Code Failure` — Syntax errors, type errors, runtime exceptions, logic bugs.
2. `Test Failure` — Failing unit, integration, functional, or regression assertions.
3. `Configuration Failure` — Invalid YAML/JSON/TOML, misconfigured workflow, wrong flags.
4. `Dependency Failure` — Missing package, lockfile mismatch, incompatible version constraint.
5. `Environment Failure` — Wrong OS, runtime version, PATH, missing system binary/library.
6. `Build Failure` — Compilation, bundling, or transpilation error.
7. `Packaging Failure` — Missing manifest files, archive mismatch, checksum error, wheel/zip defect.
8. `Documentation Failure` — Broken links, version mismatch, invalid examples, missing required docs.
9. `Security Failure` — Leaked secret, vulnerable dependency, insecure workflow permissions, injection risk.
10. `Infrastructure Failure` — Runner outage, disk full, VM crash, GitHub Actions service degradation.
11. `External Service Failure` — Upstream registry, API timeout, rate limit, third-party outage.
12. `Flaky Tests` — Non-deterministic timing, race condition, shared state pollution across runs.
13. `Permission Failure` — Insufficient `GITHUB_TOKEN` scope, read-only filesystem, branch protection block.
14. `Missing Resources` — Missing fixture, test data, asset, or environment variable.
15. `Historical Resolved Failure` — Older failed run already superseded by a newer passing run on the same branch/context.

**Rule:** Never rely on blind reruns to mask deterministic bugs. Inspect logs, fix the root cause, add a regression test where appropriate, and re-run the affected check plus the full required suite. Never treat an unrelated workflow passing as proof that the failing workflow is fixed.

## 2. Nine Notification Classifications

Triage GitHub notifications and workflow alerts into:
1. `Active Failure` — Latest run on target branch/PR is failing and unresolved.
2. `Resolved Failure` — Prior failure superseded by a verified passing run on the exact same branch and workflow context.
3. `Repeated Failure` — Same root cause failing across multiple consecutive commits or scheduled runs.
4. `New Regression` — Previously passing check failed on a new commit.
5. `Security Alert` — Dependabot, CodeQL, secret scanning, or supply-chain alert.
6. `Informational Notification` — Non-blocking status, release announcement, or review mention.
7. `Action Required` — Workflow awaiting approval, manual environment gate, or contributor review.
8. `External Blocker` — Outage, missing credential, or external dependency blocking progress.
9. `Successful Recovery` — Confirmed transition from `Active Failure` to `PASS` on the latest commit.

**Rule:** Reduce notification noise by fixing failures and deduplicating redundant triggers—never by silencing alerts or altering user GitHub notification preferences without explicit consent.
