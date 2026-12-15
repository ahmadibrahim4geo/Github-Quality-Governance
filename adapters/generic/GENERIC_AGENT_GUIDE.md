# Generic Agent Integration Guide (Layer 4)

Use this guide when working with any coding agent that can read project files and execute shell commands, even if it has no native `SKILL.md` loader.

## Quick Activation

1. Read `SKILL.md` (core rules) and `AGENTS.md`.
2. Run deterministic project discovery and gates:
   ```bash
   python scripts/gqg.py discover
   python scripts/gqg.py gates --mode audit
   ```
3. Follow the 12 quality gates (`G01`–`G12`) and never mark `NOT RUN` or `BLOCKED` checks as `PASS`.
4. Before committing or pushing, run:
   ```bash
   python scripts/quality-check.py
   ```
5. Announce: Skill (`GitHub Quality Governance (GQG) v1.0.1`), Operating Mode, and Target Scope, and respond in the user's preferred language.
