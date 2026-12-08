# Expanded M1 scope (#22)

**Owner-approved 2026-12-08.** Explicit opt-in, public repositories only. The original six-repository configuration, historical pins, cache, report and M2/M3 replay fixtures remain unchanged. No existing ADR status changes. No automated discovery, scheduled collection, GitHub writes, model calls, shared runtime or M4/M5 capabilities are introduced.

## Declared boundaries and authority

| Edge | Type and authority | Observable anchors and disposition |
|---|---|---|
| R12 ADL → Harness Bench | Runtime contract; the [bench ADR-0001](https://github.com/koydas/harness-bench/blob/fb3962fbbb721ad289416d1f7632fc3ace35c079/docs/adr/0001-drive-autonomous-dev-loop-from-outside.md#L20-L25) explicitly depends on ADL internal modules, not a published API ([consequence](https://github.com/koydas/harness-bench/blob/fb3962fbbb721ad289416d1f7632fc3ace35c079/docs/adr/0001-drive-autonomous-dev-loop-from-outside.md#L37-L42)). | [Consumer adapter](https://github.com/koydas/harness-bench/blob/fb3962fbbb721ad289416d1f7632fc3ace35c079/src/adl.mjs#L27-L59), [revision recording](https://github.com/koydas/harness-bench/blob/fb3962fbbb721ad289416d1f7632fc3ace35c079/src/adl.mjs#L15-L23); five provider files listed below. **P8** checks direct named export membership only. |
| R5.orchestrator AI Dev Tools → Repo Orchestrator | Tooling adoption; [accepted ADR-018](https://github.com/koydas/ai-dev-tools/blob/9fbbc90ae3c4f836c4a4948cb2d6c3adf50d78d7/docs/adr/ADR-018-consumer-repo-adoption.md#L10-L25), [local proposed ADR-0010](https://github.com/koydas/repo-orchestrator/blob/5f0c7ab4fb694dc672bd3973c42000969895a7d3/docs/adr/0010-claude-code-toolbox-adoption.md#L12-L15). | [Registry row](https://github.com/koydas/ai-dev-tools/blob/9fbbc90ae3c4f836c4a4948cb2d6c3adf50d78d7/docs/consumer-repos.md#L73-L82), [plugin declaration](https://github.com/koydas/repo-orchestrator/blob/5f0c7ab4fb694dc672bd3973c42000969895a7d3/.claude/settings.json#L1-L10), skills listing. **P6** reused unchanged; repository-specific settings remain Q3. |
| R13 Repo Orchestrator → Agent Patterns | Conceptual, not a production implementation. No applicable policy or claim of runtime coupling. | [Catalog](https://github.com/koydas/agent-patterns/blob/56b3811d46714c925bdbfa517da68fb267c57614/README.md#L51), [pattern evidence](https://github.com/koydas/agent-patterns/blob/56b3811d46714c925bdbfa517da68fb267c57614/patterns/resumable-approval-gate/README.md#L28) and [reference-only caveat](https://github.com/koydas/agent-patterns/blob/56b3811d46714c925bdbfa517da68fb267c57614/patterns/resumable-approval-gate/README.md#L60); [S0 results](https://github.com/koydas/repo-orchestrator/blob/5f0c7ab4fb694dc672bd3973c42000969895a7d3/prototypes/langgraph-spike/docs/results.md). **No policy**, no findings or M2 anchors (same as R11). |

ADL provider evidence at the evaluation revision:

| Module | Consumed named exports |
|---|---|
| [generation_core.mjs](https://github.com/koydas/autonomous-dev-loop/blob/488995bb19ac1f36d20706c904c03636dab92813/scripts/lib/generation_core.mjs#L23-L63) | buildGenerationContext, decideGeneration, findGeneratedViolations |
| [output_writer.mjs](https://github.com/koydas/autonomous-dev-loop/blob/488995bb19ac1f36d20706c904c03636dab92813/scripts/lib/output_writer.mjs#L18-L25) | parseJsonResponse, GuardrailError |
| [eval_grader.mjs](https://github.com/koydas/autonomous-dev-loop/blob/488995bb19ac1f36d20706c904c03636dab92813/scripts/lib/eval_grader.mjs) | evaluatePatch, digestTree, applyPatchToCopy, restoreGraderFiles, verifyTestRun, graderEnv, GRADER_FAILURES |
| [review_evidence.mjs](https://github.com/koydas/autonomous-dev-loop/blob/488995bb19ac1f36d20706c904c03636dab92813/scripts/lib/review_evidence.mjs#L89) | runCheck |
| [autofix_guard.mjs](https://github.com/koydas/autonomous-dev-loop/blob/488995bb19ac1f36d20706c904c03636dab92813/scripts/lib/autofix_guard.mjs#L19) | isTestFile |

The adapter records its checkout SHA and dirty flag; the [historical experiment](https://github.com/koydas/harness-bench/blob/fb3962fbbb721ad289416d1f7632fc3ace35c079/docs/REPRODUCIBILITY.md#L9-L22) used ADL `b3ca40262c4d64ce305053fe9b89662aec6b2081`, not the expanded scan's ADL revision. All 14 named declarations exist at both revisions. A comparison against a different ADL commit can expose a potential break at that commit, but cannot invalidate the historical results. The bench's intentional independent model client, overlay and guard composition are not findings. ADR-0001 describes an earlier import list; current adapter code is the source for observable consumption, not the historical list in prose.

No evidence of Harness Bench adopting the AI Dev Tools plugin was found in its checkout or the adopter registry; do not create a speculative adoption edge or compel uniformity. Q1 (adoption scope), Q2 (counting), Q3 (file identity), other open questions and exception precedence remain unchanged. The shared site-kit vendoring is separately documented in ADR-0018; this issue does not formalize a new policy for it.

## Reproduce the expanded evaluation

The parent declarations remain the default; `declarations/expanded/extension.yaml` merges the reviewed additions with those declarations and defines its own eight immutable pins. The fixture contains 44 planned artifacts and eight full trees at those pins, recorded with `git ls-tree` and `git show` (no analyzed code executed). R13 evidence is pinned above, not collected as policy input: no policy, no finding.

```bash
repo-orchestrator scan --declarations declarations/expanded --revisions expanded --offline \
  --cache-dir tests/fixtures/expanded --as-of 2026-12-08 --no-store --output-dir /tmp/m1-expanded
pytest tests/test_expanded_eval.py -v
```

Refresh only by adding a new pinned dataset, never by editing history to make a test pass. To reconstruct this fixture from eight local Git clones by repository name, run `python tests/tools/record_expanded.py /path/to/clones` with the same pins. The recorder reads Git objects; neither it nor the analyzer imports/executes repository code or alters those repositories.

| Control | Expected |
|---|---|
| Original snapshot | Five P8 consistent outcomes (14 symbols), three P6 consistent outcomes for R5.orchestrator; R13/R11 no policy. |
| Remove or rename a required direct named export (including a trailing `$`) | One P8 high break-risk finding for affected bench, verified evidence on both sides; intent undetermined. |
| Extra export | Still consistent (subset, not equality). |
| Removed module, changed loader/import set, alternate export syntax, unresolved authority | Cannot evaluate, incomplete; never a pass. |
| Changed plugin key or registry/skills mismatch | P6 finding; extra non-plugin settings produce Q3, not a finding. |
| Alter/remove S0 reference artifact | R13 remains no policy; no finding or runtime inference. |
| HTTP transport replay | Exactly 68 GET requests for the eight declared repositories; no credential, no request body, no write; semantic report identical to the offline scan. |
| M2 footprint and gate | Provider/adapter files and adopter skills are touched; unrelated changes and conceptual edge are not. A synthetic PR removing a required export introduces a break and fails the gate; removing the module yields an incomplete run (exit 2). Deltas keep pre-existing and undetermined semantics. |

At the pinned expanded scope the scan is complete (exit 1): 37 consistent outcomes, 1 confirmed existing documentary issue (P1/R1.adl: 59 ADRs claimed vs 68 present, attribution upstream), 3 policy clarifications (Q1/Q3), and 1 test-count claim not checkable by design. The HTTP replay makes 68 GET requests; the offline scan makes zero network calls. All eight new policy outcomes are consistent. No live model or code execution is necessary; no remote mutation is performed.

## Contract-compatibility profile (#23)

`declarations/compat/` extends this profile (`extends: expanded`) with versioned contracts for R2 and R12 and the opt-in P9/P10; it reuses these pins and this fixture unchanged, and this profile's report and expectations above are unaffected. See [contract compatibility](../m2/contract-compatibility.md).

## Limits and decisions

P8 is a narrow static syntax check. Named re-exports, alternate loader shapes, or unreadable evidence need an explicit declaration/extractor update; they are not presumed incompatible. Function signatures, return shapes, transitive imports, semantics, grader behavior and exact historical inference are outside this policy. The consumer owns the pin/adapter; ADL is not required to expose a stable public API.

The owner approved this scope and the limited new deterministic policy. Changing ADR statuses, imposing a stable ADL API, changing Q1/Q2/Q3, broadening M3, adopting new runtime coupling or permitting writes requires a separate decision.
