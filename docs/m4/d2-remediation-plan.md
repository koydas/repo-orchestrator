# M4 design: the first read-only remediation plan, on D2

> **Status: proposed design, not implemented.** M4 (C6 Remediation planner, [W5](../workflows.md#w5-remediation-planning-m4)) has not started ([MVP](../mvp.md#milestones)). This page is a worked example for a maintainer to review. It shows what a first plan should contain. It authorizes no code, no approval gate, no GitHub write and no change to any analyzed repository.

## Purpose and scope

The page writes one remediation plan by hand, for the baseline inconsistency **D2** ([ecosystem baseline](../research/ecosystem-baseline.md#verified-inconsistencies)). C6 would later have to produce a plan of this kind. D2 is used as a **historical fixture**: every fact below is read at the pinned baseline revisions. Nothing here claims what the repositories say today.

The plan is only text. It names fix sites, their order, how to check each step without writing anything, and when to stop. No step is executed by this project ([ADR-0007](../adr/0007-read-only-operation-and-human-gated-remediation.md)).

Out of scope, each a separate decision: M4 code, the plan approval gate, any GitHub write to an analyzed repository, automatic issues or PRs, the regression lifecycle of findings, and M5 opportunity discovery.

## Inputs

| Input | Value | Source |
|---|---|---|
| Declared policy | **P1** "Profile counts match the described repositories". Authority: `koydas CLAUDE.md:3`, *"Repo descriptions in the README must match the repos' own READMEs (counts of ADRs/tests/patterns drift)."* | [coherence model](../coherence-model.md#mvp-policy-catalog); `declarations/policies.yaml` (`P1`) |
| Counting rule | `numbered_adr_files`, **provisional** on open question **Q2**, cross-checked with `adr_index_entries` | [Counting claims](../coherence-model.md#counting-claims); `declarations/relationships.yaml` (`R1.adl`); `declarations/questions.yaml` (`Q2`) |
| Relationship | `R1.adl`, documentary: `autonomous-dev-loop` (described) → `koydas` (claimant) | `declarations/relationships.yaml` |
| Pinned repositories | `koydas/autonomous-dev-loop` at `1607f6107b1f50f4e9baa1916a187c7bc16ca18a`; `koydas/koydas` at `c43e48bbb4ce6b70ae70e8652ef05f64a23fcadb` | [Revisions](../research/ecosystem-baseline.md#revisions); `declarations/pins.yaml` (`baseline`) |
| Finding | P1 v1.0.0, `R1.adl`, `claim:adrs`, fingerprint `e20e9eee6ded8aaf`, attribution `upstream`, depends on Q2 | [baseline report](../m1/examples/baseline-report.md) |

## Observed facts (VERIFIED at the pins)

These are read from the committed fixtures under `tests/fixtures/baseline/` (verbatim, blob-checked copies of the pinned files). Short forms follow the baseline: `adl` = `autonomous-dev-loop@1607f610`, `profile` = `koydas@c43e48bb`.

| # | Fact | Evidence |
|---|---|---|
| F1 | The profile states the rule that its descriptions must match each repository's own README. | `profile CLAUDE.md:3` |
| F2 | The profile describes `autonomous-dev-loop` with "2,400+ tests, 59 ADRs". | `profile README.md:11` |
| F3 | `adl`'s own README says "59 ADRs", linked to its ADR index `docs/adr/README.md`. | `adl README.md:19` |
| F4 | `adl docs/adr/` holds 65 numbered ADR files, `0001` to `0065`. | `adl docs/adr` (tree at the pin; listed in the baseline report) |
| F5 | The `adl` ADR index lists 65 entries, ADR-0001 to ADR-0065. | `adl docs/adr/README.md:7-71` |
| F6 | The index marks ADR-0012 as "superseded by ADR-0033" and ADR-0053 to ADR-0057 as "proposed". | `adl docs/adr/README.md:18,59-63` |
| F7 | `adl`'s README lists `README.md` and `docs/` among the paths that model-generated changes may not write, citing `adl` ADR-0021 and ADR-0044. | `adl README.md:30` |

P1's outcome on these facts: 59 is not equal to 65 (rule `numbered_adr_files`) and not equal to 65 (cross-check `adr_index_entries`), so D2 is a finding and not a policy clarification. The upstream README carries the same value as the profile, so the attribution is `upstream` (`src/repo_orchestrator/policies/p1_counts.py:337-348`).

### Why the downstream README is not the source of the mismatch

The profile follows its own rule (F1): it repeats the value in `adl`'s README (F2 = F3). The contradiction sits **inside `adl`**, between its README (F3) and its own ADR directory and index (F4, F5). Correcting only the profile to 65 would break F1, because the profile would then disagree with `adl`'s README. A cross-repository check that blames the profile names the wrong repository. The source of the mismatch is `adl README.md:19`.

### Source of truth, and why it is not settled yet

- **For the profile's value:** `adl README.md`, as F1 states.
- **For `adl`'s README value:** the ADR directory `adl docs/adr/` (with its index), counted under the counting rule the owner declares.

The counting rule is open (Q2). F6 shows that the rule changes the answer: 65 records, minus 1 superseded, minus 5 proposed, is 59. **HYPOTHESIS (H6):** the README's "59" may count only ADRs that are neither proposed nor superseded, and so may not be stale. This page did not read the status lines of the 65 ADR files, only the index notes, so the hypothesis stays unverified. P1 implements no "accepted only" rule. Under such a rule, P1 would have to report a policy question, not prove a defect.

## Proposed plan (sample)

Everything in this section is a **proposal**, not an observation. Steps run in order. Each step needs the one before it to be finished and checked.

| Step | Owning repository and file | Prerequisite | Proposed change | Read-only verification | Stop if |
|---|---|---|---|---|---|
| 0. Decide the counting rule | Owner decision. Recorded in `koydas/repo-orchestrator` `declarations/questions.yaml` (`Q2` answered) and `declarations/relationships.yaml` (`R1.adl` rule, no longer provisional) | None | No change to an analyzed repository. The owner says which ADRs a public count includes | The declarations load. An offline P1 run at the baseline pins gives the outcome the decision predicts: still a finding under "all numbered files" or "index entries"; under "accepted only" (no implemented rule), a policy question, not a finding | Q2 is still open. The plan stops here and proposes no new number |
| 1. Fix the upstream count | `koydas/autonomous-dev-loop` `README.md` (line 19 at the pin, the "Decided in writing" row) | Step 0 decided, with a rule P1 implements | Replace "59 ADRs" with the count under the decided rule (65 under `numbered_adr_files` at the pin; recount at the commit being changed). Or, if the rule keeps 59, state the rule next to the number and close D2 as a policy matter. A human writes the change: F7 puts `README.md` outside what `adl`'s model may write | P1 at the new `adl` SHA (`--pin adl=<sha>`) gives: upstream value = counted value; D2 still open (the profile is unchanged), with `attribution: claimant` and the only fix site `profile:README.md`. With M2, `analyze-pr` on the `adl` PR shows that delta | The recount at the new SHA differs from the value written; the README's line no longer matches the declared `line_regex` (P1 cannot read it: `cannot_evaluate`, never a pass); the attribution is `both` |
| 2. Update the downstream description | `koydas/koydas` `README.md` (line 11 at the pin, the `autonomous-dev-loop` row) | Step 1 merged in `adl` and checked at a pinned SHA | Repeat the value now in `adl`'s README, as F1 requires | P1 with both new pins: `claim:adrs` is consistent; fingerprint `e20e9eee6ded8aaf` is reported `resolved` in the run store | Step 1 is not merged, or `adl`'s README now shows a different value than the one the plan expected. The profile follows the upstream README, never the plan's number |
| 3. Prevent a repeat | Upstream: `koydas/autonomous-dev-loop`, a new deterministic test in its existing test suite (file chosen by the `adl` maintainer; its test layout was not read at the pin). Here: `declarations/relationships.yaml` `R1.adl` | Steps 0 to 2 checked | Upstream: a test that fails when the "Decided in writing" count in `README.md` differs from the count of `docs/adr/` under the declared rule, so the next ADR cannot drift the README. Here: keep the `upstream` claim declared on `R1.adl`, so P1 keeps blaming the right repository | The `adl` test fails on a copy of the pinned snapshot (59 vs 65) and passes after step 1. Here: the offline baseline suite still reports D2 with `attribution: upstream` (`tests/test_baseline_eval.py`, `TestSeededPositives`) | `adl`'s maintainers decline the test. The prevention then rests on P1 in this project's scans, and the plan says so. It never proposes a check in another repository without that repository's agreement |

### Why this order

1. **Rule before number.** Without Q2 there is no correct value, only a guess. Step 0 is what keeps the plan from inventing a correction.
2. **Upstream before downstream.** The profile's rule (F1) makes `adl`'s README its reference. If the profile changes first, it breaks its own rule until `adl` catches up. If the profile changes first and `adl` then picks a different value, the profile is wrong twice. W5's rule for D2-type findings is the same: "the upstream repository first, then the describing one" ([W5](../workflows.md#w5-remediation-planning-m4)).
3. **Prevention last.** The prevention check has to match the rule and value decided in steps 0 and 1.

### When to stop instead of correcting

The plan stops, and reports why, when:

- Q2 is open, or its answer needs a counting rule P1 does not implement;
- a value cannot be read at a pinned SHA (`cannot_evaluate` is never treated as a pass);
- the evidence at the current commit differs from this historical fixture (counts move with every new ADR: recount, never reuse 65);
- an ADR in a touched repository is found to conflict with a step (see below), until a human resolves it.

## ADR compatibility of this sample

Reported in the three tiers of the [coherence model](../coherence-model.md#adr-compatibility). This is **not** a compatibility verdict.

| Tier | Content for this plan |
|---|---|
| 1. Formalized constraints, checked in code | P1's authority (`profile CLAUDE.md:3`). The plan follows it: the profile repeats `adl`'s README, never the other way round |
| 2. Candidate semantic conflicts | None proposed. No Investigator run was made for this design. F7 is noted as a constraint on *who* edits `adl README.md` (a human, not `adl`'s model). It comes from the README's summary only; the texts of `adl` ADR-0021 and ADR-0044 were not examined |
| 3. Not examined | All 65 `adl` ADRs (ADR-0001 to ADR-0065), including ADR-0021 and ADR-0044. `koydas` was not checked for any ADR directory |

Summary line, in the form a report would use: *no conflict detected among 1 formalized constraint and 0 ADRs reviewed; 65 `adl` ADRs not examined; `koydas` ADRs not listed.* Unchecked ADRs are unexamined, not cleared.

## What a human must review before any later implementation

1. **The answer to Q2**, and whether P1 needs a new counting rule. A new rule is a code change under M1's policy versioning, not part of this plan.
2. **Whether H6 holds**: read the status lines of `adl`'s ADRs at the commit to be fixed, not only the index notes (F6).
3. **The tier-3 list above**, and whether any `adl` ADR, ADR-0021 and ADR-0044 first, limits a human edit to `README.md` or asks for a changelog entry (`adl` ADR-0016 is titled "Changelog CI gate for entrypoint scripts and ADR files", `adl docs/adr/README.md:22`; its scope was not read).
4. **That the facts are current**: rerun P1 at today's HEADs before acting. This page describes the baseline pins only.
5. **Who opens the changes in `adl` and `koydas`**: their owners, by hand. This project opens no issue or PR in them ([ADR-0007](../adr/0007-read-only-operation-and-human-gated-remediation.md)).
6. **The upstream prevention test** (step 3) is `adl`'s decision. This project only recommends it.

## Relation to the M4 exit criteria

This sample addresses the D2 part of the M4 criterion "D1/D2 plans name the correct fix sites and order", and the rule that no report states "compatible" ([MVP](../mvp.md#milestones)). It does not address the N3 conflict case or regression reopening. Those stay M4 implementation work, which needs its own authorization.
