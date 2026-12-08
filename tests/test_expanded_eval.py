"""Issue #22: a separate, pinned, offline evaluation without changing the historical profile."""

from __future__ import annotations

import json
from datetime import date

import pytest

from repo_orchestrator.collector.cache import CachingSource
from repo_orchestrator.collector.overlay import OverlaySource, add_file, delete_path, replace_text
from repo_orchestrator.collector.snapshot import RepoTarget, collect
from repo_orchestrator.collector.source import git_blob_sha
from repo_orchestrator.declarations import load_declarations
from repo_orchestrator.engine import Engine, RunOptions
from repo_orchestrator.impact import analyze
from repo_orchestrator.models import Status
from repo_orchestrator.runner import run_scan
from support import DECLARATIONS, ROOT, find, load_decl, one, statuses

EXPANDED = ROOT / "tests/fixtures/expanded"
ADL = "koydas/autonomous-dev-loop"
BENCH = "koydas/harness-bench"
ORCH = "koydas/repo-orchestrator"
P = "scripts/lib/generation_core.mjs"
ADAPTER = "src/adl.mjs"


def engine() -> Engine:
    return Engine(load_declarations(DECLARATIONS / "expanded"))


def scan(*mutations):
    e = engine()
    src = CachingSource(None, EXPANDED)
    source = OverlaySource(src, list(mutations)) if mutations else src
    options = RunOptions(revisions=dict(e.decl.pins["expanded"].revisions), as_of=date(2026, 12, 8))
    return run_scan(e, source, options, overlay_digest=getattr(source, "digest", None))


def test_profile_extends_only_the_approved_scope():
    base, expanded = load_decl(), engine().decl
    assert len(Engine(base).graph.analyzed_ids()) == 6
    assert set(engine().graph.analyzed_ids()) == set(Engine(base).graph.analyzed_ids()) | {"bench", "orchestrator"}
    assert set(expanded.pins) == {"expanded"}
    assert expanded.relationships[: len(base.relationships)] == base.relationships
    assert expanded.questions == base.questions and expanded.exceptions == base.exceptions
    assert all(expanded.policy_params[k] == v for k, v in base.policy_params.items())
    assert set(engine().policies) == set(Engine(base).policies) | {"P8"}
    assert engine().graph.get("R13").origin.value == "declared"
    assert not engine().graph.evaluable(engine().graph.get("R5.fullstack-pilot"))


def test_fixture_has_every_and_only_the_planned_artifact_at_its_git_blob():
    e = engine()
    pins = e.decl.pins["expanded"].revisions
    trees = sorted(EXPANDED.glob("*/*/*/tree.json"))
    assert {(f"{t.parts[-4]}/{t.parts[-3]}", t.parts[-2]) for t in trees} == {
        (e.graph.repositories[rid].slug, sha) for rid, sha in pins.items()
    }
    targets = [RepoTarget(rid, e.graph.repositories[rid].slug, sha) for rid, sha in pins.items()]
    snap = collect(CachingSource(None, EXPANDED), targets, e.plan(set(pins)))
    for tree in trees:
        listing = json.loads(tree.read_text())
        assert listing["sha"] == tree.parts[-2] and not listing["truncated"]
        repo = next(r for r in e.graph.repositories.values() if r.slug == f"{tree.parts[-4]}/{tree.parts[-3]}")
        blobs = {p: sha for p, typ, _, sha in listing["entries"] if typ == "blob"}
        files = {
            f.relative_to(tree.parent / "files").as_posix(): f
            for f in (tree.parent / "files").rglob("*")
            if f.is_file()
        }
        assert files.keys() == snap.repo(repo.id).artifacts.keys()
        for path, file in files.items():
            assert git_blob_sha(file.read_bytes()) == blobs[path]


def test_current_contracts_and_coverage_are_reproducible():
    report = scan()
    assert report.semantic == scan().semantic
    assert report.semantic["run_status"] == "complete"
    assert len(report.result.snapshot.ids()) == 8
    exports = find(report, "P8", "R12")
    assert len(exports) == 5 and all(o.status is Status.CONSISTENT for o in exports)
    assert sum(len(o.comparison.left) for o in exports if o.comparison) == 14
    for outcome in exports:
        assert {ev.repo for ev in outcome.evidence} == {"adl", "bench"}
    adoption = find(report, "P6", "R5.orchestrator")
    assert {o.subject for o in adoption} == {"plugin_keys", "file_identity", "adopter_table"}
    assert all(o.status is Status.CONSISTENT for o in adoption)
    coverage = {r.relationship_id: r for r in report.result.coverage}
    assert coverage["R12"].policies == ("P8",) and coverage["R12"].status == "evaluated"
    assert coverage["R5.orchestrator"].policies == ("P6",)
    assert coverage["R13"].status == "no_policy" and coverage["R11"].status == "no_policy"
    assert not [o for o in report.result.outcomes if o.relationship_id in {"R13", "R11"}]
    assert {(o.policy_id, o.relationship_id, o.subject) for o in statuses(report, Status.INCONSISTENT)} == {
        ("P1", "R1.adl", "claim:adrs")
    }


def test_removed_required_export_is_a_verified_break_risk_only_for_the_compared_revisions():
    report = scan(replace_text(ADL, P, "export function decideGeneration", "function decideGeneration"))
    outcome = one(report, "P8", "R12", "exports:generation_core.mjs")
    assert outcome.status is Status.INCONSISTENT
    assert outcome.detail["missing"] == ["decideGeneration"]
    assert outcome.affected_repos == ("bench",)
    assert outcome.fingerprint and outcome.impact.value == "breaks"
    assert outcome.intent.value == "undetermined"
    assert {ev.repo for ev in outcome.evidence} == {"adl", "bench"}


def test_renamed_export_with_trailing_dollar_is_a_verified_break_risk():
    report = scan(replace_text(ADL, P, "export function decideGeneration", "export function decideGeneration$"))
    outcome = one(report, "P8", "R12", "exports:generation_core.mjs")
    assert outcome.status is Status.INCONSISTENT
    assert outcome.detail["missing"] == ["decideGeneration"]
    assert outcome.affected_repos == ("bench",)


@pytest.mark.parametrize(
    ("code", "name"),
    [
        ("export function decideGeneration$() {}", "decideGeneration$"),
        ("export async function load$$() {}", "load$$"),
        ("export const value$ = 1;", "value$"),
        ("export class $ {}", "$"),
    ],
)
def test_direct_exports_match_complete_javascript_identifier(code, name):
    from repo_orchestrator.extract import js_direct_exports

    assert set(js_direct_exports(code)) == {name}


def test_additive_export_does_not_force_uniformity():
    report = scan(
        replace_text(
            ADL,
            P,
            "export async function buildGenerationContext",
            "export const extra = 1;\nexport async function buildGenerationContext",
        )
    )
    assert one(report, "P8", "R12", "exports:generation_core.mjs").status is Status.CONSISTENT


@pytest.mark.parametrize(
    "mutation",
    [
        delete_path(ADL, P),
        replace_text(
            ADL, P, "export function decideGeneration", "export { decideGeneration };\nfunction decideGeneration"
        ),
        replace_text(BENCH, ADAPTER, "mod('generation_core.mjs')", "mod('different.mjs')"),
        replace_text(
            BENCH,
            "docs/adr/0001-drive-autonomous-dev-loop-from-outside.md",
            "ADL is a library here, not a host",
            "ADL is a runtime host",
        ),
    ],
)
def test_missing_or_unsupported_evidence_is_never_a_pass(mutation):
    report = scan(mutation)
    assert report.semantic["run_status"] == "partial"
    outcomes = find(report, "P8", "R12")
    assert any(o.status is Status.CANNOT_EVALUATE for o in outcomes)
    assert not any(o.status is Status.INCONSISTENT for o in outcomes)


def test_adopter_mutations_and_reference_only_drift():
    bad_key = replace_text(
        ORCH, ".claude/settings.json", '"ai-dev-tools@ai-dev-tools": true', '"ai-dev-tools@ai-dev-tools": false'
    )
    report = scan(bad_key)
    assert one(report, "P6", "R5.orchestrator", "plugin_keys").status is Status.INCONSISTENT
    extra = replace_text(ORCH, ".claude/settings.json", "{\n", '{\n  "permissions": {},\n')
    report = scan(extra)
    assert one(report, "P6", "R5.orchestrator", "file_identity").status is Status.POLICY_CLARIFICATION
    report = scan(add_file(ORCH, ".claude/skills/extra/SKILL.md", "# new skill"))
    assert one(report, "P6", "R5.orchestrator", "adopter_table").status is Status.INCONSISTENT
    concept = scan(delete_path(ORCH, "prototypes/langgraph-spike/docs/results.md"))
    assert not [o for o in concept.result.outcomes if o.relationship_id == "R13"]


def test_m2_footprints_are_exact_and_conceptual_edge_has_no_impact_policy():
    e = engine()

    def read_document(repo, path):
        r = e.graph.repositories[repo]
        sha = e.decl.pins["expanded"].revisions[repo]
        return (EXPANDED / r.slug / sha / "files" / path).read_text()

    affected = analyze(e, "adl", [P], read_document)
    assert "R12" in affected.touched
    assert next(x for x in affected.entries if x.relationship_id == "R12").affected_repos == ("bench",)
    assert "R12" not in analyze(e, "adl", ["README.md"], read_document).touched
    assert "R5.orchestrator" in analyze(e, "orchestrator", [".claude/skills/extra/SKILL.md"], read_document).touched
    assert (
        "R13" not in analyze(e, "orchestrator", ["prototypes/langgraph-spike/docs/results.md"], read_document).touched
    )


def test_export_extractor_rejects_unsupported_shapes_and_ignores_comments_and_examples():
    from repo_orchestrator.extract import ExtractionError, js_direct_exports

    assert set(
        js_direct_exports(
            "export function actual() {}\n/*\nexport function fake() {}\n*/\nconst example = `\nexport const fake2 = 1;\n`;\n"
        )
    ) == {"actual"}
    for code in (
        "export const a = 1, b = 2;",
        "export const a = 1; export { b };",
        "export * from './other.mjs';",
    ):
        with pytest.raises(ExtractionError):
            js_direct_exports(code)


def test_extension_rejects_overrides_and_incomplete_pins(tmp_path):
    import shutil

    import yaml

    from repo_orchestrator.models import ConfigError

    parent = tmp_path / "declarations"
    shutil.copytree(DECLARATIONS, parent)
    path = parent / "expanded/extension.yaml"
    original = yaml.safe_load(path.read_text())
    modified = yaml.safe_load(path.read_text())
    modified["policies"]["P6"] = {}
    path.write_text(yaml.safe_dump(modified))
    with pytest.raises(ConfigError, match="cannot replace a baseline policy"):
        load_declarations(path.parent)
    del original["sets"]["expanded"]["revisions"]["bench"]
    path.write_text(yaml.safe_dump(original))
    with pytest.raises(ConfigError, match="must cover exactly"):
        load_declarations(path.parent)


def test_m2_deltas_preserve_unknown_and_preexisting_semantics():
    from repo_orchestrator.delta import classify_delta

    base = scan()
    broken = scan(replace_text(ADL, P, "export function decideGeneration", "function decideGeneration"))
    unknown = scan(delete_path(ADL, P))

    def labels(left, right):
        return {
            (row.policy_id, row.relationship_id): row.label.value
            for row in classify_delta(left.result.outcomes, right.result.outcomes, {})
        }

    assert labels(base, broken) == {("P1", "R1.adl"): "pre-existing", ("P8", "R12"): "introduced"}
    assert labels(broken, base)[("P8", "R12")] == "resolved"
    assert labels(broken, unknown)[("P8", "R12")] == "undetermined"


def test_expanded_collection_uses_only_gets_of_declared_repositories(monkeypatch):
    import base64
    from urllib.parse import urlparse

    from repo_orchestrator.collector import github

    e = engine()
    pins = e.decl.pins["expanded"].revisions
    directories = {
        e.graph.repositories[rid].slug: EXPANDED / e.graph.repositories[rid].slug / sha for rid, sha in pins.items()
    }
    calls = []

    class Response:
        status = 200
        headers = {}

        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self):
            return self.body

    def open_request(req, **kwargs):
        assert req.get_method() == "GET" and req.data is None
        assert not req.has_header("Authorization")
        url = urlparse(req.full_url)
        assert url.scheme == "https" and url.netloc == "api.github.com"
        _, prefix, owner, name, *tail = url.path.split("/")
        slug = f"{owner}/{name}"
        assert prefix == "repos" and slug in directories
        calls.append((slug, tuple(tail)))
        directory = directories[slug]
        tree = json.loads((directory / "tree.json").read_text())
        if not tail:
            body = {"default_branch": "main", "private": False}
        elif tail == ["commits", directory.name]:
            return Response(directory.name.encode())
        elif tail == ["git", "trees", directory.name]:
            assert url.query == "recursive=1"
            body = {
                "tree": [{"path": p, "type": t, "size": size, "sha": sha} for p, t, size, sha in tree["entries"]],
                "truncated": False,
            }
        else:
            assert tail[:2] == ["git", "blobs"] and len(tail) == 3
            path = next(
                p
                for p, t, _, sha in tree["entries"]
                if t == "blob" and sha == tail[2] and (directory / "files" / p).is_file()
            )
            body = {
                "encoding": "base64",
                "content": base64.b64encode((directory / "files" / path).read_bytes()).decode(),
            }
        return Response(json.dumps(body).encode())

    monkeypatch.setattr(github._OPENER, "open", open_request)
    report = run_scan(e, github.GitHubSource(), RunOptions(revisions=dict(pins), as_of=date(2026, 12, 8)))
    assert report.semantic == scan().semantic
    assert {slug for slug, _ in calls} == directories.keys()
    assert len(calls) == 68  # eight metadata + eight commit + eight tree + 44 planned blob requests


@pytest.mark.parametrize("remove_module", [False, True])
def test_expanded_pr_gate_breaks_or_is_incomplete_but_never_passes(remove_module):
    from repo_orchestrator.collector.pr import ChangedFile, PullRequest
    from repo_orchestrator.collector.source import Tree
    from repo_orchestrator.pr_runner import analyze_pull_request

    e = engine()
    pins = dict(e.decl.pins["expanded"].revisions)
    base_sha, head_sha = pins["adl"], "f" * 40
    base = CachingSource(None, EXPANDED)
    mutation = (
        delete_path(ADL, P)
        if remove_module
        else replace_text(ADL, P, "export function decideGeneration", "function decideGeneration")
    )
    overlay = OverlaySource(base, [mutation])

    class PRSource:
        def resolve(self, slug, ref):
            assert ref is not None
            return ref

        def tree(self, slug, sha):
            if slug == ADL and sha == head_sha:
                tree = overlay.tree(slug, base_sha)
                return Tree(head_sha, tree.entries)
            return base.tree(slug, sha)

        def read(self, slug, sha, entry):
            if slug == ADL and sha == head_sha:
                return overlay.read(slug, base_sha, entry)
            return base.read(slug, sha, entry)

        def pull_request(self, slug, number, head_sha=None, base_sha=None):
            return PullRequest(
                slug,
                number,
                "open",
                False,
                pins["adl"],
                "f" * 40,
                slug,
                "main",
                "synthetic",
                1,
                (ChangedFile(P, "removed" if remove_module else "modified"),),
            )

    report = analyze_pull_request(e, PRSource(), ADL, 2200, RunOptions(revisions=pins, as_of=date(2026, 12, 8)))
    if remove_module:
        assert report.exit_code == 2 and report.semantic["run_status"] == "partial"
        assert not report.semantic["findings"]["introduced"]
    else:
        assert report.exit_code == 1 and report.semantic["gate"]["result"] == "fail"
        (finding,) = report.semantic["findings"]["introduced"]
        assert finding["policy_id"] == "P8" and finding["relationship_id"] == "R12"
        assert finding["affected_repos"] == ["bench"]
