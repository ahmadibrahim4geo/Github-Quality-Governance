---
name: github-quality-governance
description: "GitHub Quality Governance (GQG) 12-gate quality assurance, automatic documentation parity, and pre-push verification."
applyTo: "**"
---

# GitHub Quality Governance (GQG) v1.4.0
# Derived adapter — Canonical source: SKILL.md

Follow `SKILL.md` and `AGENTS.md` for all Git, CI/CD, security, testing, and release tasks.
- Philosophy: Validate Locally. Integrate Safely. Deliver Reliably.
- Language Policy: English by Design — Multilingual by Interaction.
- Local Validation Entry Point: `python scripts/quality-check.py`
- Automatic Documentation Rule: Plan, sync, and verify `README.md` (and `index.html`, linked HTML pages, assets, and translations when HTML docs exist or are configured; skip cleanly otherwise).
- Smart Release & Artifact Governance: Discover and verify plugins, executables (`.exe`/installers), packages, archives, versions, freshness, and SHA-256 checksums before authorized release create/update.
- Structured PR Workflow: Default to `Issue -> Branch -> Local Gate -> Evidence-Bound PR -> G10 CI -> Clean Merge` (`python scripts/gqg.py pr <audit|scaffold|start|verify|create|merge>`) unless direct `main` push is explicitly authorized.
- Gates: G01-G12 with strict statuses (PASS, FAIL, BLOCKED, NOT RUN, NOT APPLICABLE, WARNING, PENDING VERIFICATION).
- Prohibitions: Never fabricate test results, skip mandatory gates, use `--no-verify`, force-push without permission, or leak secrets.
