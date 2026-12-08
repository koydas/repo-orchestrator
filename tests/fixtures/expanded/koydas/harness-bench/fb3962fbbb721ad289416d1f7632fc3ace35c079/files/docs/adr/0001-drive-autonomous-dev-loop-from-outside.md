# ADR-0001: The bench drives autonomous-dev-loop from the outside instead of living in its evals

- **Date:** 2026-11-27
- **Status:** Proposed

## Context

The research programme tests one thesis: *the reliability of an agentic development system is a property of the platform around the model, not of the model.* The platform is split into three levers, persistent context (C), structural constraints (S) and closed verification (V), and the model (M) is an interchangeable OpenAI-compatible endpoint. The predictions compare **configurations of the platform**: vary C/S/V at a fixed M, vary M at a fixed C/S/V.

`autonomous-dev-loop` (ADL) already has an offline eval harness ([ADL ADR-0027](https://github.com/koydas/autonomous-dev-loop/blob/main/docs/adr/0027-offline-eval-harness.md)) and an isolated grader for executable evals ([ADL ADR-0052](https://github.com/koydas/autonomous-dev-loop/blob/main/docs/adr/0052-isolated-grader-for-executable-evals.md)). Its evals answer a different question: *is this stage, with these prompts and this model, good enough to ship?* Each suite scores **one stage** with every guard on, on a dataset versioned with that stage's prompts, and its gates only ever tighten ([ADL ADR-0031](https://github.com/koydas/autonomous-dev-loop/blob/main/docs/adr/0031-eval-gates-are-a-ratchet.md)).

Observed constraints (see [`docs/inventory.md`](../inventory.md) §3):

- ADL's gates cannot be switched off by configuration, by design ([ADL ADR-0021](https://github.com/koydas/autonomous-dev-loop/blob/main/docs/adr/0021-protected-write-path-denylist.md) rejected an opt-in flag; [ADL ADR-0054](https://github.com/koydas/autonomous-dev-loop/blob/main/docs/adr/0054-provider-admission-invariants.md) rejects per-provider exceptions in config).
- Its clients send no `seed`, and its Anthropic path sends no temperature.
- The pure parts of each stage are importable: `generation_core.mjs` was written to be shared with a generation eval, and `eval_grader.mjs` exports `evaluatePatch`.

## Decision

`harness-bench` is a separate repository that **imports ADL's pure modules from a pinned checkout** and composes them according to a configuration `{C, S, V, M, seed, temperature}`.

1. **ADL is a library here, not a host.** The bench imports `generation_core`, `output_writer`, `static_verifier` and `eval_grader` from `ADL_ROOT` (default `~/dev/autonomous-dev-loop`) and records the commit SHA of that checkout in every run. It never writes to ADL.
2. **The bench owns the model call.** One minimal OpenAI-compatible client (`src/model.mjs`) sends `seed`, `temperature` and `reasoning_effort`, and reads the provider's `usage`. M is then the same code path in every configuration, and the endpoint is the only thing that changes when M changes.
3. **Levers are composed, never toggled inside ADL.** "V off" means the bench does not call the guard; it does not mean ADL has a switch. ADL keeps its invariants.
4. **The oracle is ADL's grader, unchanged.** Hidden tests, existing tests (regressions) and tampering checks run through `evaluatePatch`, with fixtures and graders pinned by SHA-256. The oracle is never a lever: it runs the same way in every configuration.
5. **Results are the bench's own.** Runs are written to `results/` in this repository, in a scorecard whose fields extend the ADR-0027 scorecard with the configuration.

## Alternatives Considered

- **A new suite inside ADL's evals.** Reuses everything, but a suite scores a stage with its guards on, and comparing "guards off" would need the very flag ADL refuses. It would also put configuration-comparison runs into a history that feeds a ratchet. Rejected.
- **Configuration flags in ADL** (`ADL_GUARDS=off`, …). Turns a research need into a production attack surface: one variable would disable the write guard on a path that can reach `main`. Rejected for the reason of ADL ADR-0021.
- **Re-implement the stages in the bench.** Independent, but then the bench measures a copy, not ADL. Rejected: what is scored must be what production runs (ADL ADR-0052, point 6).
- **Fork ADL.** Same as re-implementing, with drift on top. Rejected.

## Consequences

- ✅ C/S/V can be varied, V included, without weakening ADL.
- ✅ Every run is tied to an ADL SHA, a dataset digest, a model and a seed: it can be reproduced or replayed.
- ✅ M is a pure endpoint swap, which is what prediction 1 needs.
- ⚠️ The bench depends on the shape of ADL's internal modules, which are not a published API. A refactor in ADL can break the bench; the pinned SHA makes the break visible instead of silent.
- ⚠️ Importing `config.mjs` loads ADL's `config/models.yaml` and `config/protected-paths.yaml`. The bench sets `ADL_CONFIG_DIR` to its own overlay (`adl-config/`) so the fixtures are judged by the floor, not by ADL's self-protection list (ADL ADR-0044).
- ⚠️ The model call is not ADL's `callLLM`: retries, fallback and budgets of ADL are not part of M here. That is intended (a fallback would mix models inside a series) and is stated in every scorecard.
