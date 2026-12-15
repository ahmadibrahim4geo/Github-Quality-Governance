# Extensible Project Profiles

GQG supports 35 specialized profiles (defined in [profiles.json](profiles.json)) and multi-profile composition for monorepos and polyglot repositories.

## Classification Safeguards

1. **Primary markers over stray files:** A language profile is activated by build/manifest markers (e.g., `pyproject.toml`, `Cargo.toml`, `go.mod`, `package.json`, `SKILL.md`) or multiple verified source files—never from a single incidental helper script or generated output.
2. **Multi-profile composition:** A project can combine multiple profiles (for example, `AI-Skill` + `Python` + `Documentation` + `Multi-Platform-Plugin`, or `TypeScript` + `Web` + `GIS`).
3. **Preserve existing maturity:** GQG discovers and invokes the project's existing test/build tooling rather than replacing mature frameworks.
4. **Honest runtime boundaries:** Proprietary or licensed runtimes (e.g., ArcPy, commercial CAD/GIS SDKs, Xcode on non-macOS) report `BLOCKED` if absent locally rather than simulating fake passes.
