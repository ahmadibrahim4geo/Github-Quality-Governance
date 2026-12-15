/**
 * Zero-dependency ESM loader and invocation router for GitHub Quality Governance (GQG).
 * Works with custom Node.js / TypeScript agents and MCP-enabled environments.
 */

import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
export const DEFAULT_SKILL_ROOT = resolve(__dirname, "..", "..");

export function loadCoreInstructions(skillRoot = DEFAULT_SKILL_ROOT) {
  return readFileSync(resolve(skillRoot, "SKILL.md"), "utf8");
}

export function parseInvocation(
  prompt,
  { sourceType = "user_prompt", supportsSlash = false, skillRoot = DEFAULT_SKILL_ROOT, pythonBin = "python" } = {}
) {
  const cliPath = resolve(skillRoot, "scripts", "gqg.py");
  const args = [cliPath, "--skill-root", skillRoot, "invoke", prompt, "--source-type", sourceType];
  if (!supportsSlash) {
    args.push("--no-slash");
  }
  const proc = spawnSync(pythonBin, args, { encoding: "utf8" });
  if (proc.error) {
    throw proc.error;
  }
  return JSON.parse(proc.stdout);
}
