# Local-First & Pre-Push Policy

**Core Principle:** *Local First — Validate Before Push.*

## 1. Twelve-Step Change Lifecycle

1. **Understand the Project:** Inspect repository structure, language profiles, existing tests, CI workflows, and governance files.
2. **Define Work Scope:** Clarify acceptance criteria and explicit file/feature boundaries.
3. **Record Baseline:** Run baseline checks before editing; separate pre-existing defects from new regressions.
4. **Implement Changes:** Make focused, minimal, standards-compliant modifications.
5. **Review Diffs:** Inspect staged and unstaged diffs (`git status`, `git diff`, `git diff --cached`).
6. **Execute Local Tests:** Run unit, integration, regression, lint, type, build, and security checks using project-native commands.
7. **Fix Failures:** Resolve root causes cleanly; never suppress errors.
8. **Synchronize Derived Assets:** Update plugins, executables (`.exe`/installers), packages, manifests, `README.md` (and active HTML docs when present/configured), versions, and `SHA256SUMS` when applicable.
9. **Final Local Verification:** Re-run the full local gate suite on the exact commit/ref state to be pushed.
10. **Authorize Push:** Permit `git push` only when mandatory local gates (`G01`–`G09`) pass and user authorization is present.
11. **Remote CI Verification:** Monitor GitHub Actions on the pushed branch/PR commit SHA (`G10`).
12. **Merge or Release:** Permit merge/release (`G11`–`G12`) only after required remote checks pass.

## 2. Scope Realism & Remote-Only Checks

- A project does NOT need all future roadmap features completed to push an update; it needs the current task scope complete, existing functionality intact, and zero new regressions.
- If a required check cannot run locally (e.g., Linux/macOS matrix job on a Windows workstation, or external integration environment), push to an isolated development branch or Draft PR while keeping merge and deployment strictly **BLOCKED** until remote CI completes and passes.

## 3. Feature Branch vs. Direct `main` Push Policy (`pr_workflow`)

- **Topic Branches (`refs/heads/feat/*`, `fix/*`, `docs/*`, `test/*`, `chore/*`, `refactor/*`, `ci/*`):** Pre-push validation verifies exact outgoing commit SHAs (`gqg preflight --commit HEAD`), `docs verify`, non-empty commit delta, and PR readiness (`gqg pr verify`).
- **Direct Push to `main`/`master`:**
  - When `pr_workflow.strategy == "pr_first"` (and `allow_direct_main_push` is `false`), GQG flags or blocks direct work and pushes on `main`/`master` and directs the workflow through `gqg pr start` -> `gqg pr verify` -> `gqg pr create` -> `G10 CI` -> `gqg pr merge`.
  - When `pr_workflow.strategy == "direct_main_authorized"` (explicitly configured by the repository owner in `.gqg.json` or `AGENTS.md`), direct pushes to `main` are permitted only after `G01`–`G09` pass locally.
  - When `pr_workflow` is omitted (`strategy == "auto"`), GQG emits a non-blocking advisory recommending topic branches without breaking legacy repositories.

## 4. Git Hook Guardrails vs. Server Protection

- Local `.githooks/pre-commit` and `.githooks/pre-push` provide fast early feedback and inspect exact outgoing commits/refs.
- **Explicit Limitation:** Local Git hooks can be skipped with `--no-verify`, may not be installed on fresh clones, and do not execute on GitHub web/API edits. Therefore, server-side **GitHub Rulesets / Branch Protection** with **Required Status Checks** are mandatory for enforceable merge protection.
