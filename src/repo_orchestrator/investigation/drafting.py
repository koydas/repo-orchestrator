"""M6 (ADR-0021): draft architecture reviews of a declared portfolio from an ``engineering-maturity`` review queue.

Pure apart from the source it is handed: the caller reads the queue and writes the files. The model is reached only
through :meth:`Investigator.converse`; the level is decided here (ADR-0021 §5) and ``reviewer`` is always left empty."""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote as url_quote

from ..collector.snapshot import Limits, Missing, RepoTarget, collect, glob_regex
from ..collector.source import SHA_RE, WORKFLOW_RE, SnapshotSource, SourceError, WorkflowRun
from ..declarations import read_yaml
from ..models import Cause, ConfigError, digest
from .budgets import DRAFT_BUDGET, MODEL, Budget
from .domain import ICause, Observation, QuoteCheck
from .draft_prompt import (
    DRAFT_PROMPT_VERSION,
    SYSTEM_PROMPT,
    DraftAnswer,
    opening_message,
    parse_draft_reply,
)
from .investigator import Investigator
from .provider import Provider, Recording
from .reader import PinnedReader
from .store import InvestigationStore
from .verify import check_quotes

CRITERIA = frozenset({"architecture-review"})  # another criterion needs the owner's decision (ADR-0021 §8)
MAX_DRAFT_LEVEL = 3
MAX_QUEUE_BYTES = 4 * 1_048_576
_SLUG = re.compile(r"^[A-Za-z0-9][\w.-]*/[A-Za-z0-9_.][\w.-]*$")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


class DraftSource(SnapshotSource, Protocol):
    def workflow_runs(self, slug: str, workflow: str, sha: str) -> tuple[WorkflowRun, ...]: ...


# ---- profile and queue -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Repository:
    id: str
    slug: str
    documents: tuple[str, ...]
    implementation: tuple[str, ...]
    workflows: tuple[str, ...]


@dataclass(frozen=True)
class Profile:
    questions: Mapping[str, str]  # criterion id -> question
    repositories: Mapping[str, Repository]  # by slug

    @property
    def digest(self) -> str:
        return digest(
            {
                "criteria": dict(self.questions),
                "repositories": [dataclasses.asdict(r) for r in self.repositories.values()],
            }
        )


def _strings(obj: Mapping[str, Any], key: str, where: str) -> tuple[str, ...]:
    value = obj.get(key)
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f"{where}: '{key}' must be a non-empty list of strings")
    return tuple(value)


def load_profile(directory: Path) -> Profile:
    data = read_yaml(directory / "profile.yaml")
    criteria, repositories = data.get("criteria"), data.get("repositories")
    if not isinstance(criteria, list) or not criteria or not isinstance(repositories, list) or not repositories:
        raise ConfigError("profile.yaml: 'criteria' and 'repositories' must be non-empty lists")
    questions: dict[str, str] = {}
    for c in criteria:
        if not isinstance(c, dict) or c.get("id") not in CRITERIA or not isinstance(c.get("question"), str):
            raise ConfigError(f"profile.yaml: a criterion needs a question and an id among {sorted(CRITERIA)}")
        questions[c["id"]] = c["question"]
    repos: dict[str, Repository] = {}
    ids: set[str] = set()
    for r in repositories:
        if not isinstance(r, dict):
            raise ConfigError("profile.yaml: a repository must be a mapping")
        rid, slug = r.get("id"), r.get("slug")
        if not (isinstance(rid, str) and _ID.match(rid) and isinstance(slug, str) and _SLUG.match(slug)):
            raise ConfigError(f"profile.yaml: invalid repository id or slug ({rid!r}, {slug!r})")
        if rid in ids or slug in repos:
            raise ConfigError(f"profile.yaml: repository {rid!r} / {slug!r} is declared twice")
        ids.add(rid)
        workflows = _strings(r, "workflows", slug)
        if not all(WORKFLOW_RE.match(w) for w in workflows):
            raise ConfigError(f"profile.yaml: {slug}: a workflow is a file name such as ci.yml")
        repos[slug] = Repository(
            rid, slug, _strings(r, "documents", slug), _strings(r, "implementation", slug), workflows
        )
    return Profile(questions, repos)


def read_queue(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_QUEUE_BYTES:
        raise ConfigError(f"review queue: larger than {MAX_QUEUE_BYTES} bytes")
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise ConfigError("review queue: not valid JSON") from exc
    if not isinstance(data, dict):
        raise ConfigError("review queue: expected an object keyed by 'owner/repo:criterion'")
    return data


@dataclass(frozen=True)
class Entry:
    key: str
    criterion: str
    repository: Repository
    sha: str


@dataclass
class Selection:
    accepted: list[Entry] = field(default_factory=list)
    already_reviewed: list[str] = field(default_factory=list)
    rejected: list[dict[str, str]] = field(default_factory=list)


def select(profile: Profile, queue: Mapping[str, Any]) -> Selection:
    """Which queue entries the profile allows. Only the key and ``revisions`` / ``reviewer`` are read from an entry."""
    out = Selection()
    for key in sorted(queue):
        slug, _, criterion = key.rpartition(":")
        record = queue[key]
        repo = profile.repositories.get(slug)
        reason = None
        if criterion not in profile.questions:
            reason = "criterion_not_declared"
        elif repo is None:
            reason = "repository_not_declared"
        elif not isinstance(record, dict):
            reason = "bad_entry"
        elif isinstance(record.get("reviewer"), str) and record["reviewer"].strip():
            out.already_reviewed.append(key)
            continue
        else:
            revisions = record.get("revisions")
            sha = revisions.get(slug) if isinstance(revisions, dict) and set(revisions) == {slug} else None
            if isinstance(sha, str) and SHA_RE.match(sha):
                out.accepted.append(Entry(key, criterion, repo, sha))
                continue
            reason = "bad_revisions"
        out.rejected.append({"key": key, "reason": reason})
    return out


# ---- what code decides -------------------------------------------------------------------------------------------


def stage_of(repo: Repository, path: str) -> int | None:
    """1 documentation, 2 implementation, None neither. Documentation wins when both match."""
    if any(glob_regex(g).match(path) for g in repo.documents):
        return 1
    if any(glob_regex(g).match(path) for g in repo.implementation):
        return 2
    return None


@dataclass(frozen=True)
class CiResult:
    status: str  # succeeded | not_succeeded | unavailable
    detail: str
    runs: tuple[tuple[str, str], ...] = ()  # (workflow, url)


def check_ci(source: DraftSource, repo: Repository, sha: str) -> CiResult:
    """Every declared workflow's latest completed run of this repository at this commit succeeded."""
    good: list[tuple[str, str]] = []
    for workflow in repo.workflows:
        try:
            runs = source.workflow_runs(repo.slug, workflow, sha)
        except SourceError as exc:
            if (
                exc.kind == Cause.NOT_FOUND
            ):  # the repository has no such workflow: an observed absence, not a failed read
                return CiResult("not_succeeded", f"{workflow}: no such workflow")
            return CiResult("unavailable", f"{workflow}: {exc.kind}")
        completed = sorted(
            (r for r in runs if r.head_sha == sha and r.head_repository == repo.slug and r.status == "completed"),
            key=lambda r: r.created_at,
            reverse=True,
        )
        if not completed or completed[0].conclusion != "success":
            why = completed[0].conclusion if completed else "no completed run"
            return CiResult("not_succeeded", f"{workflow}: {why}")
        if not completed[0].html_url.startswith(f"https://github.com/{repo.slug}/actions/runs/"):
            return CiResult("unavailable", f"{workflow}: unexpected run URL")
        good.append((workflow, completed[0].html_url))
    return CiResult("succeeded", "all declared workflows succeeded", tuple(good))


def _quote_rows(repo: Repository, answer: DraftAnswer, checks: Sequence[QuoteCheck]) -> list[dict[str, Any]]:
    return [
        {
            "path": k.quote.path, "lines": [k.quote.line_start, k.quote.line_end], "text": k.quote.text,
            "status": k.status, "reason": k.reason, "detail": detail, "stage": stage_of(repo, k.quote.path),
        }
        for k, detail in zip(checks, answer.details, strict=True)
    ]  # fmt: skip


def _observation_rows(observations: Sequence[Observation]) -> list[dict[str, Any]]:
    unique = {(o.repo, o.path, o.line, o.pattern): o for o in observations}
    return [dataclasses.asdict(o) for o in unique.values()]


def decide_draft(
    entry: Entry, answer: DraftAnswer, checks: Sequence[QuoteCheck], source: DraftSource
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """(ledger record or None, report fields). The level is the lowest of the proposal and what the evidence supports."""
    repo, sha = entry.repository, entry.sha
    info: dict[str, Any] = {
        "proposed_level": answer.level, "level": None, "rationale": answer.rationale,
        "claimed_behaviour": answer.claimed_behaviour, "next_step": answer.next_step,
        "quotes": _quote_rows(repo, answer, checks),
    }  # fmt: skip

    def none(status: str, cause: str | None) -> tuple[None, dict[str, Any]]:
        return None, {**info, "status": status, "cause": cause}

    if any(k.status != "verified" for k in checks):
        return none("no_draft", ICause.QUOTE_UNVERIFIED)
    if answer.level is None:
        return none("no_draft", ICause.UNDETERMINED)
    if answer.level == 0:
        return none("candidate_defect", None)
    stages = [stage_of(repo, k.quote.path) for k in checks]
    if 1 not in stages:
        return none("no_draft", "requirement_not_quoted")
    supported = 2 if 2 in stages else 1
    ci: CiResult | None = None
    if supported == 2 and answer.level >= 3:
        ci = check_ci(source, repo, sha)
        info["ci"] = dataclasses.asdict(ci)
        if ci.status == "succeeded":
            supported = 3
    level = min(answer.level, supported, MAX_DRAFT_LEVEL)
    evidence = []
    for k, detail, stage in zip(checks, answer.details, stages, strict=True):
        if stage is None or stage > level:
            continue
        q = k.quote
        url = f"https://github.com/{repo.slug}/blob/{sha}/{url_quote(q.path)}#L{q.line_start}-L{q.line_end}"
        evidence.append({"stage": stage, "url": url, "detail": detail})
    if level == 3 and ci is not None:
        for workflow, url in ci.runs:
            detail = (
                f"Workflow {workflow} succeeded at {sha}. Code did not check what it exercises; "
                f"confirm that it covers: {answer.claimed_behaviour}"
            )
            evidence.append({"stage": 3, "url": url, "detail": detail})
    header = f"Draft by repo-orchestrator, not reviewed. Model proposed level {answer.level}; code allows {level}. "
    record = {
        "revisions": {repo.slug: sha}, "level": level, "reviewer": "", "rationale": header + answer.rationale,
        "evidence": evidence,
    }  # fmt: skip
    info.update(level=level, status="drafted", cause=None)
    return record, info


# ---- the run -----------------------------------------------------------------------------------------------------


@dataclass
class Drafted:
    ledger: dict[str, Any]
    report: dict[str, Any]
    used_keys: set[str]

    @property
    def incomplete(self) -> bool:
        c = self.report["counts"]
        return bool(c["no_draft"] or c["ci_unavailable"] or not (c["accepted"] or c["already_reviewed"]))


def run_id_of(profile: Profile, entries: Sequence[Entry], budget: Budget) -> str:
    return digest(
        {"profile": profile.digest, "entries": [(e.key, e.sha) for e in entries], "model": MODEL,
         "prompt": DRAFT_PROMPT_VERSION, "budget": dataclasses.asdict(budget)}
    )[:16]  # fmt: skip


def draft_reviews(
    profile: Profile,
    queue: Mapping[str, Any],
    source: DraftSource,
    store: InvestigationStore,
    provider: Provider,
    recording: Recording | None = None,
    budget: Budget = DRAFT_BUDGET,
) -> Drafted:
    """One bounded conversation per accepted entry. Repeating the run reuses stored answers and the same ledger of spend."""
    selection = select(profile, queue)
    run_id = run_id_of(profile, selection.accepted, budget)
    targets = [RepoTarget(e.repository.id, e.repository.slug, e.sha) for e in selection.accepted]
    snapshot = collect(source, targets, [], Limits())
    ledger: dict[str, Any] = {}
    rows: list[dict[str, Any]] = []
    used: set[str] = set()
    for entry in selection.accepted:
        repo = entry.repository
        row: dict[str, Any] = {"key": entry.key, "sha": entry.sha, "observations": []}
        rows.append(row)
        reader = PinnedReader(snapshot, source, [repo.id])
        paths = reader.listing(repo.id, "")
        if reader.sha(repo.id) is None or isinstance(paths, Missing):
            detail = paths.detail if isinstance(paths, Missing) else "no pinned revision"
            row.update(status="no_draft", cause=ICause.EVIDENCE_MISSING, detail=detail)
            continue
        if store.reserve_slot(run_id, entry.key) == "denied":
            row.update(status="no_draft", cause=ICause.BUDGET, detail="too many repositories for one run")
            continue
        opening = opening_message(
            repo.id, entry.sha, profile.questions[entry.criterion],
            [p for p in paths if stage_of(repo, p) == 1], [p for p in paths if stage_of(repo, p) == 2],
            budget.max_list_entries,
        )  # fmt: skip
        investigator = Investigator(provider, store, reader, run_id, budget, recording)
        exchange = investigator.converse(entry.key, SYSTEM_PROMPT, opening, parse_draft_reply, [])
        used.update(exchange.keys)
        row["observations"] = _observation_rows(exchange.observations)
        if exchange.cause is not None:
            row.update(status="no_draft", cause=exchange.cause, detail=exchange.reason)
            continue
        record, info = decide_draft(entry, exchange.answer, check_quotes(exchange.answer.quotes, reader), source)
        row.update(info)
        if record is not None:
            ledger[entry.key] = record
    usage = store.usage(run_id)
    quotes = [q for r in rows for q in r.get("quotes", ())]
    report = {
        "run_id": run_id,
        "inputs": {"profile": profile.digest, "model": MODEL, "prompt": DRAFT_PROMPT_VERSION},
        "counts": {
            "queue_entries": len(queue),
            "accepted": len(selection.accepted),
            "drafted": len(ledger),
            "no_draft": sum(r["status"] == "no_draft" for r in rows),
            "candidate_defects": sum(r["status"] == "candidate_defect" for r in rows),
            "ci_unavailable": sum(r.get("ci", {}).get("status") == "unavailable" for r in rows),
            "already_reviewed": len(selection.already_reviewed),
            "rejected": len(selection.rejected),
            "quotes_verified": sum(q["status"] == "verified" for q in quotes),
            "quotes_unverified": sum(q["status"] != "verified" for q in quotes),
        },
        "reviews": rows,
        "already_reviewed": selection.already_reviewed,
        "rejected": selection.rejected,
        "not_in_queue": sorted(
            set(profile.repositories)
            - {k.rpartition(":")[0] for k in queue if k.rpartition(":")[2] in profile.questions}
        ),
        "usage": usage,
        "cost_usd_estimate": usage["cost_micro_usd"] / 1_000_000,
    }
    return Drafted(ledger, report, used)
