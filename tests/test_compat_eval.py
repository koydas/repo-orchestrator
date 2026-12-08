"""Issue #23: contract compatibility at the pull-request boundary (``declarations/compat``), offline.

Expectations come from the issue's acceptance criteria and from the pinned evidence (docs/m2/contract-compatibility.md), not
from the implementation's output. Snapshots: ``tests/fixtures/expanded`` (#22, unchanged); PR metadata:
``tests/fixtures/compat-pr`` (``tests/compat_cases.py``). Nothing here touches the network or runs analysed code.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import shutil
from datetime import date

import pytest
import yaml

from compat_cases import ADL, ADT, CASES, FE, LI, PROFILE, RECORDS, SEVERITIES, SNAPSHOTS, CompatCase, fixture_path
from repo_orchestrator.attestation import (
    SCHEMA,
    declared_checks,
    executable_section,
    load_attestation,
    parse_attestation,
)
from repo_orchestrator.cli import main
from repo_orchestrator.collector.cache import CachingSource
from repo_orchestrator.collector.overlay import OverlaySource, replace_text
from repo_orchestrator.collector.pr import FIXTURE_SCHEMA_VERSION, fixture_json
from repo_orchestrator.declarations import load_declarations
from repo_orchestrator.engine import Engine, RunOptions
from repo_orchestrator.models import ConfigError, Status
from repo_orchestrator.pr_report import render_pr_markdown
from repo_orchestrator.pr_runner import analyze_pull_request, tree_changes
from repo_orchestrator.runner import run_scan
from support import DECLARATIONS, PRWorld, materialize_pr_cache

AS_OF = date(2026, 12, 8)
ADL_SHA, ADT_SHA = "488995bb19ac1f36d20706c904c03636dab92813", "9fbbc90ae3c4f836c4a4948cb2d6c3adf50d78d7"


def engine(profile=PROFILE) -> Engine:
    return Engine(load_declarations(profile))


def pins(e: Engine) -> dict[str, str]:
    return dict(e.decl.pins["expanded"].revisions)


def analyze(case, *, profile=PROFILE, attestations=None, ad_hoc=False):
    e = engine(profile)
    repo = next(r.id for r in e.graph.repositories.values() if r.slug == case.slug)
    world = PRWorld(case, snapshots=SNAPSHOTS, records=RECORDS, pr=case.pull_request() if ad_hoc else None)
    options = RunOptions(revisions={k: v for k, v in pins(e).items() if k != repo}, as_of=AS_OF)
    return analyze_pull_request(e, world, case.slug, case.number, options, attestations=attestations)


def keys(rows):
    return {(r["policy_id"], r["relationship_id"], r["subject"]) for r in rows}


def scan(profile=PROFILE, *mutations):
    e = engine(profile)
    src = CachingSource(None, SNAPSHOTS)
    source = OverlaySource(src, list(mutations)) if mutations else src
    return run_scan(e, source, RunOptions(revisions=pins(e), as_of=AS_OF))


# ---------------------------------------------------------------------------------------------------------------------
# The profile adds contracts and policies, nothing else; the historical profiles are untouched
# ---------------------------------------------------------------------------------------------------------------------


class TestProfile:
    def test_compat_extends_expanded_with_contract_blocks_and_two_policies_only(self):
        expanded, compat = load_declarations(DECLARATIONS / "expanded"), load_declarations(PROFILE)
        assert compat.repositories == expanded.repositories and compat.pins == expanded.pins
        assert compat.questions == expanded.questions and compat.exceptions == expanded.exceptions
        assert [r.id for r in compat.relationships] == [r.id for r in expanded.relationships]
        for old, new in zip(expanded.relationships, compat.relationships, strict=True):
            assert dataclasses.replace(new, contract=old.contract) == old
            assert {k: new.contract[k] for k in old.contract} == dict(old.contract)  # nothing replaced
            added = set(new.contract) - set(old.contract)
            assert added == {
                "R2": {"json_shape", "executable_checks"},
                "R12": {"adl_interface", "executable_checks"},
            }.get(new.id, set())
        assert set(compat.policy_params) == set(expanded.policy_params) | {"P9", "P10"}
        assert set(engine().policies) == set(engine(DECLARATIONS / "expanded").policies) | {"P9", "P10"}
        assert compat.digest != expanded.digest

    def test_the_six_repository_and_expanded_profiles_do_not_activate_the_new_policies(self):
        assert not {"P9", "P10"} & set(engine(DECLARATIONS).policies)
        assert not {"P9", "P10"} & set(engine(DECLARATIONS / "expanded").policies)

    def test_retained_p2_and_p8_outcomes_are_identical_to_the_expanded_profile(self):
        def kept(report):
            return [
                (o.policy_id, o.relationship_id, o.subject, o.status, o.reason, o.fingerprint)
                for o in report.result.outcomes
                if o.policy_id not in {"P9", "P10"}
            ]

        assert kept(scan()) == kept(scan(DECLARATIONS / "expanded"))

    @pytest.mark.parametrize(
        ("edit", "message"),
        [
            (lambda d: d["contracts"].__setitem__("R2", {"json": {}}), "cannot replace a declared block"),
            (lambda d: d["contracts"].__setitem__("R99", {"json_shape": {}}), "not a relationship of the parent"),
            (lambda d: d.__setitem__("relationships", []), "a contract profile only declares"),
            (lambda d: d.__setitem__("sets", {}), "a contract profile only declares"),
            (lambda d: d["policies"].__setitem__("P8", {}), "cannot replace a baseline policy"),
            (lambda d: d.__setitem__("extends", "compat"), "another profile"),
            (lambda d: d.__setitem__("extends", "../declarations"), "sibling profile"),
            (lambda d: d.__setitem__("extends", "missing"), "another profile"),
        ],
    )
    def test_a_contract_profile_cannot_rewrite_its_parent(self, tmp_path, edit, message):
        root = tmp_path / "declarations"
        shutil.copytree(DECLARATIONS, root)
        path = root / "compat" / "extension.yaml"
        data = yaml.safe_load(path.read_text())
        edit(data)
        path.write_text(yaml.safe_dump(data))
        with pytest.raises(ConfigError, match=message):
            load_declarations(path.parent)

    @pytest.mark.parametrize(
        ("rel", "block", "edit", "message"),
        [
            ("R2", "json_shape", lambda c: c["fields"].append({"path": "orphan.child", "type": "string"}), "no declared parent"),
            ("R2", "json_shape", lambda c: c["fields"].append({"path": "x", "type": "date"}), "type must be"),
            ("R2", "json_shape", lambda c: c.__setitem__("producer_opaque", ["nope"]), "producer_opaque"),
            ("R2", "json_shape", lambda c: c["consumer"].__setitem__("repo", "adl"), "two endpoints"),
            ("R12", "adl_interface", lambda c: c["exports"][0].pop("evidence"), "evidence"),
            ("R12", "adl_interface", lambda c: c["exports"][0].__setitem__("module", "other.mjs"), "not a declared adl_exports"),
            ("R12", "adl_interface", lambda c: c["exports"].append(c["exports"][0]), "duplicate expectation"),
            ("R12", "adl_interface", lambda c: c.__setitem__("consumer_revision", "main"), "consumer_revision"),
        ],
    )  # fmt: skip
    def test_malformed_contracts_are_configuration_errors(self, tmp_path, rel, block, edit, message):
        root = tmp_path / "declarations"
        shutil.copytree(DECLARATIONS, root)
        path = root / "compat" / "extension.yaml"
        data = yaml.safe_load(path.read_text())
        edit(data["contracts"][rel][block])
        path.write_text(yaml.safe_dump(data))
        with pytest.raises(ConfigError, match=message):
            Engine(load_declarations(path.parent))


# ---------------------------------------------------------------------------------------------------------------------
# The pinned snapshot is compatible; each contract finds what P2 and P8 cannot
# ---------------------------------------------------------------------------------------------------------------------


class TestPinnedSnapshot:
    def test_pinned_contracts_are_compatible_and_the_run_is_complete(self):
        report = scan()
        assert report.semantic["run_status"] == "complete"
        new = [o for o in report.result.outcomes if o.policy_id in {"P9", "P10"}]
        assert {(o.policy_id, o.subject) for o in new} == {
            ("P9", "shape:producer"), ("P9", "shape:consumer"), ("P9", "shape:enums"),
            *{("P10", f"interface:{m}") for m in
              ("generation_core.mjs", "output_writer.mjs", "eval_grader.mjs", "review_evidence.mjs", "autofix_guard.mjs")},
        }  # fmt: skip
        assert all(o.status is Status.CONSISTENT for o in new)
        producer = next(o for o in new if o.subject == "shape:producer")
        # additive fields of the producer the consumer does not read: compatible, reported
        assert producer.detail["additive"] == ["findings[].evidence[].url", "findings[].id", "gaps[].detail"]
        assert producer.detail["not_statically_checked"][0].startswith("findings[].lever.")
        assert {ev.repo for o in new for ev in o.evidence} == {"adl", "adt"}

    @pytest.mark.parametrize(
        ("mutation", "subject", "expected"),
        [
            (replace_text(ADL, FE, "runs: Number.isFinite(window.runs) ? window.runs : 0 ", "count: 0 "), "shape:producer", "window.runs"),
            (replace_text(ADL, FE, "evidence: (f.evidence ?? []).map(evidenceOf),", "evidence: { items: [] },"), "shape:producer", "findings[].evidence (as object)"),
            (replace_text(ADT, LI, "hypothesis: nullable(string)(f.hypothesis", "hypothesis: string(f.hypothesis"), "shape:consumer", "findings[].hypothesis: rejects absence"),
            (replace_text(ADT, LI, "impact: string(f.impact", "impact: stamp(f.impact"), "shape:consumer", "findings[].impact: validated as number"),
            (replace_text(ADT, LI, "    fact: string(f.fact, `${path}.fact`, 5000),", "    fact: string(f.fact, `${path}.fact`, 5000),\n    owner: string(f.owner, `${path}.owner`, 80),"), "shape:consumer", "findings[].owner: validated but not in the contract"),
            (replace_text(ADT, LI, "['config', 'variable', 'prompt', 'policy', 'external']", "['config', 'variable']"), "shape:enums", "findings[].lever.targets[].kind: external, policy, prompt"),
            # a ?? default lets null/absence through only if the check accepts the fallback itself (#25 review)
            (replace_text(ADT, LI, "nullable(stamp)(f.first_seen,", "stamp(f.first_seen ?? null,"), "shape:consumer", "findings[].first_seen: rejects absence"),
            (replace_text(ADT, LI, "string(e.summary ?? ''", "string(e.summary ?? 0"), "shape:consumer", "findings[].evidence[].summary: rejects absence"),
            (replace_text(ADT, LI, "string(e.summary ?? '', `${p}.summary`, 2000)", "string(e.summary ?? 'none', `${p}.summary`, 2)"), "shape:consumer", "findings[].evidence[].summary: rejects absence"),
            (replace_text(ADT, LI, "lever: nullable(lever)(f.lever,", "lever: lever(f.lever ?? null,"), "shape:consumer", "findings[].lever: rejects absence"),
        ],
    )  # fmt: skip
    def test_nested_breaks_that_matching_top_level_keys_cannot_see(self, mutation, subject, expected):
        report = scan(PROFILE, mutation)
        p9 = {o.subject: o for o in report.result.outcomes if o.policy_id == "P9"}
        assert p9[subject].status is Status.INCONSISTENT and expected in p9[subject].reason
        assert p9[subject].affected_repos == ("adt",) and p9[subject].impact.value == "breaks"
        assert all(o.status is Status.CONSISTENT for s, o in p9.items() if s != subject)
        assert all(o.status is Status.CONSISTENT for o in report.result.outcomes if o.policy_id == "P2")

    SEV = "    severity: oneOf(f.severity, `${path}.severity`, SEVERITIES),"
    HYP = "    hypothesis: nullable(string)(f.hypothesis, `${path}.hypothesis`, 5000),"

    @staticmethod
    def again(line, extra):
        """The same path validated a second time, right after its first check (#25 review)."""
        return replace_text(ADT, LI, line, f"{line}\n    {extra}")

    @pytest.mark.parametrize(
        ("mutations", "subject", "status", "expected"),
        [
            # a later, narrower check of a path is not ignored: the values only some checks reject are undetermined
            ([again(SEV, "again: oneOf(f.severity, `${path}.severity`, ['critical']),")],
             "shape:enums", Status.CANNOT_EVALUATE, "findings[].severity: info, warning rejected by some of its checks"),
            # a value no check accepts is a break, whatever the control flow
            ([replace_text(ADT, LI, SEVERITIES, "const SEVERITIES = ['warning', 'critical'];"),
              again(SEV, "again: oneOf(f.severity, `${path}.severity`, ['critical', 'warning']),")],
             "shape:enums", Status.INCONSISTENT, "findings[].severity: info"),
            # a later check that rejects null on a path the contract lets be null: undetermined, never a pass
            ([again(HYP, "again: string(f.hypothesis, `${path}.hypothesis`, 5000),")],
             "shape:consumer", Status.CANNOT_EVALUATE, "findings[].hypothesis: 1 of 2 checks reject absence"),
            # repeating the same check changes nothing
            ([again(SEV, "again: oneOf(f.severity, `${path}.severity`, SEVERITIES),"),
              again(HYP, "again: nullable(string)(f.hypothesis, `${path}.hypothesis`, 5000),")],
             "shape:enums", Status.CONSISTENT, "accepts every value"),
            # a nested validator's own object() check runs past its caller's null guard; without the guard, null breaks
            ([replace_text(ADT, LI, "lever: nullable(lever)(f.lever", "lever: lever(f.lever")],
             "shape:consumer", Status.INCONSISTENT, "findings[].lever: rejects"),
        ],
    )  # fmt: skip
    def test_every_check_of_a_repeatedly_validated_path_counts(self, mutations, subject, status, expected):
        report = scan(PROFILE, *mutations)
        p9 = {o.subject: o for o in report.result.outcomes if o.policy_id == "P9"}
        assert p9[subject].status is status and expected in p9[subject].reason
        assert all(
            o.status is Status.CONSISTENT for s, o in p9.items() if s not in {subject, "shape:enums", "shape:consumer"}
        )
        assert report.semantic["run_status"] == ("partial" if status is Status.CANNOT_EVALUATE else "complete")

    def test_a_guarded_nested_validator_accepts_what_its_guard_accepts(self):
        report = scan()
        consumer = next(o for o in report.result.outcomes if o.policy_id == "P9" and o.subject == "shape:consumer")
        assert consumer.status is Status.CONSISTENT
        # both checks of findings[].lever are evidence: nullable(lever)(f.lever, …) and lever's own object(v, path)
        quotes = {(ev.line_start, ev.quote) for ev in consumer.evidence}
        assert (51, "const l = object(v, path);") in quotes
        assert (98, "lever: nullable(lever)(f.lever, `${path}.lever`),") in quotes

    @pytest.mark.parametrize(
        ("old", "new", "expected"),
        [
            ("export function decideGeneration", "export async function decideGeneration", "is async"),
            ("{ aiOutput, context, labels = [] }", "{ aiOutput, ctx, labels = [] }", "no longer reads context"),
            ("{ aiOutput, context, labels = [] }", "{ aiOutput, context, labels }", "requires labels"),
        ],
    )
    def test_interface_breaks_with_the_name_still_exported(self, old, new, expected):
        report = scan(PROFILE, replace_text(ADL, "scripts/lib/generation_core.mjs", old, new))
        p8 = [o for o in report.result.outcomes if o.policy_id == "P8"]
        assert all(o.status is Status.CONSISTENT for o in p8)  # the name alone says compatible
        p10 = next(o for o in report.result.outcomes if o.subject == "interface:generation_core.mjs")
        assert p10.status is Status.INCONSISTENT and expected in p10.reason and p10.affected_repos == ("bench",)

    @pytest.mark.parametrize(
        ("path", "old", "new"),
        [
            ("scripts/lib/eval_grader.mjs", "applyPatchToCopy(fixtureDir, changes)", "applyPatchToCopy(fixtureDir, changes, mode)"),
            ("scripts/lib/eval_grader.mjs", "restoreGraderFiles(workDir, hiddenDir, files)", "restoreGraderFiles(workDir, files)"),
            ("scripts/lib/eval_grader.mjs", "  tampering: 'GRADER_TAMPERING',\n", ""),
            ("scripts/lib/output_writer.mjs", "export class GuardrailError extends Error {", "export function GuardrailError(message) {"),
            ("scripts/lib/review_evidence.mjs", "cwd = process.cwd(), ", ""),
        ],
    )  # fmt: skip
    def test_arity_member_kind_and_option_breaks(self, path, old, new):
        report = scan(PROFILE, replace_text(ADL, path, old, new))
        module = path.rsplit("/", 1)[1]
        assert (
            next(o for o in report.result.outcomes if o.subject == f"interface:{module}").status is Status.INCONSISTENT
        )

    @pytest.mark.parametrize(
        ("path", "old", "new"),
        [
            ("scripts/lib/generation_core.mjs", "{ aiOutput, context, labels = [] }", "{ aiOutput, context, labels = [], dryRun = false }"),
            ("scripts/lib/eval_grader.mjs", "  graderError: 'GRADER_ERROR',\n", "  graderError: 'GRADER_ERROR',\n  extra: 'X',\n"),
            ("scripts/lib/eval_grader.mjs", "restoreGraderFiles(workDir, hiddenDir, files)", "restoreGraderFiles(workDir, hiddenDir, files, opts = {})"),
            ("scripts/lib/eval_grader.mjs", "export function verifyTestRun", "export const extra = 1;\nexport function verifyTestRun"),
        ],
    )  # fmt: skip
    def test_compatible_provider_changes(self, path, old, new):
        report = scan(PROFILE, replace_text(ADL, path, old, new))
        assert report.semantic["run_status"] == "complete"
        assert all(o.status is Status.CONSISTENT for o in report.result.outcomes if o.policy_id in {"P8", "P10"})

    @pytest.mark.parametrize(
        ("mutation", "policy"),
        [
            (replace_text(ADL, FE, "generated_at: generatedAt,", "...extra, generated_at: generatedAt,"), "P9"),
            (replace_text(ADT, LI, "oneOf(f.severity, `${path}.severity`, SEVERITIES)", "oneOf(f.severity, where(path), SEVERITIES)"), "P9"),
            (replace_text(ADT, LI, SEVERITIES, "const SEVERITIES = ['info', SEVERITY_WARNING, 'critical'];"), "P9"),
            (replace_text(ADL, "scripts/lib/generation_core.mjs", "{ aiOutput, context, labels = [] }", "options"), "P10"),
            (replace_text("koydas/harness-bench", "src/adl.mjs", "    isTestFile: guard.isTestFile,", "    isTestFile: guard.isTestFile,\n    countTestCalls: guard.countTestCalls,"), "P10"),
            (replace_text(ADT, "docs/adr/ADR-017-loop-insights-command.md", "types, enumerations, array caps", "types"), "P9"),
            # a ?? fallback whose value is not a literal: what the check sees is not visible (#25 review)
            (replace_text(ADT, LI, "string(e.summary ?? ''", "string(e.summary ?? DEFAULT_SUMMARY"), "P9"),
            # a literal followed by an operation: its resulting value is not visible (#25 review)
            (replace_text(ADT, LI, SEVERITIES, "const SEVERITIES = ['info', 'warning', 'critical'].filter((x) => x !== 'info');"), "P9"),
            (replace_text(ADT, LI, "['config', 'variable', 'prompt', 'policy', 'external']", "['config', 'variable', 'prompt', 'policy', 'external'].slice(1)"), "P9"),
            (replace_text(ADL, FE, "    gaps: (diagnosis?.gaps ?? []).map((g) => ({ id: g.id, title: g.title, detail: g.detail })),\n  };", "    gaps: (diagnosis?.gaps ?? []).map((g) => ({ id: g.id, title: g.title, detail: g.detail })),\n  } && {};"), "P9"),
            (replace_text(ADL, "scripts/lib/eval_grader.mjs", "export const GRADER_FAILURES = Object.freeze({", "export const GRADER_FAILURES = Object.freeze({}) && Object.freeze({"), "P10"),
            # a same-file nested validator that is not a function declaration: its checks are not read (#25 review)
            (replace_text(ADT, LI, "function finding(v, path) {", "const finding = (v, path) => {"), "P9"),
            # an object argument received through a rest parameter: the keys it reads are not visible (#25 review)
            (replace_text(ADL, "scripts/lib/generation_core.mjs", "{ aiOutput, context, labels = [] }", "...options"), "P10"),
            # an export aliasing a function: its kind is not visible, never a proven kind change (#25 review)
            (replace_text(ADL, "scripts/lib/generation_core.mjs", "export function decideGeneration(", "export const decideGeneration = internalDecideGeneration;\nfunction internalDecideGeneration("), "P10"),
            # a named .map callback whose body continues past the object literal (#25 review)
            (replace_text(ADL, FE, "pr: ev.pr ?? null, url: ev.url ?? null });", "pr: ev.pr ?? null, url: ev.url ?? null }) && {};"), "P9"),
            # a required nested object now built by a helper: its children are not visible, so neither present nor absent
            (replace_text(ADL, FE, "window: { from: stamp(window.from), to: stamp(window.to), runs: Number.isFinite(window.runs) ? window.runs : 0 },", "window: windowOf(window),"), "P9"),
        ],
    )  # fmt: skip
    def test_missing_or_unreadable_evidence_is_never_a_pass(self, mutation, policy):
        report = scan(PROFILE, mutation)
        assert report.semantic["run_status"] == "partial"
        outcomes = [o for o in report.result.outcomes if o.policy_id == policy]
        assert any(o.status is Status.CANNOT_EVALUATE for o in outcomes)
        assert not any(o.status is Status.INCONSISTENT for o in outcomes)


# ---------------------------------------------------------------------------------------------------------------------
# Pull requests: introduced / pre-existing / resolved / undetermined, exit codes unchanged
# ---------------------------------------------------------------------------------------------------------------------


class TestPullRequests:
    def test_introduced_nested_break_fails_the_gate_where_p2_alone_passes(self):
        a = analyze(CASES["nested_break"])
        assert a.exit_code == 1 and a.semantic["gate"]["result"] == "fail"
        (f,) = a.semantic["findings"]["introduced"]
        assert (f["policy_id"], f["relationship_id"], f["subject"]) == ("P9", "R2", "shape:producer")
        assert f["affected_repos"] == ["adt"] and f["detail"]["missing"] == ["findings[].severity"]
        assert f["impact"] == "breaks" and f["severity"] == "high"
        before = analyze(CASES["nested_break"], profile=DECLARATIONS / "expanded")
        assert before.exit_code == 0 and not before.semantic["findings"]["introduced"]  # the same PR passes P2

    def test_removed_consumed_export_is_introduced_by_p8_and_p10(self):
        a = analyze(CASES["export_removed"])
        assert a.exit_code == 1
        assert keys(a.semantic["findings"]["introduced"]) == {
            ("P8", "R12", "exports:generation_core.mjs"),
            ("P10", "R12", "interface:generation_core.mjs"),
        }
        assert all(f["affected_repos"] == ["bench"] for f in a.semantic["findings"]["introduced"])

    def test_a_signature_change_behind_an_unchanged_name_is_introduced_by_p10_only(self):
        a = analyze(CASES["export_async"])
        assert a.exit_code == 1
        assert keys(a.semantic["findings"]["introduced"]) == {("P10", "R12", "interface:generation_core.mjs")}

    @pytest.mark.parametrize("name", ["compatible_additive", "consumer_widens"])
    def test_compatible_changes_pass(self, name):
        a = analyze(CASES[name])
        assert a.exit_code == 0 and a.semantic["run_status"] == "complete" and a.semantic["gate"]["result"] == "pass"
        assert "R2" in {e["relationship_id"] for e in a.semantic["impact"]}
        assert not any(a.semantic["findings"].values())

    def test_compatible_additive_is_reported_as_additive(self):
        a = analyze(CASES["compatible_additive"])
        assert {e["relationship_id"] for e in a.semantic["impact"]} >= {"R2", "R12"}
        changed = {(v["policy_id"], v["subject"]) for v in a.semantic["value_changes"]}
        assert ("P9", "shape:producer") in changed

    def test_consumer_narrowing_is_introduced(self):
        a = analyze(CASES["consumer_narrows"])
        assert a.exit_code == 1
        (f,) = a.semantic["findings"]["introduced"]
        assert (f["policy_id"], f["subject"]) == ("P9", "shape:enums")
        assert f["detail"]["rejected_contract_values"] == {"findings[].severity": ["info"]}

    @pytest.mark.parametrize(("name", "policy", "subject"), [
        ("producer_unreadable", "P9", "shape:producer"),
        ("interface_opaque", "P10", "interface:generation_core.mjs"),
    ])  # fmt: skip
    def test_missing_evidence_is_undetermined_and_incomplete_never_a_pass(self, name, policy, subject):
        a = analyze(CASES[name])
        assert (
            a.exit_code == 2 and a.semantic["run_status"] == "partial" and a.semantic["gate"]["result"] == "incomplete"
        )
        assert not any(a.semantic["findings"].values())  # no finding on either side: nothing to label
        # M2 rule: a head outcome that cannot be evaluated makes the run incomplete even without a finding
        assert (policy, "R12" if policy == "P10" else "R2", subject) in keys(a.semantic["unevaluated"])
        assert any("could not be evaluated" in r for r in a.semantic["gate"]["incomplete_reasons"])

    def test_unreadable_evidence_on_a_side_with_a_finding_is_an_undetermined_delta(self):
        """Base already incompatible (P9 finding), head unreadable: neither introduced nor resolved."""
        narrowed = replace_text(ADT, LI, SEVERITIES, "const SEVERITIES = ['warning', 'critical'];")
        unreadable = replace_text(
            ADT, LI, "oneOf(f.severity, `${path}.severity`, SEVERITIES)", "oneOf(f.severity, where(path), SEVERITIES)"
        )
        case = CompatCase("unknown", ADT, 2392, (unreadable,), base=(narrowed,))
        a = analyze(case, ad_hoc=True)
        assert a.exit_code == 2
        assert ("P9", "R2", "shape:enums") in keys(a.semantic["findings"]["undetermined"])
        assert not a.semantic["findings"]["introduced"] and not a.semantic["findings"]["resolved"]

    def test_pre_existing_incompatibility_never_fails_the_gate(self):
        narrowed = replace_text(ADT, LI, SEVERITIES, "const SEVERITIES = ['warning', 'critical'];")
        case = dataclasses.replace(CASES["compatible_additive"], number=2390, world=(narrowed,))
        a = analyze(case, ad_hoc=True)
        assert a.exit_code == 0 and a.semantic["gate"]["result"] == "pass"
        assert keys(a.semantic["findings"]["pre_existing"]) == {("P9", "R2", "shape:enums")}
        assert not a.semantic["findings"]["introduced"]

    def test_a_consumer_fix_is_resolved(self):
        narrowed = "const SEVERITIES = ['warning', 'critical'];"
        case = CompatCase(
            "fix", ADT, 2391, (replace_text(ADT, LI, narrowed, SEVERITIES),),
            base=(replace_text(ADT, LI, SEVERITIES, narrowed),),
        )  # fmt: skip
        a = analyze(case, ad_hoc=True)
        assert a.exit_code == 0
        assert keys(a.semantic["findings"]["resolved"]) == {("P9", "R2", "shape:enums")}


class TestCommittedFixtures:
    def test_one_record_per_case_and_nothing_else(self):
        assert sorted(RECORDS.rglob("*.json")) == sorted(fixture_path(c) for c in CASES.values())

    @pytest.mark.parametrize("case", CASES.values(), ids=lambda c: c.name)
    def test_record_is_versioned_synthetic_and_what_the_case_writes(self, case):
        data = json.loads(fixture_path(case).read_text())
        assert data["schema_version"] == FIXTURE_SCHEMA_VERSION and data["synthetic"]
        assert fixture_path(case).read_text() == fixture_json(case.pull_request(), synthetic=case.note)

    @pytest.mark.parametrize("case", CASES.values(), ids=lambda c: c.name)
    def test_the_listed_files_explain_the_tree_difference(self, case):
        world = PRWorld(case, snapshots=SNAPSHOTS, records=RECORDS)
        pr = world.pull_request(case.slug, case.number)
        diff = tree_changes(world.tree(case.slug, pr.base_sha), world.tree(case.slug, pr.head_sha))
        assert diff and diff <= {f.path for f in pr.files}


# ---------------------------------------------------------------------------------------------------------------------
# Consumer-owned executable evidence: read, matched, reported apart; never executed, never part of the gate
# ---------------------------------------------------------------------------------------------------------------------


def attestation(case, *, relationship="R2", check="findings-roundtrip", result="pass", revisions=None, **extra):
    head = {
        "adl": case.head_sha if case.slug == ADL else ADL_SHA,
        "adt": case.head_sha if case.slug == ADT else ADT_SHA,
    }
    body = {
        "schema": SCHEMA, "schema_version": 1, "relationship": relationship, "check": check,
        "revisions": revisions or head, "clean": True, "result": result,
        "command": "node --test tests/compat/findings-roundtrip.test.mjs", "ran_at": "2026-12-08T12:00:00Z",
        "counts": {"tests": 5, "passed": 5 if result == "pass" else 4, "failed": 0 if result == "pass" else 1},
    }  # fmt: skip
    body.update(extra)
    return json.dumps(body).encode()


def parsed(data, log=None):
    return parse_attestation("a.json", data, declared_checks(engine()), log)


class TestAttestations:
    def test_without_attestations_the_report_is_the_m2_report(self):
        a, b = analyze(CASES["nested_break"]), analyze(CASES["nested_break"], attestations=None)
        assert "executable_verification" not in a.semantic and "attestations" not in a.semantic["inputs"]
        assert a.semantic == b.semantic

    def test_a_passing_test_never_overrides_a_static_break_and_both_are_reported(self):
        case = CASES["nested_break"]
        a = analyze(case, attestations=[parsed(attestation(case))])
        assert a.exit_code == 1 and a.semantic["gate"]["result"] == "fail"
        x = a.semantic["executable_verification"]
        assert x["relationships"] == [{
            "relationship_id": "R2", "check": "findings-roundtrip", "owner": "adt", "producer": "adl",
            "head_revisions": {"adl": case.head_sha, "adt": ADT_SHA}, "executable": "pass",
        }]  # fmt: skip
        assert x["attestations"][0]["match"] == "head" and "never changes the gate" in x["rule"]
        md = render_pr_markdown(a.semantic)
        assert "## Executable verification (consumer-owned, attested; not part of the gate)" in md

    def test_a_failing_test_is_reported_and_leaves_a_static_pass_and_exit_code_alone(self):
        case = CASES["compatible_additive"]
        a = analyze(case, attestations=[parsed(attestation(case, result="fail"))])
        assert a.exit_code == 0 and a.semantic["gate"]["result"] == "pass"
        rows = {r["relationship_id"]: r["executable"] for r in a.semantic["executable_verification"]["relationships"]}
        assert rows == {"R2": "fail", "R12": "not_provided"}

    def test_attestations_are_inputs_of_the_result_digest(self):
        case = CASES["compatible_additive"]
        one, other = attestation(case), attestation(case, ran_at="2026-12-08T13:00:00Z")
        a, b = analyze(case, attestations=[parsed(one)]), analyze(case, attestations=[parsed(other)])
        assert a.semantic["inputs"]["attestations"] == [hashlib.sha256(one).hexdigest()]
        assert a.semantic["result_digest"] != b.semantic["result_digest"]

    def test_stale_and_base_attestations_are_listed_but_never_count_for_the_head(self):
        case = CASES["nested_break"]
        stale = attestation(case, revisions={"adl": "1" * 40, "adt": ADT_SHA})
        base = attestation(case, revisions={"adl": ADL_SHA, "adt": ADT_SHA}, result="fail")
        x = analyze(case, attestations=[parsed(stale), parsed(base)]).semantic["executable_verification"]
        assert sorted(r["match"] for r in x["attestations"]) == ["base", "stale"]
        assert x["relationships"][0]["executable"] == "not_provided"

    def test_conflicting_head_results_are_reported_as_conflicting(self):
        case = CASES["nested_break"]
        both = [parsed(attestation(case)), parsed(attestation(case, result="fail", ran_at="2026-12-08T13:00:00Z"))]
        x = analyze(case, attestations=both).semantic["executable_verification"]
        assert x["relationships"][0]["executable"] == "conflicting"

    @pytest.mark.parametrize(
        ("edit", "reason"),
        [
            (lambda b: b.update(schema="other"), "schema must be"),
            (lambda b: b.update(check="unknown"), "not an executable check declared"),
            (lambda b: b.update(relationship="R3"), "not an executable check declared"),
            (lambda b: b.update(clean=False), "clean must be true"),
            (lambda b: b.update(revisions={"adl": ADL_SHA}), "revisions must name exactly"),
            (lambda b: b.update(revisions={"adl": "main", "adt": ADT_SHA}), "40-hex"),
            (lambda b: b.update(result="passed"), "result must be"),
            (lambda b: b.update(ran_at="yesterday"), "ran_at"),
            (lambda b: b.update(url="http://example.test/log"), "https"),
            (lambda b: b.update(log={"path": "../log.tap", "sha256": "0" * 64}), "log.path"),
            (lambda b: b.update(script="rm -rf /"), "unknown field"),
        ],
    )
    def test_malformed_attestations_are_rejected_and_reported(self, edit, reason):
        body = json.loads(attestation(CASES["nested_break"]))
        edit(body)
        a = parsed(json.dumps(body).encode())
        assert a.rejected is not None and reason in a.rejected
        section = executable_section([a], declared_checks(engine()), frozenset({"R2"}), {}, {})
        assert section["attestations"][0]["match"] == "rejected"
        assert section["relationships"][0]["executable"] == "not_provided"

    @pytest.mark.parametrize("data", [b"not json", b"[]", b"x" * (64 * 1024 + 1)])
    def test_unreadable_attestations_are_rejected(self, data):
        assert parsed(data).rejected

    def test_the_log_hash_is_verified_when_the_log_is_provided(self, tmp_path):
        log = b"TAP version 13\nok 1 - round-trip\n1..1\n"
        body = attestation(
            CASES["nested_break"], log={"path": "roundtrip.tap", "sha256": hashlib.sha256(log).hexdigest()}
        )
        checks = declared_checks(engine())
        (tmp_path / "a.json").write_bytes(body)
        assert not load_attestation(tmp_path / "a.json", checks).log_verified  # log absent: attested, not verified
        (tmp_path / "roundtrip.tap").write_bytes(log)
        assert load_attestation(tmp_path / "a.json", checks).log_verified
        (tmp_path / "roundtrip.tap").write_bytes(log + b"not ok 2\n")
        assert "does not match" in (load_attestation(tmp_path / "a.json", checks).rejected or "")

    def test_a_missing_attestation_file_is_a_configuration_error(self, tmp_path):
        with pytest.raises(ConfigError):
            load_attestation(tmp_path / "absent.json", declared_checks(engine()))

    def test_declared_checks_are_validated(self):
        e = engine()
        assert set(declared_checks(e)) == {("R2", "findings-roundtrip"), ("R12", "bench-runner-oracle")}
        bad = copy.deepcopy(dict(e.graph.get("R2").contract))
        bad["executable_checks"] = [{"id": "x", "owner": "homelab", "description": "d"}]
        rels = tuple(dataclasses.replace(r, contract=bad) if r.id == "R2" else r for r in e.decl.relationships)
        with pytest.raises(ConfigError, match="owner must be an endpoint"):
            declared_checks(Engine(dataclasses.replace(e.decl, relationships=rels)))


# ---------------------------------------------------------------------------------------------------------------------
# The manual, read-only entry point
# ---------------------------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def cache(tmp_path_factory):
    return materialize_pr_cache(
        tmp_path_factory.mktemp("compat-cache"), CASES.values(), snapshots=SNAPSHOTS, records=RECORDS
    )


def cli(cache, out, ref, *extra):
    return main([
        "analyze-pr", ref, "--declarations", str(PROFILE), "--revisions", "expanded", "--offline",
        "--cache-dir", str(cache), "--as-of", "2026-12-08", "--no-store", "--output-dir", str(out), "--quiet", *extra,
    ])  # fmt: skip


@pytest.mark.parametrize(("name", "code"), [
    ("nested_break", 1), ("export_removed", 1), ("compatible_additive", 0), ("producer_unreadable", 2),
])  # fmt: skip
def test_cli_exit_codes_are_the_m2_exit_codes(cache, tmp_path, name, code):
    case = CASES[name]
    assert cli(cache, tmp_path, f"{case.slug}#{case.number}") == code


def test_cli_reports_an_attestation_beside_the_gate(cache, tmp_path):
    case = CASES["nested_break"]
    (tmp_path / "att.json").write_bytes(attestation(case))
    assert cli(cache, tmp_path / "out", f"{case.slug}#{case.number}", "--attestation", str(tmp_path / "att.json")) == 1
    report = json.loads((tmp_path / "out" / "pr-impact.json").read_text())
    assert report["semantic"]["executable_verification"]["relationships"][0]["executable"] == "pass"
    assert "Executable verification" in (tmp_path / "out" / "pr-impact.md").read_text()
    assert cli(cache, tmp_path / "o2", f"{case.slug}#{case.number}", "--attestation", str(tmp_path / "nope.json")) == 3


# ---------------------------------------------------------------------------------------------------------------------
# Extractors: one documented shape each; anything else is an error, never a guess
# ---------------------------------------------------------------------------------------------------------------------


class TestExtractors:
    def test_object_paths_of_maps_inline_and_named(self):
        from repo_orchestrator.extract import js_object_paths

        code = (
            "const row = (r) => ({ a: r.a, b: { c: 1 } });\n"
            "export function build(x) {\n  // return { fake: 1 }\n"
            "  return { list: x.map(row), tags: x.map(String), nested: { deep: (x ?? []).map((y, i) => ({ k: i })) } };\n}\n"
        )
        assert js_object_paths(code, "export function build", r"return\s*\{").value == {
            "list": "array", "list[]": "object", "list[].a": "value", "list[].b": "object", "list[].b.c": "value",
            "nested": "object", "nested.deep": "array", "nested.deep[]": "object", "nested.deep[].k": "value",
            "tags": "array", "tags[]": "value",
        }  # fmt: skip
        values = js_object_paths(
            "export function b(x) {\n  return { v: x.map((y) => y.b) };\n}\n", "export function b", r"return\s*\{"
        )
        assert values.value == {"v": "array", "v[]": "value"}

    @pytest.mark.parametrize(
        "body",
        ["{ ...rest }", "{ [key]: 1 }", "{ a: x.map(row, 1) }", "{ a: x.map(missing) }", "{ a: x.map(lib.row) }"],
    )
    def test_object_paths_refuse_what_they_cannot_read(self, body):
        from repo_orchestrator.extract import ExtractionError, js_object_paths

        with pytest.raises(ExtractionError):
            js_object_paths(
                f"export function build(x) {{\n  return {body};\n}}\n", "export function build", r"return\s*\{"
            )

    @pytest.mark.parametrize(
        ("subject", "helper", "extra", "accepted"),
        [
            ("v.a ?? ''", "string", ", 10", True),
            ("v.a ?? 'too long'", "string", ", 3", False),
            ("v.a ?? 0", "stamp", "", True),
            ("v.a ?? 0", "string", ", 10", False),
            ("v.a ?? null", "stamp", "", False),
            ("v.a ?? 'warning'", "oneOf", ", ['info', 'warning']", True),
            ("v.a ?? 'fatal'", "oneOf", ", ['info', 'warning']", False),
            ("v.a ?? []", "array", ", 5", True),
            ("v.a", "stamp", "", False),
        ],
    )
    def test_a_default_accepts_null_and_absence_only_if_the_check_accepts_it(self, subject, helper, extra, accepted):
        from repo_orchestrator.extract import js_validated_paths

        code = f"function parse(v) {{\n  {helper}({subject}, 'a'{extra});\n}}\n"
        helpers = {"string": "string", "stamp": "number", "oneOf": "enum", "array": "array"}
        (row,) = js_validated_paths(code, "parse", "export", helpers, "nullable")["a"]
        assert row.nullable is accepted

    def test_a_default_that_is_not_a_literal_is_unsupported(self):
        from repo_orchestrator.extract import ExtractionError, js_validated_paths

        with pytest.raises(ExtractionError, match="not a literal"):
            js_validated_paths(
                "function parse(v) {\n  stamp(v.a ?? NOW, 'a');\n}\n",
                "parse",
                "export",
                {"stamp": "number"},
                "nullable",
            )

    def test_export_signatures_of_every_supported_shape(self):
        from repo_orchestrator.extract import Param, js_export_signatures

        sigs = {
            k: v.value
            for k, v in js_export_signatures(
                "export const a = async ({ x, y = 1, ...more }, z = 2) => x;\n"
                "export const b = (p) => p;\n"
                "export const c = Object.freeze({ k: 1, 'q': 2 });\n"
                "export const d = compute(1);\n"
                "export let e = 1;\n"
                "export function f(...args) {}\n"
                "export const g = ['x'];\n"
                "export const h = internalH;\n"
            ).items()
        }
        assert sigs["a"].kind == "function" and sigs["a"].is_async
        assert sigs["a"].params == (
            Param("object", False, (("x", False), ("y", True)), True),
            Param("positional", True),
        )
        assert sigs["b"].params == (Param("positional", False),)
        assert (sigs["c"].kind, sigs["c"].members) == ("object", ("k", "q"))
        # a call, an alias or a rebindable binding: what it evaluates to is not visible (#25 review); a literal is a value
        assert sigs["d"].kind == sigs["e"].kind == sigs["h"].kind == "unknown"
        assert sigs["g"].kind == "value"
        assert sigs["f"].params == (Param("rest", True),)

    @pytest.mark.parametrize(
        "code", ["export function f([a, b]) {}", "export function* f() {}", "export function f({ a: { b } }) {}"]
    )
    def test_export_signatures_refuse_unsupported_parameters(self, code):
        from repo_orchestrator.extract import ExtractionError, js_export_signatures

        with pytest.raises(ExtractionError):
            js_export_signatures(code)


# ---------------------------------------------------------------------------------------------------------------------
# Documentation: the example is what the fixtures produce; the pages exist and are linked
# ---------------------------------------------------------------------------------------------------------------------

EXAMPLES = DECLARATIONS.parent / "docs" / "m2" / "examples"


def example_semantic():
    att = load_attestation(EXAMPLES / "attestations" / "findings-roundtrip.json", declared_checks(engine()))
    assert att.rejected is None and att.log_verified
    return analyze(CASES["nested_break"], attestations=[att]).semantic


def test_the_compat_example_is_what_the_offline_fixtures_produce():
    assert (EXAMPLES / "compat-nested-break.md").read_text() == render_pr_markdown(example_semantic()), (
        "regenerate docs/m2/examples/compat-nested-break.md"
    )


def test_the_compat_page_is_linked_and_names_every_case_and_option():
    m2 = DECLARATIONS.parent / "docs" / "m2"
    page = (m2 / "contract-compatibility.md").read_text()
    assert "(contract-compatibility.md)" in (m2 / "README.md").read_text()
    assert "`--attestation" in (m2 / "usage.md").read_text().split("## `analyze-pr` options")[1]
    for case in CASES.values():
        assert f"#{case.number}" in page, case.name
    for word in ("compatible", "breaking", "insufficient evidence", "never changes the gate", "ADR-0019"):
        assert word in page, word
