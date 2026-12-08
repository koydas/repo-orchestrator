"""Consumer-owned executable compatibility evidence (#23): the attestation handoff.

A consumer runs its own compatibility tests (its code, its checkout, its machine or CI) against a candidate producer
revision and records the result in an *attestation*: which declared check ran, at which two commits, with what result,
and the SHA-256 of its log. Repo Orchestrator only reads that JSON (and the log, to check the hash): it never runs, imports
or fetches the tests, and never asks anyone to run them. An attestation is matched to the analysed revisions of a pull
request and reported next to the static deltas, separately; it never changes the gate or the exit code.

Format and recipes: docs/m2/contract-compatibility.md. Decision: ADR-0019 (Proposed).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from .engine import Engine
from .models import ConfigError

SCHEMA = "repo-orchestrator/compat-attestation"
SCHEMA_VERSION = 1
MAX_ATTESTATION_BYTES = 64 * 1024
MAX_LOG_BYTES = 8 * 1024 * 1024
RESULTS = ("pass", "fail", "error")
RULE = (
    "Executable verification is evidence from the consumer's own tests, run outside Repo Orchestrator and attested with "
    "the two commits it ran at. It is matched to the analysed revisions and reported separately from the static deltas; "
    "it never changes the gate or the exit code. A mandatory executable gate needs a separate owner decision."
)
_SHA = re.compile(r"[0-9a-f]{40}")
_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


@dataclass(frozen=True)
class DeclaredCheck:
    relationship_id: str
    id: str
    owner: str  # the repository whose tests run: the consumer endpoint
    producer: str
    description: str


@dataclass(frozen=True)
class Attestation:
    """One attestation as offered: its bytes' digest, and either the validated content or why it was rejected."""

    name: str
    sha256: str
    content: Mapping[str, Any] | None
    rejected: str | None = None
    log_verified: bool = False
    detail: dict[str, Any] = field(default_factory=dict)


def declared_checks(engine: Engine) -> dict[tuple[str, str], DeclaredCheck]:
    """The ``executable_checks`` blocks of the selected profile; a malformed block is a configuration error."""
    out: dict[tuple[str, str], DeclaredCheck] = {}
    for rel in engine.graph.trusted():
        raw = rel.contract.get("executable_checks")
        if raw is None:
            continue
        where = f"{rel.id}.contract.executable_checks"
        if not isinstance(raw, list) or not raw:
            raise ConfigError(f"{where}: must be a non-empty list")
        for i, item in enumerate(raw):
            if not isinstance(item, dict) or set(item) != {"id", "owner", "description"}:
                raise ConfigError(f"{where}[{i}]: a check is a mapping of id, owner, description")
            cid, owner = item["id"], item["owner"]
            if not isinstance(cid, str) or not _ID.fullmatch(cid) or (rel.id, cid) in out:
                raise ConfigError(f"{where}[{i}]: id must be a unique lowercase identifier")
            if owner not in (rel.source, rel.target):
                raise ConfigError(f"{where}[{i}]: owner must be an endpoint of {rel.id}")
            producer = rel.source if owner == rel.target else rel.target
            out[(rel.id, cid)] = DeclaredCheck(rel.id, cid, owner, producer, str(item["description"]))
    return out


def _reject(name: str, digest: str, why: str, content: Mapping[str, Any] | None = None) -> Attestation:
    return Attestation(name, digest, content, rejected=why)


def _str(raw: Mapping[str, Any], key: str, limit: int) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{key} must be a non-empty string of at most {limit} characters")
    return value


def parse_attestation(
    name: str, data: bytes, checks: Mapping[tuple[str, str], DeclaredCheck], log_bytes: bytes | None
) -> Attestation:
    """Validate one attestation. Pure: ``log_bytes`` is the content of the log it names (None if absent or unreadable)."""
    digest = hashlib.sha256(data).hexdigest()
    if len(data) > MAX_ATTESTATION_BYTES:
        return _reject(name, digest, f"larger than {MAX_ATTESTATION_BYTES} bytes")
    try:
        raw = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _reject(name, digest, "not UTF-8 JSON")
    if not isinstance(raw, dict):
        return _reject(name, digest, "not a JSON object")
    if raw.get("schema") != SCHEMA or raw.get("schema_version") != SCHEMA_VERSION:
        return _reject(name, digest, f"schema must be {SCHEMA} version {SCHEMA_VERSION}")
    allowed = {"schema", "schema_version", "relationship", "check", "revisions", "clean", "result", "command", "ran_at",
               "counts", "environment", "log", "url"}  # fmt: skip
    if unknown := sorted(set(raw) - allowed):
        return _reject(name, digest, f"unknown field(s): {', '.join(unknown)}")
    try:
        check = checks.get((str(raw.get("relationship")), str(raw.get("check"))))
        if check is None:
            raise ValueError("relationship/check is not an executable check declared by the selected profile")
        revisions = raw.get("revisions")
        if not isinstance(revisions, dict) or set(revisions) != {check.owner, check.producer}:
            raise ValueError(f"revisions must name exactly {check.producer} and {check.owner}")
        if not all(isinstance(s, str) and _SHA.fullmatch(s) for s in revisions.values()):
            raise ValueError("revisions must be 40-hex commit SHAs")
        if raw.get("clean") is not True:
            raise ValueError("clean must be true: a test of a modified checkout is not evidence about a commit")
        if raw.get("result") not in RESULTS:
            raise ValueError(f"result must be one of {', '.join(RESULTS)}")
        _str(raw, "command", 500)
        if not _TIME.fullmatch(_str(raw, "ran_at", 20)):
            raise ValueError("ran_at must be YYYY-MM-DDTHH:MM:SSZ")
        counts = raw.get("counts")
        if counts is not None and (
            not isinstance(counts, dict)
            or set(counts) - {"tests", "passed", "failed"}
            or not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in counts.values())
        ):
            raise ValueError("counts is a mapping of tests, passed, failed to non-negative integers")
        environment = raw.get("environment")
        if environment is not None and (
            not isinstance(environment, dict)
            or len(environment) > 10
            or not all(isinstance(k, str) and isinstance(v, str) and len(v) <= 100 for k, v in environment.items())
        ):
            raise ValueError("environment is at most 10 string values")
        url = raw.get("url")
        if url is not None and (not isinstance(url, str) or not url.startswith("https://") or len(url) > 500):
            raise ValueError("url must be an https link")
        log = raw.get("log")
        if log is not None:
            if not isinstance(log, dict) or set(log) != {"path", "sha256"}:
                raise ValueError("log is a mapping of path and sha256")
            if not isinstance(log["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", log["sha256"]):
                raise ValueError("log.sha256 must be 64 lowercase hex characters")
            if not _safe_relative(log["path"]):
                raise ValueError("log.path must be a relative path below the attestation's directory")
    except ValueError as exc:
        return _reject(name, digest, str(exc), raw)
    verified = False
    detail: dict[str, Any] = {}
    if log is not None:
        if log_bytes is None:
            detail["log"] = "not provided: the result is attested, not verified against its log"
        elif hashlib.sha256(log_bytes).hexdigest() != log["sha256"]:
            return _reject(name, digest, "log sha256 does not match the log", raw)
        else:
            verified = True
    return Attestation(name, digest, raw, log_verified=verified, detail=detail)


def _safe_relative(path: object) -> bool:
    if not isinstance(path, str) or not path or "\\" in path or len(path) > 200:
        return False
    p = PurePosixPath(path)
    return not p.is_absolute() and ".." not in p.parts


def load_attestation(path: Path, checks: Mapping[tuple[str, str], DeclaredCheck]) -> Attestation:
    """Read an attestation file (and the log it names, next to it). A missing attestation file is a configuration error;
    anything wrong inside it is a rejection reported in the analysis."""
    try:
        with path.open("rb") as fh:
            data = fh.read(MAX_ATTESTATION_BYTES + 1)
    except OSError as exc:
        raise ConfigError(f"--attestation {path}: {exc.strerror or exc}") from exc
    log_bytes = None
    try:
        raw = json.loads(data.decode("utf-8"))
        rel = raw["log"]["path"] if isinstance(raw, dict) and isinstance(raw.get("log"), dict) else None
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError):
        rel = None
    if _safe_relative(rel):
        target = path.parent / str(rel)
        try:
            if target.resolve().is_relative_to(path.parent.resolve()) and target.is_file():
                with target.open("rb") as fh:
                    log_bytes = fh.read(MAX_LOG_BYTES + 1)
                if len(log_bytes) > MAX_LOG_BYTES:
                    log_bytes = None
        except OSError:
            log_bytes = None
    return parse_attestation(path.name, data, checks, log_bytes)


def executable_section(
    attestations: Sequence[Attestation],
    checks: Mapping[tuple[str, str], DeclaredCheck],
    touched: frozenset[str] | set[str],
    head: Mapping[str, str | None],
    base: Mapping[str, str | None],
) -> dict[str, Any]:
    """The report section: every attestation with its match against the analysed revisions, and per touched relationship
    with a declared check, the executable result at the head pair (``not_provided`` when no attestation matches it)."""
    rows = []
    at_head: dict[tuple[str, str], set[str]] = {}
    for a in sorted(attestations, key=lambda x: (x.name, x.sha256)):
        row: dict[str, Any] = {"name": a.name, "sha256": a.sha256, "log_verified": a.log_verified, **a.detail}
        if a.rejected is not None or a.content is None:
            rows.append({**row, "match": "rejected", "reason": a.rejected})
            continue
        c = a.content
        rid, cid = str(c["relationship"]), str(c["check"])
        revisions = dict(c["revisions"])
        if all(head.get(r) == s for r, s in revisions.items()):
            match = "head"
            at_head.setdefault((rid, cid), set()).add(str(c["result"]))
        elif all(base.get(r) == s for r, s in revisions.items()):
            match = "base"
        else:
            match = "stale"
        rows.append({
            **row, "match": match, "relationship_id": rid, "check": cid, "result": c["result"],
            "revisions": dict(sorted(revisions.items())), "command": c["command"], "ran_at": c["ran_at"],
            "counts": c.get("counts"), "environment": c.get("environment"), "url": c.get("url"),
            "relationship_touched": rid in touched,
        })  # fmt: skip
    relationships = []
    for (rid, cid), check in sorted(checks.items()):
        if rid not in touched:
            continue
        results = at_head.get((rid, cid), set())
        status = "not_provided" if not results else (results.pop() if len(results) == 1 else "conflicting")
        relationships.append({
            "relationship_id": rid, "check": cid, "owner": check.owner, "producer": check.producer,
            "head_revisions": {check.producer: head.get(check.producer), check.owner: head.get(check.owner)},
            "executable": status,
        })  # fmt: skip
    return {"rule": RULE, "attestations": rows, "relationships": relationships}
