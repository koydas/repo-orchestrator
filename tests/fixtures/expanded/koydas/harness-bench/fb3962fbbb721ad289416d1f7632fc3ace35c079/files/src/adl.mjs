// Loads autonomous-dev-loop's pure modules from a pinned checkout (ADR-0001, point 1). ADL is read, never written.
//
// ADL_CONFIG_DIR must be set before the first import: output_writer.mjs computes its protected-path list at import
// time. The bench's overlay (adl-config/) holds no extra entry, so the fixtures are judged by ADL's floor only
// (ADL ADR-0044), not by the self-protection list of the ADL repository (scripts/, config/, prompts/, docs/).

import { execFileSync } from 'node:child_process';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const BENCH_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const ADL_CONFIG_OVERLAY = path.join(BENCH_ROOT, 'adl-config');

export function adlRoot(env = process.env) {
  return path.resolve(env.ADL_ROOT || path.join(os.homedir(), 'dev', 'autonomous-dev-loop'));
}

/** HEAD of the ADL checkout and whether its tracked files are modified: both go into every run record. */
export function adlRevision(root) {
  const git = (...args) => execFileSync('git', ['-C', root, ...args], { encoding: 'utf8' }).trim();
  return { sha: git('rev-parse', 'HEAD'), dirty: git('status', '--porcelain', '--untracked-files=no') !== '' };
}

let loaded = null;

export async function loadAdl(env = process.env) {
  if (loaded) return loaded;
  if (process.env.ADL_CONFIG_DIR && path.resolve(process.env.ADL_CONFIG_DIR) !== ADL_CONFIG_OVERLAY) {
    throw new Error(`ADL_CONFIG_DIR is already set to ${process.env.ADL_CONFIG_DIR}; the bench needs its own overlay ${ADL_CONFIG_OVERLAY}`);
  }
  process.env.ADL_CONFIG_DIR = ADL_CONFIG_OVERLAY;
  const root = adlRoot(env);
  const mod = (rel) => import(pathToFileURL(path.join(root, 'scripts', 'lib', rel)).href);
  const [generation, output, grader, evidence, guard] = await Promise.all([
    mod('generation_core.mjs'),
    mod('output_writer.mjs'),
    mod('eval_grader.mjs'),
    mod('review_evidence.mjs'),
    mod('autofix_guard.mjs'),
  ]);
  loaded = {
    root,
    revision: adlRevision(root),
    buildGenerationContext: generation.buildGenerationContext,
    decideGeneration: generation.decideGeneration,
    findGeneratedViolations: generation.findGeneratedViolations,
    parseJsonResponse: output.parseJsonResponse,
    GuardrailError: output.GuardrailError,
    evaluatePatch: grader.evaluatePatch,
    digestTree: grader.digestTree,
    applyPatchToCopy: grader.applyPatchToCopy,
    restoreGraderFiles: grader.restoreGraderFiles,
    verifyTestRun: grader.verifyTestRun,
    graderEnv: grader.graderEnv,
    GRADER_FAILURES: grader.GRADER_FAILURES,
    runCheck: evidence.runCheck,
    isTestFile: guard.isTestFile,
  };
  return loaded;
}
