# ADR Index

Architecture Decision Records for `repo-orchestrator`. All records are **Proposed** except ADR-0021, which is **Accepted**. A record becomes Accepted only by an explicit decision of the repository owner, recorded in the file.

Format: `NNNN-kebab-title.md`, sections Context / Decision / Rationale / Alternatives considered / Consequences / Open questions. Numbers are sequential and never reused; an accepted record is superseded, not edited.

## Records

| ADR | Title | Status |
|---|---|---|
| [ADR-0001](./0001-cross-repository-coherence-as-product-boundary.md) | Cross-repository coherence is the product boundary | Proposed |
| [ADR-0002](./0002-explicit-typed-relationship-model.md) | Relationships are explicit, typed and declared before they are inferred | Proposed |
| [ADR-0003](./0003-policy-driven-coherence-with-scoped-exceptions.md) | Coherence is policy-driven, scoped, and admits recorded exceptions | Proposed |
| [ADR-0004](./0004-deterministic-checks-before-agentic-reasoning.md) | Deterministic checks first; bounded agentic reasoning only where they cannot decide | Proposed |
| [ADR-0005](./0005-langgraph-for-investigation-workflows-only.md) | LangGraph orchestrates the investigation and approval workflow; the deterministic core stays plain Python | Proposed |
| [ADR-0006](./0006-evidence-provenance-uncertainty-and-reproducibility.md) | Evidence is pinned to revisions, findings carry an explicit verification status, and every run is reproducible | Proposed |
| [ADR-0007](./0007-read-only-operation-and-human-gated-remediation.md) | Read-only operation first; remediation is planned by the system and approved by a human | Proposed |
| [ADR-0008](./0008-git-declarations-and-local-sqlite-state.md) | Declarations live in Git; runtime state lives in one local SQLite file | Proposed |
| [ADR-0009](./0009-optimization-opportunities-as-first-class-output.md) | Optimization opportunities are a first-class output with their own lifecycle | Proposed |
| [ADR-0010](./0010-claude-code-toolbox-adoption.md) | Adopt the ai-dev-tools toolbox and the ecosystem's Claude Code conventions | Proposed |
| [ADR-0011](./0011-m1-outcome-contracts-and-reproducible-reports.md) | M1 outcome contracts, reproducible reports and run identity | Proposed |
| [ADR-0012](./0012-static-report-dashboard.md) | A static, read-only report dashboard generated from `report.json` | Proposed |
| [ADR-0013](./0013-m2-pr-impact-contracts.md) | M2 pull-request analysis contracts: change set, impact, delta, gate and persistence | Proposed |
| [ADR-0014](./0014-finding-actions-as-human-submitted-drafts.md) | Finding actions on the dashboard are human-submitted drafts | Proposed |
| [ADR-0015](./0015-m3-llm-boundary-budgets-and-replay.md) | M3 LLM boundary, code-constant budgets, and recorded-response replay | Proposed |
| [ADR-0016](./0016-m3-reasoning-verification-and-validation.md) | M3 reasoning claims: quote verification, validation, entailment checks and exit codes | Proposed |
| [ADR-0017](./0017-m3-investigation-state-and-langgraph-confinement.md) | M3 investigation state: LangGraph confined to one module, checkpoints, ledger and a separate decision namespace | Proposed |
| [ADR-0018](./0018-dashboard-shell-from-the-shared-site-kit.md) | The dashboard shell is a vendored copy of the shared site kit | Proposed |
| [ADR-0019](./0019-contract-compatibility-and-attested-executable-evidence.md) | Versioned compatibility contracts (P9, P10) and consumer-attested executable evidence at the PR boundary | Proposed |
| [ADR-0020](./0020-current-governance.md) | Current adoption and counting decisions | Proposed |
| [ADR-0021](./0021-maturity-review-drafting.md) | Draft maturity reviews for a declared portfolio, approved by a human | Accepted |

## Dependencies between records

```mermaid
flowchart LR
    A1["0001 Product boundary"] --> A2["0002 Relationships"]
    A1 --> A3["0003 Policies & exceptions"]
    A2 --> A3
    A3 --> A4["0004 Deterministic first"]
    A4 --> A5["0005 LangGraph scope"]
    A4 --> A6["0006 Evidence & status"]
    A1 --> A7["0007 Read-only, human gate"]
    A5 --> A8["0008 Persistence"]
    A6 --> A8
    A7 --> A8
    A3 --> A9["0009 Opportunities"]
    A6 --> A9
    A7 --> A9
    A3 --> A10["0010 Toolbox adoption"]
    A4 --> A11["0011 M1 outcomes & reports"]
    A6 --> A11
    A8 --> A11
    A11 --> A12["0012 Static report dashboard"]
    A6 --> A12
    A7 --> A12
    A8 --> A12
    A7 --> A13["0013 M2 PR impact contracts"]
    A11 --> A13
    A6 --> A13
    A8 --> A13
    A12 --> A14["0014 Finding actions"]
    A7 --> A14
    A4 --> A15["0015 M3 LLM boundary & replay"]
    A6 --> A15
    A8 --> A15
    A15 --> A16["0016 M3 verification & validation"]
    A6 --> A16
    A5 --> A17["0017 M3 state & LangGraph"]
    A8 --> A17
    A15 --> A17
    A16 --> A17
    A12 --> A18["0018 Shared site shell"]
    A14 --> A18
    A13 --> A19["0019 Contract compatibility & attestations"]
    A2 --> A19
    A7 --> A19
    A12 --> A20["0020 Current governance"]
    A1 --> A21["0021 Maturity review drafting"]
    A7 --> A21
    A14 --> A21
    A15 --> A21
    A16 --> A21
```
