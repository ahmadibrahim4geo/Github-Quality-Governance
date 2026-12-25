## Summary

<!-- Describe what changed, why it is needed, and the concrete scope of this Pull Request. -->

## Linked Issue

<!-- Use GitHub closing keywords when resolving an issue (e.g., Closes #123). -->
Closes #

## Local Verification Evidence (GQG)

- **Branch:** `<branch-name>`
- **Head Commit SHA:** `<commit-sha>`
- **Preflight Status (`G09`):** `PASS` / `NOT RUN`
- **Docs Verification (`G08`):** `PASS` / `NOT APPLICABLE`

| Gate / Check | Command | Exit Code | Status |
|---|---|---|---|
| Local Quality Suite | `python scripts/quality-check.py` | `0` | `PASS` |
| Docs Verification | `python scripts/gqg.py docs verify --repo .` | `0` | `PASS` |
| PR Branch Verification | `python scripts/gqg.py pr verify --repo .` | `0` | `PASS` |

## Quality Governance Checklist

- [ ] Scope is focused, testable, and free of unrelated or cosmetic-only changes (`G02`)
- [ ] Code integrity, linting, and automated tests pass locally (`G03`–`G04`)
- [ ] Security, secret scan, and GitHub Actions checks pass (`G05`)
- [ ] Build, packages, and derived artifacts are synchronized (`G06`–`G07`)
- [ ] Documentation (`README.md`, active docs, and `CHANGELOG.md` if applicable) updated (`G08`)
- [ ] Local preflight passed on the exact pushed commit SHA without `--no-verify` (`G09`)
- [ ] Ready for remote GitHub Actions CI verification (`G10`) prior to merge
