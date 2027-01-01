# M6: maturity review drafting (first increment)

`draft-reviews` drafts the **architecture review** of each repository declared in [`declarations/maturity/profile.yaml`](../../declarations/maturity/profile.yaml), from the review queue of [`engineering-maturity`](https://github.com/koydas/engineering-maturity). A human approves, corrects or rejects each draft. Decision and boundary: [ADR-0021](../adr/0021-maturity-review-drafting.md).

**No live model call has been made.** The tests use scripted and recorded answers, so quote accuracy, cost per draft and the budgets below are unmeasured.

## Usage

```bash
# in engineering-maturity
python -m engineering_maturity --profile profiles/koydas.json --out reports/first
# here
repo-orchestrator draft-reviews --queue ../engineering-maturity/reports/first/review-queue.json --out reports/drafts
```

The live command needs `ANTHROPIC_API_KEY`; `GITHUB_TOKEN` is optional and only raises the rate limit. The `investigation` extra is not needed.

| Option | Effect |
|---|---|
| `--queue FILE` | the `review-queue.json` to read |
| `--out DIR` | receives `drafts.json` and `drafts-report.json`; a directory that already holds them is refused, so an approval is never overwritten |
| `--declarations DIR` | holds `profile.yaml` (default `declarations/maturity`) |
| `--replay FILE` / `--record FILE` | answer from a recording (no key) / write the answers used |
| `--offline` | read trees, files and CI runs from `--cache-dir` only |
| `--state-db FILE` | drafting ledger and stored answers (default `.repo-orchestrator/maturity.sqlite`, apart from the scan store) |

Exit codes: 0 complete · 1 complete, a candidate defect (level 0) was raised · 2 an accepted entry has no draft, a CI run could not be read, or nothing was accepted · 3 configuration or runtime failure.

## Approving

Each record of `drafts.json` has the evaluator's ledger format and an empty `reviewer`, which the evaluator rejects. To approve one: open its evidence links, correct the level, rationale or evidence, then fill `reviewer`. Merge the approved records into your own ledger (`drafts.json` holds drafts only, not the reviews you already have) and pass it to the evaluator with `--reviews`. A new commit invalidates an approval. There is no approval command yet: the counts approved unchanged, approved after correction and rejected are kept by hand.

## What code decides

The model gets the profile's question and the file lists, reads the pinned snapshot with the M3 `read` / `search` / `list` tools, and proposes a level with quotes. Nothing from the queue but the repository and its revision reaches it.

| Level | Condition |
|---|---|
| 1 | a verified quote from a `documents` path |
| 2 | and a verified quote from an `implementation` path |
| 3 | and the latest completed run of **every** declared workflow at that commit succeeded |

- The level is the lower of the proposal and what the evidence supports, never above 3.
- One unverified quote, a malformed answer (after one retry), a provider error or an exhausted budget gives no draft.
- Level 0 is never drafted; it is listed as a candidate defect.
- Code does not check what a workflow exercises. The level-3 evidence entry says so and names the behaviour to confirm.
- A queue entry outside the profile, or without exactly one pinned revision of its repository, is rejected and listed with its reason. An entry that already has a reviewer is left alone.

The CI check adds one read: `GET /repos/{owner}/{repo}/actions/workflows/{workflow}/runs?head_sha={sha}` (no scope on a public repository).

## Profile

Per repository: `slug`, a short `id`, `documents` and `implementation` path globs, and `workflows`. The declared workflows follow `quality_workflows` of the evaluator's profile. A repository without the declared workflow stops at level 2 (`koydas/harness-bench` had no `ci.yml` on 2026-12-22).

## Budgets

Code constants (`DRAFT_BUDGET`): per repository 10 model calls, 8 tool calls, 60,000 input and 6,000 output tokens; per run 600,000 tokens and 2.00 USD (list-price estimate). Spend is counted per run identity (profile, queue revisions, model, prompt, budget) in the state file, so repeating a command reuses stored answers and does not reset the limits.

## Corrected defects

| Symptom and reproduction | Cause | Expected behaviour | Verification (`tests/test_drafting.py`) |
|---|---|---|---|
| Draft online a repository without a declared workflow, then repeat with `--offline`: CI was `unavailable` and the exit code 2 | the 404 was raised before anything was cached | the absence is recorded, and both runs report `not_succeeded` | `test_a_workflow_the_repository_does_not_have_caps_at_2_and_is_not_a_failed_read` |
| A model that used the 8 advertised tool calls got no draft (`budget exhausted (llm_calls)`) | 8 model calls left none for the answer | 10 model calls: 8 tool calls, the answer and one format repair | `test_every_advertised_tool_call_leaves_room_for_the_answer_and_one_repair` |

A provider retry or the token limits can still end a conversation earlier.

## Not done

Other criteria, an approval command, showing the previous decision next to a new draft, findings-ledger candidates as files, and issue or PR drafts.
