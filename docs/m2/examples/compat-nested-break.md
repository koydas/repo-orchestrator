# Pull request impact: `koydas/autonomous-dev-loop#2301`

`repo-orchestrator` 0.1.0 · base `488995bb19ac` → head `433e63539143` · as of 2026-12-08 · run **complete** · gate **fail** (exit 1) · result digest `6b820ca1733554f1`

> Gate rule: exit 0: evaluation complete, no introduced finding · exit 1: complete, at least one introduced finding · exit 2: incomplete (missing PR, base, head, file list or evidence; undetermined delta): never a pass · exit 3: configuration or runtime failure. Pre-existing findings never fail a PR gate by themselves.

## Summary

| Item | Count |
|---|---|
| changed paths | 1 |
| relationships touched | 2 |
| incident relationships not touched | 7 |
| introduced | 1 |
| pre-existing | 0 |
| resolved | 0 |
| undetermined | 0 |
| unevaluated on head | 0 |

Affected repositories: `adt`.

## Introduced by this pull request (fails the gate)

### HIGH · P9 v1.0.0 · R2 · `shape:producer`

findings.json: the producer no longer emits 1 required path(s) of contract v1: findings[].severity

- Fingerprint `a9a0651ef41cb0d1` · impact **breaks** · intent undetermined · validation `validated_by_check` · evidence `verified`
- Delta **introduced**: on base this subject was consistent; on head it is inconsistent (base consistent, head inconsistent)
- Affected: `adt` · pinned: `adl@433e63539143`, `adt@9fbbc90ae3c4`
- Comparison `subset`: ['findings', 'findings[]', 'findings[].category', 'findings[].evidence', 'findings[].evidence[]', 'findings[].evidence[].run_id', 'findings[].fact', 'findings[].frequency', 'findings[].impact', 'findings[].key', 'findings[].severity', 'findings[].status', 'findings[].title', 'gaps', 'gaps[]', 'gaps[].id', 'gaps[].title', 'generated_at', 'schema_version', 'status', 'window', 'window.runs'] vs ['findings', 'findings[]', 'findings[].category', 'findings[].clean_since', 'findings[].evidence', 'findings[].evidence[]', 'findings[].evidence[].event', 'findings[].evidence[].pr', 'findings[].evidence[].run_id', 'findings[].evidence[].summary', 'findings[].evidence[].ts', 'findings[].evidence[].url', 'findings[].fact', 'findings[].first_seen', 'findings[].frequency', 'findings[].hypothesis', 'findings[].id', 'findings[].impact', 'findings[].key', 'findings[].last_seen', 'findings[].level', 'findings[].lever', 'findings[].status', 'findings[].title', 'gaps', 'gaps[]', 'gaps[].detail', 'gaps[].id', 'gaps[].title', 'generated_at', 'schema_version', 'status', 'window', 'window.from', 'window.runs', 'window.to'] → **not_subset**
- Fix sites, in order: `adl:scripts/lib/findings_export.mjs` (restore the path, or bump schema_version after the consumer accepts both)
- Investigate: `adl:scripts/lib/findings_export.mjs#findings.json`, `adt:scripts/loop-insights.mjs#findings.json`

Evidence:
- **producer** `koydas/autonomous-dev-loop@433e63539143` `scripts/lib/findings_export.mjs:30-42` — findings.json emitted paths (sha256 `53e75c905327`, js_object_paths@1)
  ```text
  {
      schema_version: FINDINGS_SCHEMA_VERSION,
      generated_at: generatedAt,
      window: { from: stamp(window.from), to: stamp(window.to), runs: Number.isFinite(window.runs) ? window.runs : 0 },
      status: diagnosis?.status ?? 'no_data',
      findings: findings.map((f, i) => ({
        key: keys[i], id: f.id, category: f.category, title: f.title, level: f.severity, status: f.status ?? 'active',
        first_seen: stamp(f.first_seen), last_seen: stamp(f.last_seen), clean_since: stamp(f.clean_since),
        fact: f.fact, hypothesis: f.hypothesis ?? null, impact: f.impact, frequency: f.frequency,
        evidence: (f.evidence ?? []).map(evidenceOf), lever: leverFor(f),
      })),
      gaps: (diagnosis?.gaps ?? []).map((g) => ({ id: g.id, title: g.title, detail: g.detail })),
    }
  ```
## Undetermined (evidence missing on a side; the run is incomplete)

None.

## Pre-existing (present on base and head; not blamed on this pull request, never fails the gate)

None.

## Resolved by this pull request

None.

## Impact: relationships this pull request touches

| Relationship | Type | Impact | Affected | Direction | Triggers | Policies | Deltas |
|---|---|---|---|---|---|---|---|
| R2 | runtime_contract | **breaks** | `adt` | bilateral | anchor `scripts/lib/findings_export.mjs` (scripts/lib/findings_export.mjs); request `scripts/lib/findings_export.mjs` (scripts/lib/findings_export.mjs) | P2, P9 | introduced `shape:producer` |
| R3 | runtime_contract | **breaks** | `adt` | bilateral | anchor `scripts/lib/findings_export.mjs` (scripts/lib/findings_export.mjs); request `scripts/lib/findings_export.mjs` (scripts/lib/findings_export.mjs) | P2 | no finding |

## Changed values (base → head)

| Policy | Relationship | Subject | Base | Head |
|---|---|---|---|---|
| P9 | R2 | `shape:producer` | consistent: ["findings", "findings[]", "findings[].category", "findings[].evidence", "findings[].evidence[]", "findings[].evidence[].run_id", "findings[].fact", "findings[].frequency", "findings[].impact", "findings[].key", "findings[].severity", "findings[].status", "findings[].title", "gaps", "gaps[]", "gaps[].id", "gaps[].title", "generated_at", "schema_version", "status", "window", "window.runs"] vs ["findings", "findings[]", "findings[].category", "findings[].clean_since", "findings[].evidence", "findings[].evidence[]", "findings[].evidence[].event", "findings[].evidence[].pr", "findings[].evidence[].run_id", "findings[].evidence[].summary", "findings[].evidence[].ts", "findings[].evidence[].url", "findings[].fact", "findings[].first_seen", "findings[].frequency", "findings[].hypothesis", "findings[].id", "findings[].impact", "findings[].key", "findings[].last_seen", "findings[].lever", "findings[].severity", "findings[].status", "findings[].title", "gaps", "gaps[]", "gaps[].detail", "gaps[].id", "gaps[].title", "generated_at", "schema_version", "status", "window", "window.from", "window.runs", "window.to"] | inconsistent: ["findings", "findings[]", "findings[].category", "findings[].evidence", "findings[].evidence[]", "findings[].evidence[].run_id", "findings[].fact", "findings[].frequency", "findings[].impact", "findings[].key", "findings[].severity", "findings[].status", "findings[].title", "gaps", "gaps[]", "gaps[].id", "gaps[].title", "generated_at", "schema_version", "status", "window", "window.runs"] vs ["findings", "findings[]", "findings[].category", "findings[].clean_since", "findings[].evidence", "findings[].evidence[]", "findings[].evidence[].event", "findings[].evidence[].pr", "findings[].evidence[].run_id", "findings[].evidence[].summary", "findings[].evidence[].ts", "findings[].evidence[].url", "findings[].fact", "findings[].first_seen", "findings[].frequency", "findings[].hypothesis", "findings[].id", "findings[].impact", "findings[].key", "findings[].last_seen", "findings[].level", "findings[].lever", "findings[].status", "findings[].title", "gaps", "gaps[]", "gaps[].detail", "gaps[].id", "gaps[].title", "generated_at", "schema_version", "status", "window", "window.from", "window.runs", "window.to"] |

## Problems

None.

## Unevaluated on head

None.

## Executable verification (consumer-owned, attested; not part of the gate)

> Executable verification is evidence from the consumer's own tests, run outside Repo Orchestrator and attested with the two commits it ran at. It is matched to the analysed revisions and reported separately from the static deltas; it never changes the gate or the exit code. A mandatory executable gate needs a separate owner decision.

| Relationship | Check | Owner (runs it) | Head revisions | Executable result |
|---|---|---|---|---|
| R2 | `findings-roundtrip` | `adt` | `adl@433e63539143`, `adt@9fbbc90ae3c4` | **fail** |

| Attestation | SHA-256 | Match | Result | Log | Detail |
|---|---|---|---|---|---|
| `findings-roundtrip.json` | `1d39138e602847be` | head | fail | verified | adl@433e63539143, adt@9fbbc90ae3c4 |

## Changed files

1 path(s) (renames count both names); first 40:

- `scripts/lib/findings_export.mjs` (modified)

## Incident relationships not touched

`R1.adl`, `R10`, `R11`, `R12`, `R4.adl`, `R5.adl`, `R9`

## Pinned revisions

| Repository | Role | Commit | Error |
|---|---|---|---|
| `koydas/autonomous-dev-loop` | pr_base | `488995bb19ac1f36d20706c904c03636dab92813` |  |
| `koydas/autonomous-dev-loop` | pr_head | `433e63539143c4ec7b60ec6ce167de5fb148de4c` |  |
| `koydas/ai-dev-tools` | pinned | `9fbbc90ae3c4f836c4a4948cb2d6c3adf50d78d7` |  |

Declarations digest `9c3ab04dc6656cc0`; changed-file list digest `86d1c140df9e1cbb`. Everything above is a function of the pull request's head and base, the pinned revisions and the declarations; run metadata is in the JSON report only.
