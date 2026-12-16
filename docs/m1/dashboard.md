# Report dashboard

> **Status: implemented.** A static, read-only viewer for the `report.json` files that `scan` writes. It evaluates nothing, adds no service and no dependency. Decisions: [ADR-0012](../adr/0012-static-report-dashboard.md), [ADR-0014](../adr/0014-finding-actions-as-human-submitted-drafts.md), [ADR-0018](../adr/0018-dashboard-shell-from-the-shared-site-kit.md) (all Proposed).

![Visual mockup of the dashboard: overview and report detail, dark theme](assets/dashboard-mockup.webp)

## The mockup is a reference, not a specification

The image above is the **visual** reference (dark navy `#0a0f1d`, cards `#111a2c`, accent `#7c5cff`, compact density, the same family as the [`autonomous-dev-loop`](https://github.com/koydas/autonomous-dev-loop) and [`ai-dev-tools`](https://github.com/koydas/ai-dev-tools) dashboards). It shows things M1 does not produce, which are therefore **not** implemented:

| In the mockup | In the dashboard |
|---|---|
| "70.0% coherent", segmented coherence bar | Not implemented. Outcomes are counted per status; no ratio, no score. |
| "+2 (7 days)" trend on Reports | Not implemented. No longitudinal metric exists in M1. |
| "Run" button | Not implemented. The dashboard never starts a scan. |
| Findings page, "Not evaluable"/"Partial" as outcome categories | Findings are the confirmed `inconsistent` outcomes of a run, inside the report. `partial` is a **run** status, not an outcome status. |
| Per-repository ✓ / ⚠ / … | Replaced by the pinned commit of each repository and the number of findings that affect it. |
| "High / Medium" chips | Kept: the report's own `severity`. |
| Sidebar, page tabs (Summary / Findings / Details) | Replaced by a top navigation, an in-page jump row and a phone tab bar. |

## Views

| View | File | Contents |
|---|---|---|
| Overview | `index.html` | Latest run: status line, first three confirmed mismatches with comparisons and fix sites when available, separate policy and incomplete checks with direct evidence links, outcome counts, the seven statuses, repositories at their pinned commit, recent reports, link to the detailed report. |
| Reports | `reports.html` | Every report, newest first: execution date, run status, confirmed inconsistencies, `cannot_evaluate`, link. Cards on a phone, a table from 760 px. |
| Report | `reports/<run_key>.html` | Run summary; **Findings** in the report's own order (severity, affected repositories, fingerprint) with policy and relationship ids, explanation, affected repositories, comparison, open questions, where to fix, what to investigate, expandable evidence with links to the pinned file and lines, expandable technical metadata; **other outcomes** by category; technical details (inputs, revisions, coverage, open questions, authorities, exceptions, execution metadata, run-store history). |

Semantics preserved:

- `policy_clarification`, `policy_conflict`, `excepted`, `cannot_evaluate` and `failed` are **never** drawn as confirmed inconsistencies; red is reserved for `inconsistent`. A report that files another status under `findings` is rejected.
- The **run status** (`complete` / `partial`) is an outlined badge, distinct from outcome badges. A partial run says it may be missing findings and that an absent finding is **not** resolved.
- A finding's **evidence verification** (quotes re-checked in code) and **conclusion validation** (`validated_by_check`) are two separate labels. There is no confidence score.
- Run-store history (`execution.history`) is shown when present; a report written with `--no-store` says "not recorded". Nothing is inferred.

## Live comparison

The overview and status prefer the latest default-branch scan over pinned replays. Reports remain in execution order. The static page shows the last scan and next scheduled UTC time. If that time has passed, check Actions for delays or failures.

Maintenance history counts first observations and recurrences after confirmed resolution. Mean duration spans the first detection and first confirmed consistency. The scanner cannot attribute a fix to a person or agent.

Compare complete live reports with identical scope, declaration digest and policies. New and persistent findings link to current evidence. An old fingerprint is resolved only with an explicit consistent result for its policy, relationship and subject. Otherwise it is unconfirmed. Both link to prior evidence. Partial scans show no comparison. The first expanded scan establishes a baseline. This does not modify run-store history.

## Finding actions

Each finding shows **Open issue**, **Create prompt** and **Create PR** ([ADR-0014](../adr/0014-finding-actions-as-human-submitted-drafts.md)). They are drafts: the dashboard creates, posts and pushes nothing.

| Action | What it is |
|---|---|
| Open issue | Link to the target repository's *new issue* form, title and body pre-filled from the report, with the neutral label `repo-orchestrator` (never a pipeline label). You submit it. |
| Create prompt | The finding plus instructions, in an expandable block to select and paste into an agent session. It asks for a commit on `repo-orchestrator/<fingerprint>`, pushed, and no PR. |
| Create PR | Link to the *compare* form for that branch, pre-filled. Works once the branch is pushed. |

Target repository: first fix site, else first affected repository. None resolvable: no actions. Only confirmed findings get actions.

## Data flow

```mermaid
flowchart LR
    scan["repo-orchestrator scan<br/>(M1, unchanged)"] --> rj[("report.json<br/>semantic + execution")]
    rj --> val["validate against the M1 contract<br/>sections ↔ statuses · counts · result_digest · run_key"]
    val -- "invalid: skipped,<br/>listed on the pages" --> warn["notice + stderr warning"]
    val --> dedup["identity = run store formula<br/>dedup · newest first"]
    dedup --> gen["repo-orchestrator dashboard<br/>static HTML, no script"]
    gen --> site[("_site/<br/>index · reports · reports/&lt;run_key&gt;.html + .json<br/>+ reports/index.json · status.json")]
    site --> pages["GitHub Pages"]
    pages -. "restored before the next build<br/>(history)" .-> rj
```

The store (`state.sqlite`) is not an input: it is local and holds no semantic report. History is the set of reports the site publishes.

## Use

```bash
repo-orchestrator scan --output-dir reports/2026-11-03      # one directory per run keeps history locally
repo-orchestrator dashboard --reports reports --out _site   # reads every report.json under reports/
python -m http.server -d _site                              # or open _site/index.html
```

`dashboard` exits 0 (files it cannot use are warned about on stderr and listed on the pages) or 3 when `--reports` does not exist. It overwrites and never deletes: build into a fresh directory.

## Deployment (GitHub Pages)

`.github/workflows/dashboard.yml`, daily at 11:17 UTC or manual (`Actions → Report dashboard → Run workflow`), one-time setup *Settings → Pages → Source: GitHub Actions*:

| Input `scan` | Effect |
|---|---|
| `none` (default; also on push to `main` when the generator changes) | Rebuild from the published history. With no history, the empty state. |
| `baseline` | Adds the offline report of the pinned baseline (fixtures, no network). |
| `live` | Adds a read-only scan of the eight public repositories via `--declarations declarations/current` with the workflow's `GITHUB_TOKEN` (`contents: read`). |

Each run downloads the files listed in the live site's `reports/index.json` (names validated as 32 hex characters), adds the new report, builds, and republishes everything. Scheduled runs use `live`. A failed history download stops publication. The initial deployment requires a published manifest.

## Design conventions shared with the sibling dashboards

Colour tokens (light and dark by `prefers-color-scheme`, no toggle), the 30 px brand mark, header with companion links, phone tab bar, rounded cards, pills, compact 14 px type, static HTML with no script ([ADR-021](https://github.com/koydas/ai-dev-tools/blob/main/docs/adr/ADR-021-uniform-dashboards.md)). Phone layout targets 375 px: stacked cards, report table turned into cards, no horizontal scroll. Content is centred up to 1160 px.

## Limits

- The Pages site **is** the history. Deleting the site loses what was not kept elsewhere.
- No retention policy; each distinct run adds about 300 KB.
- Reports from CI have no run-store history (`--no-store`).
- The page shell is a copy of the siblings' tokens, kept in step by hand.
- Responsive and theme behaviour were checked in Chromium at 375, 768, 1366 and 1920 px in both schemes (no horizontal overflow); there is no browser test in CI, by choice: no new dependency.

## Opt-in M2 PR impact view

The dashboard can also render existing M2 `pr-impact.json` files as a separate, static **PR impact** view:

```bash
repo-orchestrator dashboard --reports reports --pr-reports pr-analyses --out _site
```

The PR view shows the changed repository and base/head commits, affected consumers, the recorded gate result, introduced breakages, pre-existing findings, resolved findings, undetermined outcomes, collection problems (the run's `problems` and the gate's incomplete reasons, so an incomplete run without evaluated outcomes still says why), and insufficient evidence. Executable attestations are explicitly separate from the deterministic gate. Links and all report-sourced text are escaped. Only PR reports whose semantic digest matches are rendered. The dashboard never runs analyses or changes verdicts.

This is **opt-in**: without `--pr-reports`, the generated M1 files and manifest remain unchanged and no page links to a PR view. With it, every page (overview, reports, report details and the PR pages) carries a **PR impact** link in both navigation bars. Publication on GitHub Pages is a manual workflow input (below); no PR scan, write permission or scheduled job is introduced.

### #22–#23 coverage and publication boundary

The opt-in PR view displays the **actual revisions in each report**, rather than assuming that all analyses use the eight-repository profile. This keeps the six-repository historical baseline distinct. For touched relationships R2 and R12, it labels the ADL → AI Dev Tools `findings.json` contract and ADL → Harness Bench consumed-interface contract. It shows per-check attestation match, result and log-verification state, separately from the static gate.

**Publication is manual, never automatic.** A local build with `--pr-reports` publishes nothing. Public publication goes only through the `pr_report` input of the Pages workflow (next section), which takes an existing, tracked M2 report: the input source is bounded, PR report history is validated and retained, the M1 manifest and permissions are unchanged, and no scan trigger or Pages permission is added.

### GitHub Pages M2 publication (manual, no analysis)

The Pages workflow now restores both published histories, `reports/index.json` (M1) and `pr-impact/index.json` (M2), then regenerates the dashboard with `--pr-reports _pr_reports`. A missing M2 manifest (HTTP 404) means nothing has been published yet; any other restore failure (timeout, server error, invalid entry) aborts the run, so a deployment never replaces retained M2 history with an empty manifest. Each accepted M2 report is republished as `pr-impact/<digest-prefix>.json` and listed in its own manifest. The M1 manifest and status contract are unchanged.

To add a PR report, first commit an existing M2 JSON report to the repository, then run **Actions → Report dashboard → Run workflow** with `pr_report` set to its tracked relative path. The workflow copies that JSON into the M2 inputs; it does not analyze the PR, run consumer tests, or grant repository write access. The generator validates the report digest and only publishes recognized PR-impact semantics. With an empty `pr_report`, Pages rebuilds both histories without adding a new PR report.

This is a deliberate manual publishing boundary. It does not provide automatic capture of PR reports or automatically create real M2 results; the dashboard remains empty until a valid report is supplied. Published history is still dependent on the Pages site and should be archived separately for durable retention.
