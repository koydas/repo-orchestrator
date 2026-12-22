# repo-orchestrator

**Cross-repository coherence for independent GitHub repositories: model how they relate, detect where one repository's claims about another have become false, and explain the impact with evidence a human can check.**

> **Status: M1, M2 and M3 implemented, M4–M5 design only, M6 first increment implemented.** [M1](docs/m1/README.md) is a working, read-only, deterministic scan of six public repositories: declared relationships, six policies (P1–P6), pinned evidence, Markdown and JSON reports, a local SQLite run store, no LLM. [M2](docs/m2/README.md) adds the impact analysis of one pull request: which other repositories it can break, falsify or outdate, and whether it introduces, leaves untouched or resolves each finding (read-only, deterministic, no GitHub write). [M3](docs/m3/README.md) adds an opt-in bounded investigation (`scan --investigate`): a read-only Investigator proposes a verdict on the claims code cannot decide (H2) and the intent of undetermined outcomes (H1); code verifies every quote and decides, a human validates, and a run replays offline bit for bit. **No live model call was made to build or test it** (the [evaluation](docs/m3/evaluation.md) replays a scripted Investigator). [M6](docs/m6/README.md) adds an opt-in `draft-reviews` command that drafts architecture reviews of a declared portfolio for a human to approve (no live model call was made either). Everything else below (remediation plans, optimization opportunities) is **intended**, not implemented. The throwaway [S0 spike](prototypes/langgraph-spike/README.md) validated LangGraph on synthetic data and stays isolated from M1 (outcome: all six experiments passed, with constraints; the framework decision is the owner's: [results](prototypes/langgraph-spike/docs/results.md), [ADR-0005](docs/adr/0005-langgraph-for-investigation-workflows-only.md), still Proposed). All ADRs except [ADR-0021](docs/adr/0021-maturity-review-drafting.md), including [ADR-0011](docs/adr/0011-m1-outcome-contracts-and-reproducible-reports.md) and [ADR-0012](docs/adr/0012-static-report-dashboard.md) written for M1 and [ADR-0013](docs/adr/0013-m2-pr-impact-contracts.md) written for M2, are Proposed.

## The problem

Repositories that are developed independently still make claims about each other. A consumer pins a producer's schema version. A deployment repository serves the model tags an application hard-codes. A profile states how many ADRs another repository holds. A toolbox decides how every consumer must declare it. Each repository's CI and reviewers check the repository they run in; **nothing checks the claims between them**.

An [opt-in expanded M1 profile](docs/m1/expanded-scope.md) also evaluates the eight-repository ecosystem, including Harness Bench and Repo Orchestrator, without changing the historical baseline. Daily scans apply [current governance](docs/adr/0020-current-governance.md) with `--declarations declarations/current`.

This is not hypothetical. Reading six public `koydas` repositories at fixed commits ([ecosystem baseline](docs/research/ecosystem-baseline.md)) found, among others:

- the profile README describing `agent-patterns` as having **17** patterns when it has **20**, despite the profile's own rule that descriptions must match the described repositories;
- the profile stating **59** ADRs for `autonomous-dev-loop`, which matches that repository's own README, while its ADR directory holds **65**: the drift is upstream, and a naive check would blame the wrong repository;
- a data contract (`findings.json`, `schema_version` 1) produced in one repository and consumed in another, kept in sync only by two constants that no shared check compares;
- a MetalLB address pool defined in one repository, with addresses claimed in two.

## Quick start (M1, M2, M3)

```bash
python -m venv .venv && . .venv/bin/activate && pip install -e '.[dev]'
repo-orchestrator scan                      # reads the six repositories at their default-branch HEAD (read-only, ~50 API requests)
repo-orchestrator scan --revisions baseline --offline --cache-dir tests/fixtures/baseline --as-of 2026-11-02   # the pinned baseline, no network
pytest                                      # unit tests + the offline M1 and M2 evaluations against committed fixtures
repo-orchestrator analyze-pr koydas/ollama-chat#<n>   # M2: impact of one pull request (read-only; --offline replays a recorded one)
pip install -e '.[investigation]'          # M3: the pinned LangGraph set (optional)
repo-orchestrator scan --revisions baseline --offline --cache-dir tests/fixtures/baseline --as-of 2026-11-02 --investigate \
  --replay tests/fixtures/investigation/scripted-baseline-recording.json   # M3, offline; live: ANTHROPIC_API_KEY instead of --replay
```

Exit codes: 0 no finding · 1 findings · 2 incomplete evaluation · 3 configuration/runtime error ([usage](docs/m1/usage.md)); for `analyze-pr` 1 means an *introduced* finding, and a pre-existing finding never fails it ([usage](docs/m2/usage.md)); with `--investigate` a fifth code, 4, means a human validation is pending and `insufficient_evidence` is exit 2, never a pass ([usage](docs/m3/usage.md)). On the pinned baseline the scan reports exactly the two documented inconsistencies (D1, D2, with D2 attributed to `autonomous-dev-loop`'s own README), two policy questions (N2, H1) and no false finding on the negative controls ([evaluation](docs/m1/evaluation.md)).

## Report dashboard (M1)

GitHub Actions scans eight public repositories daily at 11:17 UTC. The [dashboard](https://koydas.github.io/repo-orchestrator/) shows the latest live scan, next scheduled scan and changes since the previous comparable complete scan. The CLI default remains six repositories.

`repo-orchestrator dashboard` turns the `report.json` files into a static, read-only site: **Overview** (latest run), **Reports** (history) and **Report** detail (findings, other outcomes, pinned evidence). No service, no script, no new dependency; confirmed inconsistencies, unknowns and policy questions are never mixed, and a partial run says it may be missing findings. The mockup below is the visual reference; what it shows that M1 does not produce (coherence percentages, trends, a "Run" button) is deliberately not implemented. Each finding carries three human-gated drafts, **Open issue**, **Create prompt** and **Create PR**: pre-filled GitHub links and a text block, nothing is created by the dashboard ([ADR-0014](docs/adr/0014-finding-actions-as-human-submitted-drafts.md)) ([details](docs/m1/dashboard.md#the-mockup-is-a-reference-not-a-specification), [ADR-0012](docs/adr/0012-static-report-dashboard.md)).

![Visual mockup of the report dashboard: overview and report detail, dark theme](docs/m1/assets/dashboard-mockup.webp)

```bash
repo-orchestrator dashboard --reports reports --out _site   # then open _site/index.html
```

## What this project intends to do

The table states the **intent**; the *Implemented* column says what exists today (M1, M2 and M3).

| Capability | Intent | Implemented |
|---|---|---|
| Relationship model | Typed edges between repositories (runtime contract, deployment, shared resource, tooling adoption, documentary, conceptual), declared by humans, with optional proposals from observers | **Implemented** for declared edges (R1–R11; additional edges in the expanded profile); observers and proposals: no |
| Coherence policies | A divergence is a finding only if a policy with a named authority says it matters; intentional divergence is recorded as an expiring exception | **Implemented**: P1–P6 (plus P9, P10 in the opt-in [contract-compatibility profile](docs/m2/contract-compatibility.md); plus P8 in the expanded profile), precedence, exceptions, policy conflicts, policy questions; **P7 (M3)**: a reasoning-assisted policy for declared qualitative claims (H2) |
| Deterministic checks first | Versions, tags, addresses, counts and references are compared in code; an LLM investigates only what code cannot decide | **Implemented**: M1 and M2 contain no LLM; M3 adds exactly one LLM-calling component (the Investigator), opt-in, whose proposals code verifies |
| Evidence | Every finding cites both repositories at pinned commits, with quotes verified in code; authentic evidence and a validated conclusion are separate statuses, so a verified quote never confirms a claim on its own | **Implemented**: `verified` / `validated_by_check` for deterministic checks; M3 adds `supported` / `unverified` / `refuted`, `validated_by_human`, located exact-match quote verification and entailment checks |
| PR impact | For a pull request, which other repositories it can break, falsify or outdate, and whether it introduces or resolves a finding | **Implemented (M2)**: `analyze-pr`, base and head snapshots, one hop, impact class by relationship type, `introduced` / `pre-existing` / `resolved` / `undetermined` by fingerprint; pre-existing never fails the gate; U1–U5 replayed as PRs ([evaluation](docs/m2/evaluation.md)) |
| Bounded investigation | An LLM may propose; code decides. Read-only tools over pinned snapshots, every quote verified at its location, `needs_validation` for a human, budgets as code constants, offline replay | **Implemented (M3)**: [docs](docs/m3/README.md); `scan --investigate` only, H2 and H1 declared, LangGraph confined to one module |
| Remediation plans | Ordered steps per repository with a prevention step; ADR conflicts reported as checked, candidate or not examined, and an unresolved conflict blocks approval; approved by a human, never merged by the system | Not implemented (M4). Findings carry fix sites and an investigation list |
| Optimization opportunities | Improvements that are not violations (propagate a proven guardrail, consolidate a genuinely shared contract, remove duplicated maintenance), each with pinned benefit evidence, cost, risk and the coupling it creates, decided by a human; never "make it uniform" | Not implemented (M5) |

**Not a code reviewer** (one bounded exception: [M6](docs/m6/README.md) drafts a declared criterion). A reviewer reads one diff in one repository. This system reads the relationships between repositories and asks whether a claim on one side is still true on the other. It does not lint, test, or review code quality, and it does not enforce identical conventions where nothing depends on them.

**Coherence is not uniformity.** The baseline also records divergences that must **not** be reported: ADR naming formats that differ across repositories with no consumer, `new-adr` procedures duplicated in five repositories because an accepted ADR says skills belong to each repository, a settings file that differs from a toolbox ADR's literal text for a documented reason.

## Architecture (M1, M2 and M3 implemented; the rest proposed)

```mermaid
flowchart LR
    repos[("GitHub repositories<br/>read-only, pinned SHAs")] --> col["Collector"]
    decl["Declarations (Git)<br/>relationships · contracts ·<br/>policies · exceptions"] --> grf["Relationship graph"]
    col --> grf --> eng["Policy engine<br/>deterministic checks"]
    eng -- "undecidable candidates (M3)" --> inv["Investigator (M3; M6 drafting)<br/>bounded LLM, read-only"]
    inv -- "claims + quotes" --> eng
    grf --> imp["Impact analyzer"]
    eng --> imp
    eng --> plan["Remediation planner"]
    imp --> plan
    plan --> gate{{"Human review"}}
    gate --> report["Report<br/>Markdown + JSON"]
    report --> dash["Static dashboard<br/>read-only, M1"]
```

The [M1 data flow as implemented](docs/m1/README.md#data-flow-as-implemented) covers the Collector, Relationship graph, Policy engine, report and run store, and the [M2 data flow](docs/m2/README.md#data-flow-as-implemented) adds the pull-request boundary and the Impact analyzer; the Investigator and Remediation planner above are the M3–M4 design. One Python process, one SQLite file, no services. The Investigator is the only component that calls an LLM, and its output is verified in code before it can become a finding. LangGraph is the candidate engine for the investigation and approval workflow only; the isolated S0 spike [validated it](prototypes/langgraph-spike/docs/results.md) on synthetic data, with explicit constraints, without coupling the core to it. Details: [architecture](docs/architecture.md), [workflows](docs/workflows.md).

## Example scenarios

Grounded in the [baseline](docs/research/ecosystem-baseline.md). The first four are reproduced by the M1 evaluation as in-memory mutations of pinned snapshots (U1–U4) or as findings (D1, D2), where M1 reports the *resulting state* of a snapshot; M2 replays U1–U5 as pull requests and reports what the *change* does ([results](docs/m2/evaluation.md)). The last two are M5 and not implemented.

| Scenario | Result (rows 1–3: M2 behaviour, replayed offline; row 4: M1; rows 5–6: M5, not implemented; "plan" is M4) |
|---|---|
| A PR in `autonomous-dev-loop` bumps `FINDINGS_SCHEMA_VERSION` to 2 | `ai-dev-tools` `scripts/loop-insights.mjs` listed as a consumer that will reject the export (impact: breaks, introduced); plan (M4): consumer accepts both versions first, then the producer |
| A PR in `ollama-chat` changes `VISION_MODEL` | `gitops-homelab` does not pull the new tag (breaks, introduced). The manifest comment naming the consumer that becomes false is not detected |
| A PR in `gitops-homelab` claims `192.168.1.244` | Collision with `ollama-chat` `k8s/service.yaml` (shared resource; breaks, introduced) |
| Baseline scan of the profile | Pattern count drift reported against the profile; ADR count drift attributed to `autonomous-dev-loop`'s README first |
| `status.json` is kept "same shape" by convention in two repositories | Opportunity (M5): a shared schema artifact, with the runtime-only detection risk as benefit evidence and the new cross-repository artifact as cost |
| A consolidation of the five `new-adr` skills is considered | Discarded at opportunity assessment: it contradicts `ai-dev-tools` ADR-018, which keeps skills per repository |

## Principles

- Deterministic checks before LLM reasoning; the LLM never decides a verdict.
- Every finding has evidence on both sides, pinned to commits, and a categorical verification status.
- Uncertainty is explicit: evidence `verified`, `supported`, `unverified`, `refuted`; validation of the conclusion as a separate status; intent `accidental`, `intentional`, `undetermined`.
- Relationships and policies are declared and reviewed in Git; inferred ones are proposals.
- Read-only first; every write, when it exists, is approved per item by a human. No merges.
- Stateful, resumable investigations, with budgets as code constants.
- Minimal operations: one process, one file, no infrastructure.

## Milestones

| Milestone | Scope | Status |
|---|---|---|
| M0 Design | Documentation and ADRs | **In review** |
| S0 LangGraph validation spike | Isolated, throwaway: checkpoints, interrupts, fan-out, budget guard; before or alongside M1 | **Executed, in review**: experiments A–F pass (81 tests); recommends adopting LangGraph for M3 with constraints; ADR-0005 still Proposed ([results](prototypes/langgraph-spike/docs/results.md)) |
| M1 Deterministic baseline | Six repositories, six deterministic policies, local report, evaluation set | **Implemented, in review**: [docs](docs/m1/README.md), offline evaluation green, live read-only scan recorded ([evaluation](docs/m1/evaluation.md)) |
| M2 PR impact | Cross-repository impact of a PR, base/head comparison | **Implemented, in review**: [docs](docs/m2/README.md), offline evaluation green ([results](docs/m2/evaluation.md)) |
| M3 Bounded investigation | LangGraph-backed Investigator, quote verification, claim validation, human interrupts | **Implemented, in review**: [docs](docs/m3/README.md), offline evaluation green on recorded responses ([results](docs/m3/evaluation.md)); no live model call was made |
| M4 Remediation plans | Ordered plans, three-tier ADR compatibility, regression detection | Not started |
| M5 Optimization opportunities | Opportunity lifecycle, benefit/cost/risk assessment, human decision | Not started |
| M6 Maturity review drafting | Draft portfolio maturity reviews for human approval; first increment: architecture review ([ADR-0021](docs/adr/0021-maturity-review-drafting.md), Accepted) | **First increment implemented**: [docs](docs/m6/README.md), offline tests on scripted answers; no live model call was made |

Deferred, each behind its own ADR: PR comments, coordinated issues and PRs, automatic relationship discovery, longitudinal metrics. See [MVP](docs/mvp.md).

## Documentation

| Document | Contents |
|---|---|
| [Vision](docs/vision.md) | Goals, non-goals, users, success criteria, differentiation |
| [Architecture](docs/architecture.md) | Components, boundaries, data flow, orchestration, security, complexity budget |
| [Domain model](docs/domain-model.md) | Entities, relationship types, invariants, finding lifecycle, uncertainty model |
| [Coherence model](docs/coherence-model.md) | Meaningful inconsistency, scopes, precedence, exceptions, prioritization, evidence, MVP policies |
| [Workflows](docs/workflows.md) | Baseline scan (W1, implemented), PR analysis (W2, implemented), bounded investigation (W3, implemented), LangGraph workflow (implemented), failure handling, human intervention |
| [MVP](docs/mvp.md) | Scope, milestones, deferred capabilities, evaluation design |
| [S0 spike](prototypes/langgraph-spike/README.md) | LangGraph validation on synthetic data: architecture, experiments A–F, results, recommendation |
| [Ecosystem baseline](docs/research/ecosystem-baseline.md) | Verified relationships and inconsistencies, hypotheses, open questions, with revisions |
| [M1](docs/m1/README.md) | What is implemented: usage, declarations, policies, report format, evaluation, limitations |
| [Report dashboard](docs/m1/dashboard.md) | Static, read-only viewer for the reports (Overview, Reports, Report detail) and its GitHub Pages deployment |
| [M2](docs/m2/README.md) | What is implemented for PR analysis: usage, impact model, report format, evaluation, limitations |
| [M3](docs/m3/README.md) | What is implemented for the bounded investigation: usage, report format, budgets, evaluation, limitations |
| [M6](docs/m6/README.md) | Review drafting: usage, approval, what code decides, budgets, limitations |
| [ADRs](docs/adr/README.md) | Twenty-one decisions, one accepted |
| [Claude Code](docs/claude-code.md) | `ai-dev-tools` toolbox, repository rules (`CLAUDE.md`) and skills |

## Relation to the rest of the ecosystem

- [`autonomous-dev-loop`](https://github.com/koydas/autonomous-dev-loop) reviews PRs inside one repository with tool evidence, impact analysis and document evidence; its ADR-0039 prototypes LangGraph for a single-repository write loop. This project addresses what happens **between** repositories, read-only, and reuses its lessons (code-checked quotes, verification statuses, caps as constants).
- [`ai-dev-tools`](https://github.com/koydas/ai-dev-tools) provides the human-gated interactive toolbox; its "human as gate" model applies here unchanged.

## License

[MIT](LICENSE)
