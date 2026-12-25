# Structured Pull Request Workflow Policy

**Core Principle:** *Issue -> Branch -> Local Quality Gate -> Evidence-Bound PR -> Remote CI (G10) -> Clean Merge -> Branch Cleanup.*

This policy defines the canonical **Structured PR Workflow** enforced by GitHub Quality Governance (GQG) across repositories, agents, and platforms.

---

## 1. Design Invariants

1. **PR-First by Default (`pr_first`):**
   - Multi-step changes, feature work, bug fixes, and work in protected repositories default to isolated topic branches and Pull Requests rather than ad-hoc direct pushes to `main` or `master`.
   - Direct pushes to the default branch are permitted **only** when explicitly authorized by the repository owner via `.gqg.json` (`"pr_workflow": {"strategy": "direct_main_authorized", "allow_direct_main_push": true}`) or explicit `AGENTS.md` authorization.
   - **Backward Compatibility (`auto`):** Repositories without a `pr_workflow` section in `.gqg.json` default to `strategy: "auto"`, where GQG recommends structured PR workflows during `Audit`/`Setup` without breaking legacy single-branch setups.
2. **Evidence-Bound Pull Requests:**
   - Every PR MUST include commit-bound local verification evidence (exact head commit SHA, diff summary, executed local gate results, and `docs verify` status) and remote CI (`G10`) verification prior to merge.
3. **Zero Fake Work & Anti-Spam Guard:**
   - Agents MUST NEVER generate empty PRs, no-op commits, cosmetic churn, or fabricated Issues/PRs. Every Issue and PR must represent a real, testable, scope-bound improvement.
4. **Explicit Authorization Before Remote Mutation:**
   - Read-only commands (`gqg pr audit`, `gqg pr verify`) operate safely without modifying GitHub state.
   - Remote-mutating commands (`gqg pr create`, `gqg pr merge`, and `gqg pr start --issue-title`) default to `DRY_RUN` and require explicit `--authorized --execute` flags before pushing branches, creating issues/PRs, or merging.
5. **No Bypass Policy:**
   - Never use `git commit --no-verify`, `git push --no-verify`, unauthorized `git push --force`, or admin/CI bypass flags to force a merge when checks fail or remain pending.

---

## 2. Branch Naming Conventions

All PR topic branches MUST use one of the approved prefixes configured in `pr_workflow.allowed_branch_prefixes`:

| Prefix | Purpose | Example |
|---|---|---|
| `feat/` | New user-facing capability or feature | `feat/pr-workflow-engine` |
| `fix/` | Bug fix or regression remediation | `fix/null-config-handling` |
| `docs/` | Documentation, policies, guides, or README updates | `docs/pr-workflow-policy` |
| `test/` | Automated test suites, fixtures, or coverage expansion | `test/v1-4-0-pr-workflow` |
| `chore/` | Maintenance, releases, version bumps, or dependency updates | `chore/release-v1-4-0` |
| `refactor/` | Internal restructuring with preserved behavior | `refactor/gate-evaluator` |
| `ci/` | GitHub Actions workflows, hooks, or CI/CD automation | `ci/pin-workflow-actions` |

Branch slugs should be lowercase alphanumeric kebab-case (`[a-z0-9][a-z0-9._-]*`), descriptive, and scoped to a single cohesive change.

---

## 3. Issue Linking & Recommended PR Sizing

- **Issue Linking:** When `require_linked_issue` is `true` (default in `pr_first`), every PR MUST link its tracking Issue using standard GitHub closing keywords (e.g., `Closes #123`, `Fixes #123`, or `Resolves #123`) in the PR body.
- **Recommended PR Size:** Keep each PR cohesive, single-purpose, and reviewable (ideally under ~400-600 changed lines of hand-authored code, excluding generated archives, lockfiles, or synchronized adapters). Split large initiatives into sequential, independently green PRs.

---

## 4. Mandatory Gate Integration (`G02`, `G09`, `G10`)

- **`G02` (Scope & Branch Policy):** Verify active `pr_workflow.strategy`, confirm work is isolated on an approved topic branch (unless `direct_main_authorized`), and verify scope boundaries.
- **`G09` (Local Pre-Push Readiness):** Before pushing or opening a PR, run `gqg pr verify` (verifying non-default branch, allowed prefix, non-empty commits ahead of base, zero leaked secrets, clean working tree, `gqg preflight --commit HEAD`, and `gqg docs verify`).
- **`G10` (Remote CI Verification Before Merge):** Before merging a PR, verify PR state is `OPEN` and mergeable, and confirm all required GitHub Actions workflows report `PASS` on the exact PR `headRefOid` commit SHA. Never merge while CI is `PENDING VERIFICATION`, `FAIL`, or `BLOCKED` (unless the repository has no CI workflows or `require_ci_green_before_merge` is explicitly `false`).

---

## 5. Merge Strategies & Post-Merge Cleanup

Supported merge strategies (`pr_workflow.merge_strategy`):
- `merge` (default): Preserves full commit history and merge commit context (`gh pr merge --merge`).
- `squash`: Combines topic commits into a single clean commit on the default branch (`gh pr merge --squash`).
- `rebase`: Replays clean linear commits onto the default branch (`gh pr merge --rebase`).

After an authorized merge succeeds:
1. Delete the merged remote/local topic branch when `delete_branch_after_merge` is `true`.
2. Switch back to the default branch (`main`) and fast-forward synchronize safely (`git pull --ff-only`, never `git reset --hard`).
3. Append a redacted execution receipt to `.gqg/execution-log.jsonl` (and `.gqg/execution-log.json`).

---

## 6. Configuration Schema (`.gqg.json`)

```json
{
  "pr_workflow": {
    "strategy": "pr_first",
    "default_branch": "main",
    "allowed_branch_prefixes": [
      "feat/",
      "fix/",
      "docs/",
      "test/",
      "chore/",
      "refactor/",
      "ci/"
    ],
    "require_linked_issue": true,
    "require_local_preflight": true,
    "require_ci_green_before_merge": true,
    "merge_strategy": "merge",
    "delete_branch_after_merge": true,
    "auto_scaffold_templates": true,
    "allow_direct_main_push": false
  }
}
```
