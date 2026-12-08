"""Synthetic pull requests for the contract-compatibility evaluation (#23): the expanded snapshots (#22) as every base, and
in-memory mutations as the PR head, analysed with the ``declarations/compat`` profile.

Same rules as ``pr_cases.py``: expectations are written in the tests (``tests/test_compat_eval.py``), never derived from these
definitions; the PR metadata of each case is a committed, versioned fixture (``tests/fixtures/compat-pr/``) written once by
``python tests/compat_cases.py`` and checked against the trees it describes. Once committed, a fixture is history.
"""

from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path

from pr_cases import PRCase
from repo_orchestrator.collector.overlay import replace_text
from repo_orchestrator.collector.pr import fixture_json

ROOT = Path(__file__).resolve().parent
SNAPSHOTS = ROOT / "fixtures" / "expanded"
RECORDS = ROOT / "fixtures" / "compat-pr"
PROFILE = ROOT.parent / "declarations" / "compat"

ADL, ADT, BENCH = "koydas/autonomous-dev-loop", "koydas/ai-dev-tools", "koydas/harness-bench"
FE, LI = "scripts/lib/findings_export.mjs", "scripts/loop-insights.mjs"
GC = "scripts/lib/generation_core.mjs"

# the expanded pin of each repository (declarations/expanded/extension.yaml: sets.expanded) is the PR base
BASE_SHAS = {
    ADL: "488995bb19ac1f36d20706c904c03636dab92813",
    ADT: "9fbbc90ae3c4f836c4a4948cb2d6c3adf50d78d7",
    BENCH: "fb3962fbbb721ad289416d1f7632fc3ace35c079",
}


@dataclass(frozen=True)
class CompatCase(PRCase):
    @property
    def base_sha(self) -> str:
        return BASE_SHAS[self.slug]

    @property
    def head_sha(self) -> str:
        return hashlib.sha1(
            f"synthetic-compat-pr-head:{self.slug}#{self.number}".encode(), usedforsecurity=False
        ).hexdigest()


SEVERITIES = "const SEVERITIES = ['info', 'warning', 'critical'];"
DECIDE = "export function decideGeneration({ aiOutput, context, labels = [] })"

CASES: dict[str, CompatCase] = {
    c.name: c
    for c in [
        CompatCase(
            "nested_break", ADL, 2301,
            (replace_text(ADL, FE, "severity: f.severity,", "level: f.severity,"),),
            note="#23: findings[].severity renamed to level in the ADL producer, schema_version unchanged",
        ),
        CompatCase(
            "export_removed", ADL, 2302,
            (replace_text(ADL, GC, "export function decideGeneration", "function decideGeneration"),),
            note="#23: decideGeneration, consumed by Harness Bench, is no longer exported by ADL",
        ),
        CompatCase(
            "export_async", ADL, 2303,
            (replace_text(ADL, GC, "export function decideGeneration", "export async function decideGeneration"),),
            note="#23: decideGeneration becomes async; the bench reads its result synchronously",
        ),
        CompatCase(
            "compatible_additive", ADL, 2304,
            (
                replace_text(ADL, FE, "severity: f.severity,", "severity: f.severity, source: 'adl',"),
                replace_text(ADL, GC, DECIDE, "export function decideGeneration({ aiOutput, context, labels = [], dryRun = false })"),
            ),
            note="#23: an additive producer field and an optional destructured key: compatible",
        ),
        CompatCase(
            "consumer_widens", ADT, 2305,
            (replace_text(ADT, LI, SEVERITIES, "const SEVERITIES = ['info', 'warning', 'critical', 'fatal'];"),),
            note="#23: the consumer accepts a severity beyond the contract: compatible",
        ),
        CompatCase(
            "consumer_narrows", ADT, 2306,
            (replace_text(ADT, LI, SEVERITIES, "const SEVERITIES = ['warning', 'critical'];"),),
            note="#23: the consumer stops accepting severity info, which the contract allows",
        ),
        CompatCase(
            "producer_unreadable", ADL, 2307,
            (replace_text(ADL, FE, "generated_at: generatedAt,", "...extra, generated_at: generatedAt,"),),
            note="#23: a spread in the producer literal: the emitted paths cannot be determined",
        ),
        CompatCase(
            "interface_opaque", ADL, 2308,
            (replace_text(ADL, GC, DECIDE, "export function decideGeneration(options)"),),
            note="#23: decideGeneration takes its options as one identifier: the keys it reads are not visible",
        ),
    ]
}  # fmt: skip


def fixture_path(case: CompatCase, root: Path = RECORDS) -> Path:
    owner, name = case.slug.split("/")
    return root / owner / name / "pulls" / str(case.number) / f"{case.head_sha}.{case.base_sha}.json"


def write_fixtures(root: Path = RECORDS) -> list[Path]:
    paths = []
    for case in CASES.values():
        path = fixture_path(case, root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(fixture_json(case.pull_request(), synthetic=case.note), encoding="utf-8")
        paths.append(path)
    return paths


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT.parent / "src"))
    for written in write_fixtures():
        print(written.relative_to(ROOT.parent))
