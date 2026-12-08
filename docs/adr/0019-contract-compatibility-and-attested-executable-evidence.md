# ADR-0019: Versioned compatibility contracts and consumer-attested executable evidence at the PR boundary

- **Date:** 2026-12-08
- **Status:** Proposed

## Context

P2 compares `schema_version` and the top-level key set of a JSON contract (R2, R3); P8 (#22) checks that each name the Harness Bench adapter binds is a direct ADL export (R12). Neither proves the nested shape of `findings.json` (required fields, types, accepted values), nor that a consumed ADL function still has the shape its callers rely on (sync or async, arguments, object keys, members). A breaking ADL change can leave both repositories' own tests green: ADL tests its producer (`adl@488995bb scripts/tests/findings_export.test.mjs`), ADT tests its parser (`adt@9fbbc90a tests/loop-insights.test.mjs`), and nothing exercises one against the other. Issue #23 asks for stronger static checks at the pull-request boundary and for a way for consumer-owned executable tests to provide evidence, while M2 semantics, exit codes, read-only operation and historical benchmark pins stay unchanged and Repo Orchestrator never executes analysed code.

## Decision

1. **A contract profile.** `declarations/compat/extension.yaml` `extends: expanded` and may only attach *new* contract blocks to relationships the parent declares and add optional policies. It adds no repository, relationship, pin set or permission, and replaces nothing; the six-repository and expanded profiles produce byte-identical reports.
2. **Versioned contracts are declarations.** `json_shape` (R2: required nested paths, types, nullability, accepted values, `contract_version`) and `adl_interface` (R12: per consumed export, kind, sync/awaited use, positional arguments, destructured keys, members, with the consumer call sites as evidence at a pinned `consumer_revision`). They are reviewed like any declaration (ADR-0002); no policy derives a contract from either side.
3. **Two deterministic, opt-in policies.** P9 (`shape:producer`, `shape:consumer`, `shape:enums`) and P10 (`interface:<module>`) compare each side with the contract at the compared revisions. Additive changes are compatible; removed, retyped or narrowed paths, async-for-sync, ignored arguments, newly required parameters or keys, missing members and kind changes are breaks; any shape the narrow extractors cannot read, a parameter whose keys are invisible, or a binding with no declared expectation is `cannot_evaluate`. P2 and P8 are retained unchanged.
4. **M2 is reused as is.** Touched relationships are evaluated on base and head; the deltas, the gate rule (a pre-existing finding never fails a PR gate by itself) and exit codes 0/1/2/3 are those of ADR-0013.
5. **Executable evidence is attested, never executed.** A consumer runs its own compatibility test (its code, its checkout, its machine or CI) against a candidate pair of commits and writes an attestation (`repo-orchestrator/compat-attestation` v1: relationship, declared check id, both commit SHAs, clean checkout, result, command, time, optional counts and log SHA-256). `analyze-pr --attestation FILE` reads it, rejects it if malformed, undeclared, dirty or its log hash does not match, and matches its SHAs to the analysed head pair (`head`), base pair (`base`) or neither (`stale`). Only `executable_checks` declared in the profile are accepted.
6. **Static and executable results are reported apart.** Attestations appear in `executable_verification` (and their digests in `inputs.attestations`) only when given; they **never change the gate or the exit code**. A mandatory executable gate, an automated consumer CI trigger, or any status/check write needs a separate owner decision and its own ADR.

## Rationale

- A declared, versioned contract makes "compatible" a reviewable statement instead of an inference from names or key sets, and makes contract drift visible as a declaration change.
- Reading what a consumer validates (its validator calls) and what a producer emits (its document literal) is static, cheap and deterministic; types and values produced at run time are not, which is exactly what the consumer's own test can show.
- Attestation keeps the trust boundary of ADR-0007: the tool reads data, never runs analysed code, and asks for no write permission or network beyond M2.

## Alternatives considered

- **Extend P2 and P8 in place.** Rejected: their outcomes are part of the recorded baseline and expanded evaluations; a new version would change historical reports.
- **Infer the contract from the consumer at each run.** Rejected: a contract that moves with either side cannot detect drift; the consumer is used as evidence for the declaration instead.
- **Run the consumer's tests from Repo Orchestrator.** Rejected: it executes analysed code, needs Node and checkouts of other repositories, and breaks the read-only boundary.
- **Make a failing attestation fail the gate.** Kept out: attestations are produced outside this tool and their freshness is the producer's responsibility; gating on them changes M2 verdict semantics and needs the owner.
- **Trigger consumer CI.** Rejected: a cross-repository write (workflow dispatch), outside the authorized scope.

## Consequences

- ✅ An ADL PR that renames a nested `findings.json` field, removes or changes a consumed export behind an unchanged name, or an ADT PR that narrows accepted values, is an introduced finding; the same PRs pass P2/P8 alone.
- ✅ Insufficient evidence stays incomplete (exit 2), never a pass; the historical profiles, fixtures and Harness Bench pins are untouched.
- ✅ Executable results are attributable to exact commits and verifiable logs, beside the static result.
- ⚠️ The contracts must be maintained: a legitimate consumer change (new required field, new call) needs a reviewed contract update and `contract_version` bump; until then the run is a finding or incomplete.
- ⚠️ Producer value types and enum values are not statically checked (they come from other modules at run time); this is the role of the attested round-trip test, which does not exist yet in the consumer repositories.
- ⚠️ An attestation is a claim by whoever ran the test; a matching log hash proves integrity of the log, not who produced it.

## Open questions

- Should an attested executable result ever be part of the gate, and with what freshness rule? (Owner decision.)
- Will ADT and Harness Bench adopt the attestation format for their tests (their own decision, in their repositories)?
