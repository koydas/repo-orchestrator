# Contract compatibility at the PR boundary (#23)

> **Status: implemented, opt-in.** A third declaration profile, `declarations/compat/`, extends the [expanded scope](../m1/expanded-scope.md) (#22) with two **versioned compatibility contracts** and two deterministic policies, **P9** (nested `findings.json` shape, R2) and **P10** (the ADL interface Harness Bench consumes, R12). It reuses `analyze-pr` unchanged: same deltas, same gate rule, same exit codes. Consumer-owned executable tests can add **attested** evidence, reported apart; Repo Orchestrator never runs them. No LLM, no GitHub write, no new permission. Decision: [ADR-0019](../adr/0019-contract-compatibility-and-attested-executable-evidence.md) (Proposed).

## Why

P2 compares `schema_version` and top-level keys; P8 checks that consumed names are exported. Both pass when ADL renames `findings[].severity`, makes `decideGeneration` async, or drops an option key a bench call passes, and each repository's own suite stays green (ADL tests its producer, `adl@488995bb scripts/tests/findings_export.test.mjs`; ADT tests its parser, `adt@9fbbc90a tests/loop-insights.test.mjs`; nothing runs one against the other).

## The profile

```bash
repo-orchestrator analyze-pr koydas/autonomous-dev-loop#<n> --declarations declarations/compat --revisions expanded
```

`declarations/compat/extension.yaml` declares `extends: expanded` and may only attach **new** contract blocks to relationships the parent declares, and add optional policies. It cannot add a repository, relationship or pin set, nor replace a block or a policy (`tests/test_compat_eval.py::TestProfile`). The six-repository profile and the expanded profile produce exactly the reports they did; P2 and P8 outcomes are identical to those of the expanded profile. It reads no artifact beyond the expanded fixture: the offline evaluation reuses `tests/fixtures/expanded` unchanged.

Every P9/P10 outcome is one of three: **compatible** (`consistent`), **breaking** (`inconsistent`: a finding, `breaks` → high, affecting the consumer) or **insufficient evidence** (`cannot_evaluate`: the run is incomplete, never a pass).

## Contract 1: `findings.json` v1 (R2, P9)

Block `json_shape` on R2: `contract_version: 1` for `schema_version: 1`. **Minimal** = what the consumer validates ([`parseExport` and its helpers](https://github.com/koydas/ai-dev-tools/blob/9fbbc90ae3c4f836c4a4948cb2d6c3adf50d78d7/scripts/loop-insights.mjs#L50-L123)) within the producer's documented schema ([ADL ADR-0047](https://github.com/koydas/autonomous-dev-loop/blob/488995bb19ac1f36d20706c904c03636dab92813/docs/adr/0047-findings-export-and-lever-table.md)). 45 paths; the declaration is the source of truth, summarised here:

| Path (array items as `[]`) | Type | Required / nullable | Accepted values |
|---|---|---|---|
| `schema_version`, `generated_at` | number, string | required | value of `schema_version` is P2's subject |
| `window` · `.runs` · `.from`, `.to` | object · number · number | required · required · optional, nullable | |
| `status` | enum | required | `critical`, `warning`, `ok`, `no_data` |
| `findings[]`: `key`, `category`, `title`, `fact`, `impact`, `frequency` | string | required | |
| `findings[].severity` | enum | required | `info`, `warning`, `critical` |
| `findings[].status` | enum | required | `active`, `resolved` |
| `findings[]`: `first_seen`, `last_seen`, `clean_since` · `hypothesis` | number · string | optional, nullable | |
| `findings[].evidence[]`: `run_id` · `ts`, `pr` · `event`, `summary` | string · number · string | required · optional, nullable · optional, nullable | |
| `findings[].lever` (opaque to the producer check) | object | optional, nullable | children: `stage`, `summary`, `targets[]` (`kind` enum of 5, `ref`, `gate`, `requires` enum of 2), `adr[]`, `requires[]` (enum of 3) |
| `gaps[]`: `id`, `title` | string | required | |

P9 evaluates three subjects at the compared revisions:

| Subject | Reads | Compatible | Breaking (finding, affected `adt`) | Insufficient evidence (`cannot_evaluate`) |
|---|---|---|---|---|
| `shape:producer` | nested paths of the `buildFindingsExport` return literal, including `.map` items (inline or same-file `const` arrows) | extra paths (additive, listed: today `findings[].id`, `findings[].evidence[].url`, `gaps[].detail`) | a required path (whose ancestors are required and non-null) not emitted, or emitted as object/array of the wrong kind | spread, computed key, a return literal followed by anything but `;`, unknown `.map` callback or one whose body is more than one object literal, or a required path below an expression whose shape is not visible (unless declared `producer_opaque`, reported as `not_statically_checked`) |
| `shape:consumer` | validator calls `helper(subject, path, …)` from `parseExport`, nested validators followed with their path (one called through `nullable(…)`, or with a `??` fallback literal the check accepts, accepts null/absence for its own value) | validating less than the contract, accepting wider types | validating a path the contract does not declare, a different type, or rejecting absence/null the contract allows (in every check of the path) | a path argument that is not a resolvable literal; a `??` fallback that is not a literal; a nested validator called as `fn(value, path)` that is not a `function` declaration (an arrow `const`); a path checked several times where only some checks reject absence/null |
| `shape:enums` | enum arrays (`const X = ['a', …]` or inline) | accepting more values | rejecting a value the contract allows (no check of the path accepts it) | non-literal array elements; an array literal followed by an operation (`.filter(…)`, `.slice(…)`); a contract value only some of the path's checks reject |

Producer value **types and values** are not inferred from code (they come from `diagnose()` and `leverFor()` at run time). That is the executable check's job (below).

## Contract 2: ADL interface consumed by Harness Bench (R12, P10)

Block `adl_interface` on R12: `contract_version: 1`, expectations read from the bench call sites at `consumer_revision` `fb3962fbbb721ad289416d1f7632fc3ace35c079` (each row carries its `src/…`/`bin/…` line evidence in the declaration).

| Module | Export | Kind | Result used | Arguments the bench passes |
|---|---|---|---|---|
| `generation_core.mjs` | `buildGenerationContext` | function | awaited | `{config, root}` |
| | `decideGeneration` | function | **sync** (`decided.changes`) | `{aiOutput, context}` |
| | `findGeneratedViolations` | function | awaited | `{changes, context, config, root}` |
| `output_writer.mjs` | `parseJsonResponse` | function | sync | 1 |
| | `GuardrailError` | class | — | — |
| `eval_grader.mjs` | `evaluatePatch` · `digestTree` | function | awaited | 1 · 1 |
| | `applyPatchToCopy` · `restoreGraderFiles` | function | awaited | 2 · 3 |
| | `verifyTestRun` · `graderEnv` | function | sync | 2 · 1 |
| | `GRADER_FAILURES` | object | — | members `existingTests`, `tampering` |
| `review_evidence.mjs` | `runCheck` | function | awaited | any, `{cwd, env}` |
| `autofix_guard.mjs` | `isTestFile` | function | sync (filter predicate) | 1 |

P10 (subject `interface:<module>`) reads each export's declaration as text (`export [async] function`, arrow `const`, `class`, `Object.freeze({…})`):

| Compatible | Breaking (finding, affected `bench`) | Insufficient evidence |
|---|---|---|
| extra exports, members, optional parameters or destructured keys with defaults; sync where the bench awaits | kind change; `async` where the bench uses the result synchronously; fewer parameters than arguments passed; a new parameter or destructured key without default; a passed key no longer destructured; a missing member; the export gone | the parameter that receives a declared object is a plain identifier (keys not visible); an unsupported parameter shape; an exported object literal (or its `Object.freeze`) followed by anything but `;`; an export whose initializer is not a function, class, object or literal (an alias, a call, a `let`/`var`); a declared object argument received through a rest parameter; the adapter binds a name with **no declared expectation**, or no longer binds a declared one — compatibility is never inferred from a name |

P8 stays as it was; a removed export is reported by both P8 and P10, a signature change behind an unchanged name by P10 only.

## Pull-request semantics (unchanged M2)

| Situation | Delta | Exit |
|---|---|---|
| a breaking change on head, consistent on base | `introduced` | 1 |
| the same incompatibility on base and head | `pre-existing` (never fails the gate) | 0 |
| inconsistent on base, consistent on head | `resolved` | 0 |
| unreadable on head, no finding on either side | listed `unevaluated` | 2 |
| a finding on one side, unreadable on the other | `undetermined` | 2 |

## Consumer-owned executable evidence (attestation handoff)

Static checks prove shape agreement, not behaviour. Behaviour is proven by running the **real producer against the real consumer** — which only the consumer's owner does, in its own repository, on its own runner. Repo Orchestrator **never executes, imports, fetches or triggers** these tests; it reads the attestation they produce.

Declared checks (`executable_checks` in the profile; an attestation for any other check is rejected):

| Relationship | Check id | Owner (runs it) | What it runs |
|---|---|---|---|
| R2 | `findings-roundtrip` | `adt` | ADL `buildFindingsExport` / `findingsExportJson` (checkout at the candidate ADL commit) on fixture diagnoses covering every status, severity and finding status and a mapped lever, each output fed to ADT `parseExport`; plus the production caller's defaults |
| R12 | `bench-runner-oracle` | `bench` | `ADL_ROOT=<clean candidate ADL checkout> npm test && npm run check:oracle` in a clean bench checkout (the [reproducibility guide](https://github.com/koydas/harness-bench/blob/fb3962fbbb721ad289416d1f7632fc3ace35c079/docs/REPRODUCIBILITY.md) §2 procedure, at a candidate ADL commit). **A candidate-revision smoke test is not a rerun of the published experiment**: historical pins (ADL `b3ca4026…`, bench `b25ed2a5…`) are untouched. |

Neither test exists yet in its repository; adding it is the owner's change there (no cross-repository write from here). Attestation format (`repo-orchestrator/compat-attestation`, version 1), [example](examples/attestations/findings-roundtrip.json):

| Field | Rule |
|---|---|
| `schema`, `schema_version` | `repo-orchestrator/compat-attestation`, `1` |
| `relationship`, `check` | a check declared in the selected profile |
| `revisions` | exactly the two endpoint ids → 40-hex commit SHAs the test ran at |
| `clean` | must be `true` (a modified checkout is not evidence about a commit) |
| `result` | `pass`, `fail` or `error` |
| `command`, `ran_at` | the command line; `YYYY-MM-DDTHH:MM:SSZ` |
| `counts`, `environment`, `url` (optional) | test counts; up to 10 string values (e.g. Node version); an `https` link to the run |
| `log` (optional) | `{path, sha256}`; `path` relative, below the attestation's directory |

What `analyze-pr --attestation FILE` (repeatable) does: validates it (malformed, undeclared, dirty, unknown field, log hash mismatch → `rejected`, listed with the reason); hashes it (its SHA-256 joins `inputs.attestations` and the result digest); verifies the log hash when the log is next to it (`log_verified`); matches `revisions` against the analysed **head pair** (PR head + pinned other side) → `head`, the base pair → `base`, else `stale`. Per touched relationship with a declared check, `executable` is the `head` result, `not_provided`, or `conflicting`. Only `head` matches count.

**It never changes the gate or the exit code.** Static deltas and executable results are separate sections ([example report](examples/compat-nested-break.md): a static `introduced` P9 break beside an attested `fail` of the round-trip at the same head pair). An attestation proves what someone ran at two commits, and the log hash proves the log's integrity, not its author. Without `--attestation` the report is exactly the M2 report. Any automated consumer CI trigger, GitHub status or check write, or a mandatory executable gate needs separate owner approval and design (ADR-0019).

### Manual, read-only review entry point

1. Read-only static analysis of the PR: `repo-orchestrator analyze-pr <owner/repo#n> --declarations declarations/compat --revisions expanded --no-store` (live: `GET` only; `contents: read`, `pull_requests: read`).
2. For each touched relationship with a declared check, the consumer's owner (or the PR author, by hand) runs the consumer test at the head pair shown in the report and writes the attestation and log.
3. Re-run with `--attestation <file>`; attach `pr-impact.md`/`pr-impact.json`, the attestation and its log to the review **by hand**. The reviewer decides; nothing is posted, merged or remediated by the tool.

## Evaluation

Offline: `tests/test_compat_eval.py`.

Committed PR records: `tests/fixtures/compat-pr/` (written by `python tests/compat_cases.py`, base = expanded pins, synthetic heads); snapshots: the unchanged `tests/fixtures/expanded`.

| PR | Change | Expected and observed |
|---|---|---|
| ADL #2301 | `findings[].severity` renamed `level` | introduced P9 `shape:producer`, exit 1; the same PR under `declarations/expanded` (P2 only) exits 0 |
| ADL #2302 | `decideGeneration` no longer exported | introduced P8 `exports:generation_core.mjs` and P10 `interface:generation_core.mjs`, exit 1 |
| ADL #2303 | `decideGeneration` made `async` | introduced P10 only (P8 consistent), exit 1 |
| ADL #2304 | additive producer field; optional destructured key | compatible, exit 0 |
| ADT #2305 | consumer accepts an extra severity | compatible, exit 0 |
| ADT #2306 | consumer stops accepting severity `info` | introduced P9 `shape:enums`, exit 1 |
| ADL #2307 | spread in the producer literal | unevaluated on head (P2 and P9), exit 2, never a pass |
| ADL #2308 | `decideGeneration(options)`: keys not visible | unevaluated on head (P10), exit 2 |
| ad hoc | consumer already narrowed, additive ADL PR | `pre-existing`, exit 0 |
| ad hoc | ADT PR widening a narrowed enum | `resolved`, exit 0 |
| ad hoc | finding on base, unreadable head | `undetermined`, exit 2 |

Plus scan-level positive/negative/incomplete cases for every rule above, profile isolation, malformed contracts, attestation matching (`head`/`base`/`stale`/`conflicting`/`rejected`, log verification, digest), and the CLI. Pinned snapshot under the profile: complete; all 8 new outcomes consistent (3 P9, 5 P10 covering 14 exports). The full M1–M3 suite is unchanged and green; CI also runs the #2301 CLI smoke step offline.

## Observations at the pinned revisions

- **A closed enum against an additive-values producer rule.** ADL ADR-0047 calls a new *value* additive (it keeps `schema_version`, [L42](https://github.com/koydas/autonomous-dev-loop/blob/488995bb19ac1f36d20706c904c03636dab92813/docs/adr/0047-findings-export-and-lever-table.md#L42)); ADT rejects any value outside its lists (`oneOf`, [L22-L26](https://github.com/koydas/ai-dev-tools/blob/9fbbc90ae3c4f836c4a4948cb2d6c3adf50d78d7/scripts/loop-insights.mjs#L22-L26)). A new severity emitted by ADL would break ADT without any version change. The contract closes the value sets for v1, so widening them is a declared contract change; ADL's emission of values is visible only to the round-trip test. Not a finding (no policy owns producer values); a question for the two owners.
- **A default the consumer rejects.** `buildFindingsExport` defaults `generatedAt = null` ([L27](https://github.com/koydas/autonomous-dev-loop/blob/488995bb19ac1f36d20706c904c03636dab92813/scripts/lib/findings_export.mjs#L27)); ADT requires a string. A local, point-in-time round-trip at the two pins (real producer → real parser, run by hand in a disposable workspace, not by this tool) accepted every status/severity/finding-status combination and rejected only that default. The production caller passes an ISO string ([`build_eval_site.mjs` L224, L255](https://github.com/koydas/autonomous-dev-loop/blob/488995bb19ac1f36d20706c904c03636dab92813/scripts/build_eval_site.mjs#L224)), so it is unreachable in production today: a case the `findings-roundtrip` test should pin, not a finding.

## Limits

- Narrow text extractors, one shape each: anything else is `cannot_evaluate`, never guessed.
- P9 does not check producer value types or values, `findings[].lever` contents on the producer side, the `lever.verified === false` constant the consumer requires, array caps or string lengths.
- P10's expectations are declarations from the bench call sites at one revision: a bench change to how it calls ADL (beyond binding names, which are cross-checked) needs a reviewed update; return shapes, behaviour, transitive imports and configuration (`ADL_CONFIG_DIR`) are out of scope.
- An attestation is only as trustworthy as whoever ran it; freshness is by commit SHA only.
