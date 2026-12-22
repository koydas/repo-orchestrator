# ADR-0021: Draft maturity reviews for a declared portfolio, approved by a human

- **Date:** 2026-12-22
- **Status:** Accepted (owner, 2026-12-22; milestone M6, not implemented)

## Context

`engineering-maturity` scores a portfolio on a ladder from 0 to 5 and keeps what code cannot decide as `unknown` until an operator writes a review. A review is bound to the captured revisions, carries a level, a reviewer, a rationale and evidence for every level claimed, and a new revision invalidates it (`engineering-maturity@9e7f55f engineering_maturity/maturity.py:52-88`, `README.md:54`). Writing those reviews by hand, one repository at a time, is repeated after every commit. A run on 2026-12-22 over nine public repositories had 0% reviewed weight, and its automatic checks alone could not exceed about 23% (System) and 20% (Signal).

This system already has the needed shape: a bounded Investigator proposes, code verifies located quotes and a human decides ([ADR-0004](0004-deterministic-checks-before-agentic-reasoning.md), [ADR-0016](0016-m3-reasoning-verification-and-validation.md)). But assessing one repository on its own is outside the product boundary ([ADR-0001](0001-cross-repository-coherence-as-product-boundary.md) §3 and §4).

## Decision

1. **One bounded exception to ADR-0001 §3 and §4.** This system may assess a single repository **only** to draft a review of a criterion declared by the portfolio's evaluator. It does not become a code reviewer: no free-form review, no lint, no test execution, no criterion of its own. ADR-0001 stays in force for everything else.
2. **Ownership is split.** `engineering-maturity` owns the criteria, the review queue, the ledger format and the score. This system drafts ledger entries and computes no score. The only exchange is files: `review-queue.json` in, drafts and an approved ledger out.
3. **Opt-in, declared.** A separate command reads a queue against its own profile under `declarations/`, which names the repositories and the criteria it may draft, with the question asked for each. A queue entry outside the profile is rejected. Text from the queue is data, never instructions. `scan` and `analyze-pr` stay byte-identical.
4. **Same LLM boundary.** C5 stays the only component that calls a model, with read-only tools over snapshots pinned to the revisions in the queue ([ADR-0015](0015-m3-llm-boundary-budgets-and-replay.md)). Budgets for drafting are separate code constants. State lives in its own store namespace.
5. **Code bounds the level.** The model proposes a level and quotes; code verifies every quote (ADR-0016 §2) and lowers the proposal to what the evidence supports:
   - 1 needs a verified quote of the documented requirement or claim;
   - 2 also needs a verified quote of an implementation file in each reviewed repository;
   - 3 also needs a successful completed CI run at the same revision that exercises the claimed behaviour. Code checks the run; a human confirms what it exercises;
   - 4 and 5 are never drafted: they rest on dated real executions that only the operator can attest.
   A failed budget, a malformed answer or an unverified quote gives no draft, and the criterion stays `unknown`. Failing to find something is not proof that it is absent: level 0 is only raised as a candidate defect for the human.
6. **Only a human completes a review.** A draft has an empty `reviewer`, which the evaluator already rejects. Approval, per item, fills it. An approval is never carried to a new revision. When the cited files are unchanged, the previous decision may be shown next to the new draft, and it still needs a new approval.
7. **Improvements are drafts.** Each item may carry the next step toward the next level, and suspected defects may be written as candidates for the evaluator's findings ledger. Issue or PR text follows [ADR-0014](0014-finding-actions-as-human-submitted-drafts.md): a human submits it. No GitHub write and no write permission ([ADR-0007](0007-read-only-operation-and-human-gated-remediation.md)).
8. **One criterion first.** The first increment drafts only the architecture review, across every declared repository. It is extended only if the owner judges the drafts worth approving, from reported counts: drafts produced, quotes verified, approved unchanged, approved after correction, rejected, and cost per approved review.

The owner accepted this ADR on 2026-12-22 and named the milestone **M6**. `CLAUDE.md` states what M6 authorizes: the first increment of §8.

## Rationale

- Drafting removes the writing, which is repeated at each revision. The judgement stays with the operator, so a review remains attributable operator evidence.
- Keeping the rubric and the score in the evaluator avoids two definitions of the same ladder.
- Code-side ceilings stop a fluent answer from raising a score it has no evidence for.
- One criterion across repositories makes drafts comparable and measures the model before the queue grows.

## Alternatives considered

- **Keep the boundary and write reviews by hand.** Viable, and the fallback if drafts are rejected as noise. Its cost recurs with every commit.
- **Put the Investigator in `engineering-maturity`.** It keeps ADR-0001 intact, but duplicates pinned reading, quote verification, budgets, replay and human decisions, and adds a model to a tool that has none.
- **Express each criterion as a cross-repository relationship** with the evaluator's profile. Rejected: it meets the wording of ADR-0001 §4 while hiding that the assessment is about one repository.
- **Let verified quotes set the level without approval.** Rejected: a verified quote proves the text exists, not that the reasoning is right (ADR-0004).

## Consequences

- ✅ Review drafts can be regenerated for every declared repository after a change.
- ⚠️ The product boundary gets an exception, and ADR-0001's test ("does it need two repositories?") no longer covers every feature.
- ⚠️ The operator still approves every item at every new revision. If approving becomes rubber-stamping, the score stops meaning anything.
- ⚠️ No live model call had been made when M3 was built ([evaluation](../m3/evaluation.md)), so quote accuracy, cost and budget sizing for this use are unmeasured.
- ⚠️ Drafts stop at level 3.
- ⚠️ `task-coordinator`, `sync-engine` and `fullstack-pilot` are in the portfolio but not analyzed by this system today, so the new profile has to declare them.

## Open questions

- Are the current per-investigation token limits enough for an architecture review?
- Can a consumer attestation ([ADR-0019](0019-contract-compatibility-and-attested-executable-evidence.md)) count toward level 3, given that the ledger accepts only repository URLs?
