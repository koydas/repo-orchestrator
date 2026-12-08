"""P9: nested JSON compatibility against a declared, versioned contract (#23, opt-in ``declarations/compat`` profile).

P2 compares ``schema_version`` and the top-level key set. P9 compares, at the selected revisions, three things a matching
key set cannot prove, each against the declared contract (required nested paths, types, nullability, accepted values):

* ``shape:producer``: every required contract path is emitted by the producer's document literal (nested objects and the
  items of ``.map`` callbacks). An extra emitted path is additive and compatible. Value *types* and *values* the producer
  emits at run time are not inferred from its code: that is the consumer-owned executable check's job.
* ``shape:consumer``: every path the consumer's validator checks is guaranteed by the contract, with the same type, and is
  not rejected when the contract allows it to be absent or null. A consumer that checks less than the contract is compatible.
* ``shape:enums``: for every enumerated contract path, the consumer accepts at least the contract's values.

The contract is a declaration reviewed like any other (ADR-0002); P9 never derives it from either side.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .. import extract
from ..collector.snapshot import ArtifactRequest
from ..declarations import Declarations
from ..graph import Graph
from ..models import Cause, Comparison, ConfigError, Evidence, FixSite, Impact, Intent, Outcome, Relationship, ScopeKind
from .base import CannotEvaluate, EvalContext, Policy, PolicyMeta, Scope

META = PolicyMeta(
    id="P9",
    version="1.0.0",
    title="Nested JSON contract: producer emits and consumer accepts the declared shape",
    aspect="json_shape",
    scope=Scope(ScopeKind.RELATIONSHIP_TYPE, ("runtime_contract",)),
    impact=Impact.BREAKS,
    intent=Intent.UNDETERMINED,
)

TYPES = ("string", "number", "boolean", "object", "array")
HELPER_TYPES = (*TYPES, "enum")
_PATH = re.compile(r"[A-Za-z_][\w]*(?:\[\])?(?:\.[A-Za-z_][\w]*(?:\[\])?)*")


@dataclass(frozen=True)
class Field:
    path: str
    type: str
    required: bool
    nullable: bool
    enum: tuple[str, ...] | None


@dataclass(frozen=True)
class Contract:
    document: str
    contract_version: int
    schema_version: int
    producer_repo: str
    producer_path: str
    producer_after: str
    producer_literal: str
    opaque: tuple[
        str, ...
    ]  # producer subtrees built outside the declared file: present, contents not statically checked
    consumer_repo: str
    consumer_path: str
    consumer_entry: str
    consumer_root: str
    helpers: dict[str, str]
    nullable_helper: str
    fields: dict[str, Field]


def _parent(path: str) -> str | None:
    if path.endswith("[]"):
        return path[:-2]
    return path.rsplit(".", 1)[0] if "." in path else None


def _field(raw: object, where: str) -> Field:
    if not isinstance(raw, dict) or set(raw) - {"path", "type", "required", "nullable", "enum"}:
        raise ConfigError(f"{where}: a field is a mapping of path, type, required, nullable, enum")
    path, typ = raw.get("path"), raw.get("type")
    if not isinstance(path, str) or not _PATH.fullmatch(path):
        raise ConfigError(f"{where}: path must look like a.b[].c")
    enum = raw.get("enum")
    if typ not in TYPES and not (typ == "enum" and isinstance(enum, list)):
        raise ConfigError(f"{where}.{path}: type must be one of {', '.join(TYPES)} or enum (with an enum list)")
    if enum is not None and (
        typ != "enum" or not enum or not all(isinstance(v, str) for v in enum) or len(set(enum)) != len(enum)
    ):
        raise ConfigError(f"{where}.{path}: enum must be a non-empty list of unique strings, with type enum")
    required, nullable = raw.get("required", True), raw.get("nullable", False)
    if not isinstance(required, bool) or not isinstance(nullable, bool):
        raise ConfigError(f"{where}.{path}: required and nullable are booleans")
    return Field(path, str(typ), required, nullable, tuple(enum) if enum else None)


def _locator(raw: object, where: str, repos: set[str], keys: set[str]) -> dict[str, str]:
    if not isinstance(raw, dict) or not keys <= set(raw) or raw.get("repo") not in repos:
        raise ConfigError(f"{where}: needs {sorted(keys)} with repo one of the relationship's endpoints")
    return {k: str(v) for k, v in raw.items() if not isinstance(v, (dict, list))}


def prepare(decl: Declarations, graph: Graph) -> dict[str, Contract]:
    out: dict[str, Contract] = {}
    for rel in graph.trusted():
        if not applies(rel):
            continue
        where = f"{rel.id}.contract.json_shape"
        raw = rel.contract["json_shape"]
        if not isinstance(raw, dict):
            raise ConfigError(f"{where}: must be a mapping")
        repos = {rel.source, rel.target}
        prod = _locator(raw.get("producer"), f"{where}.producer", repos, {"repo", "path", "after", "literal"})
        cons = _locator(raw.get("consumer"), f"{where}.consumer", repos, {"repo", "path", "entry", "root"})
        if prod["repo"] == cons["repo"]:
            raise ConfigError(f"{where}: producer and consumer must be the two endpoints")
        helpers = (raw.get("consumer") or {}).get("helpers")
        if not isinstance(helpers, dict) or not helpers or not all(v in HELPER_TYPES for v in helpers.values()):
            raise ConfigError(f"{where}.consumer.helpers: map each validator helper to one of {HELPER_TYPES}")
        fields: dict[str, Field] = {}
        for i, item in enumerate(raw.get("fields") or []):
            f = _field(item, f"{where}.fields[{i}]")
            if f.path in fields:
                raise ConfigError(f"{where}: duplicate field {f.path}")
            fields[f.path] = f
        if not fields:
            raise ConfigError(f"{where}: fields must not be empty")
        for f in fields.values():
            parent = _parent(f.path)
            if parent is not None and parent not in fields:
                raise ConfigError(f"{where}: {f.path} has no declared parent {parent}")
            if parent is not None and fields[parent].type != ("array" if f.path.endswith("[]") else "object"):
                raise ConfigError(
                    f"{where}: the parent of {f.path} must be an {'array' if f.path.endswith('[]') else 'object'}"
                )
        opaque = raw.get("producer_opaque") or []
        if not isinstance(opaque, list) or not all(isinstance(p, str) and p in fields for p in opaque):
            raise ConfigError(f"{where}.producer_opaque: must list declared field paths")
        versions = (raw.get("contract_version"), raw.get("schema_version"))
        if not all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in versions):
            raise ConfigError(f"{where}: contract_version and schema_version must be positive integers")
        if not decl.policy_params.get(META.id, {}).get("authority"):
            raise ConfigError(f"{rel.id}: P9 requires an authority")
        out[rel.id] = Contract(
            str(raw.get("document", "")),
            int(raw["contract_version"]),
            int(raw["schema_version"]),
            prod["repo"],
            prod["path"],
            prod["after"],
            prod["literal"],
            tuple(opaque),
            cons["repo"],
            cons["path"],
            cons["entry"],
            cons["root"],
            {str(k): str(v) for k, v in helpers.items()},
            str((raw.get("consumer") or {}).get("nullable", "nullable")),
            fields,
        )
    return out


def applies(rel: Relationship) -> bool:
    return "json_shape" in rel.contract


def requests(cfg: dict[str, Contract], rel: Relationship) -> Sequence[ArtifactRequest]:
    c = cfg[rel.id]
    return [ArtifactRequest(c.producer_repo, c.producer_path), ArtifactRequest(c.consumer_repo, c.consumer_path)]


def _under(path: str, roots: Sequence[str]) -> bool:
    return any(path == r or path.startswith(f"{r}.") or path.startswith(f"{r}[]") for r in roots)


def _detail(c: Contract, **kw: Any) -> dict[str, Any]:
    return {"document": c.document, "contract_version": c.contract_version, "schema_version": c.schema_version, **kw}


def evaluate(cfg: dict[str, Contract], ctx: EvalContext, rel: Relationship) -> list[Outcome]:
    c = cfg[rel.id]
    prod_loc = f"{c.producer_repo}:{c.producer_path}#{c.document}"
    cons_loc = f"{c.consumer_repo}:{c.consumer_path}#{c.document}"
    out: list[Outcome] = []

    # -- producer: required paths are emitted ------------------------------------------------------------------
    try:
        art, text = ctx.text(c.producer_repo, c.producer_path)
        emitted = extract.js_object_paths(text, c.producer_after, c.producer_literal)
    except extract.ExtractionError as exc:
        out.append(
            ctx.cannot(rel, "shape:producer", CannotEvaluate(exc.cause, f"{c.producer_path}: {exc.detail}"), [prod_loc])
        )
    except CannotEvaluate as exc:
        out.append(ctx.cannot(rel, "shape:producer", exc, [prod_loc]))
    else:
        paths: dict[str, str] = emitted.value
        inside = [r for r in c.opaque if r in paths]
        checkable = [f for f in c.fields.values() if not _under(f.path, inside) or f.path in inside]
        required = sorted(f.path for f in checkable if f.required and _required_chain(c, f.path))
        absent = [p for p in required if p not in paths]
        # under an emitted expression whose shape is not visible (e.g. a helper's return value), absent is unknown
        hidden = [p for p in absent if _opaque_ancestor(p, paths) is not None]
        missing = [p for p in absent if p not in hidden]
        shape_errors = sorted(
            p for p in required if p in paths and paths[p] in ("object", "array") and c.fields[p].type != paths[p]
        )
        additive = sorted(p for p in paths if p not in c.fields and not _under(p, inside))
        ev = [ctx.text_ev("producer", art, emitted, f"{c.document} emitted paths")]
        if hidden and not missing and not shape_errors:
            listing = ", ".join(f"{p} (under {_opaque_ancestor(p, paths)})" for p in hidden)
            out.append(
                ctx.cannot(
                    rel, "shape:producer",
                    CannotEvaluate(Cause.UNSUPPORTED_SYNTAX, f"{c.producer_path}: required path(s) emitted by an expression whose shape is not visible: {listing}", tuple(ev)),
                    [prod_loc],
                )
            )  # fmt: skip
            return _consumer_side(cfg, ctx, rel, out)
        detail = _detail(
            c,
            missing=missing,
            shape_mismatch=shape_errors,
            additive=additive,
            not_statically_checked=sorted(
                f.path for f in c.fields.values() if _under(f.path, inside) and f.path not in inside
            ),
        )
        comparison = Comparison(
            "subset", required, sorted(paths), "not_subset" if missing or shape_errors else "subset", detail
        )
        if missing or shape_errors:
            reason = (
                f"{c.document}: the producer no longer emits {len(missing) + len(shape_errors)} required path(s) of contract v{c.contract_version}: "
                + ", ".join(missing + [f"{p} (as {paths[p]})" for p in shape_errors])
            )
            out.append(
                ctx.inconsistent(
                    rel, "shape:producer", reason, comparison, ev, [prod_loc, cons_loc], affected=[c.consumer_repo],
                    investigate=[prod_loc, cons_loc],
                    fix_sites=[FixSite(c.producer_repo, c.producer_path, "restore the path, or bump schema_version after the consumer accepts both")],
                    detail=detail,
                )
            )  # fmt: skip
        else:
            reason = (
                f"{c.document}: the producer emits all {len(required)} required path(s) of contract v{c.contract_version}"
                + (f"; {len(additive)} additive path(s)" if additive else "")
            )
            out.append(ctx.consistent(rel, "shape:producer", reason, comparison, ev, [prod_loc], detail=detail))

    return _consumer_side(cfg, ctx, rel, out)


def _opaque_ancestor(path: str, paths: dict[str, str]) -> str | None:
    parent = _parent(path)
    while parent is not None:
        if parent in paths:
            return parent if paths[parent] == "value" else None
        parent = _parent(parent)
    return None


def _consumer_side(cfg: dict[str, Contract], ctx: EvalContext, rel: Relationship, out: list[Outcome]) -> list[Outcome]:
    """What the consumer validates is guaranteed by the contract; its enums accept the contract's values."""
    c = cfg[rel.id]
    prod_loc = f"{c.producer_repo}:{c.producer_path}#{c.document}"
    cons_loc = f"{c.consumer_repo}:{c.consumer_path}#{c.document}"
    try:
        art, text = ctx.text(c.consumer_repo, c.consumer_path)
        validated = extract.js_validated_paths(text, c.consumer_entry, c.consumer_root, c.helpers, c.nullable_helper)
    except extract.ExtractionError as exc:
        cannot = CannotEvaluate(exc.cause, f"{c.consumer_path}: {exc.detail}")
        out += [ctx.cannot(rel, s, cannot, [cons_loc]) for s in ("shape:consumer", "shape:enums")]
        return out
    except CannotEvaluate as exc:
        out += [ctx.cannot(rel, s, exc, [cons_loc]) for s in ("shape:consumer", "shape:enums")]
        return out
    out.append(_consumer(ctx, rel, c, art, validated, cons_loc, prod_loc))
    out.append(_enums(ctx, rel, c, art, validated, cons_loc, prod_loc))
    return out


def _required_chain(c: Contract, path: str) -> bool:
    """A path the producer must emit: required, and every ancestor required and not nullable (a null parent emits nothing)."""
    parent = _parent(path)
    while parent is not None:
        f = c.fields[parent]
        if not f.required or f.nullable:
            return False
        parent = _parent(parent)
    return True


def _undetermined(
    ctx: EvalContext,
    rel: Relationship,
    subject: str,
    c: Contract,
    why: Sequence[str],
    ev: Sequence[Evidence],
    loc: list[str],
) -> Outcome:
    """Several checks of one path whose control flow is not visible: insufficient evidence, never a pass."""
    detail = f"{c.consumer_path}: " + "; ".join(why) + " (whether these checks run in sequence is not visible)"
    return ctx.cannot(rel, subject, CannotEvaluate(Cause.UNSUPPORTED_SYNTAX, detail, tuple(ev)), loc)


def _evidence(ctx: EvalContext, art: Any, rows: Sequence[extract.Validated], locator: str) -> list[Evidence]:
    return [
        ctx.text_ev(
            "consumer", art, extract.Extracted(r.path, r.quote, r.line, r.line, "js_validated_paths@1"), locator
        )
        for r in rows
    ]


def _consumer(
    ctx: EvalContext,
    rel: Relationship,
    c: Contract,
    art: Any,
    validated: dict[str, list[extract.Validated]],
    cons_loc: str,
    prod_loc: str,
) -> Outcome:
    # A path validated more than once: the extractor does not see whether the checks run in sequence (each must pass) or
    # in exclusive branches. A restriction every check applies is a break; one only some checks apply is undetermined.
    problems: list[str] = []
    uncertain: list[str] = []
    for path, rows in validated.items():
        f = c.fields.get(path)
        if f is None:
            problems.append(f"{path}: validated but not in the contract")
            continue
        want = "enum" if f.type == "enum" else f.type
        if wrong := sorted({r.type for r in rows if r.type != want and not (r.type == "string" and want == "enum")}):
            problems.append(f"{path}: validated as {'/'.join(wrong)}, contract says {f.type}")
        if not f.required or f.nullable:
            allowed = "absence" if not f.required else "null"
            rejecting = sum(1 for r in rows if not r.nullable)
            if rejecting == len(rows):
                problems.append(f"{path}: rejects {allowed}, which the contract allows")
            elif rejecting:
                uncertain.append(
                    f"{path}: {rejecting} of {len(rows)} checks reject {allowed}, which the contract allows"
                )
    detail = _detail(
        c,
        violations=problems,
        validated=sorted(validated),
        not_validated=sorted(set(c.fields) - set(validated)),
    )
    comparison = Comparison(
        "subset", sorted(validated), sorted(c.fields), "not_subset" if problems else "subset", detail
    )
    ev = _evidence(ctx, art, [r for rows in validated.values() for r in rows], f"{c.document} validated paths")
    if problems:
        return ctx.inconsistent(
            rel, "shape:consumer", f"{c.document}: the consumer rejects exports contract v{c.contract_version} allows: " + "; ".join(problems),
            comparison, ev, [cons_loc, prod_loc], affected=[c.consumer_repo], investigate=[cons_loc, prod_loc],
            fix_sites=[FixSite(c.consumer_repo, c.consumer_path, "accept what the contract allows, or revise the contract with the producer")],
            detail=detail,
        )  # fmt: skip
    if uncertain:
        return _undetermined(ctx, rel, "shape:consumer", c, uncertain, ev, [cons_loc, prod_loc])
    return ctx.consistent(
        rel, "shape:consumer",
        f"{c.document}: the consumer validates {len(validated)} path(s), all guaranteed by contract v{c.contract_version}",
        comparison, ev, [cons_loc], detail=detail,
    )  # fmt: skip


def _enums(
    ctx: EvalContext,
    rel: Relationship,
    c: Contract,
    art: Any,
    validated: dict[str, list[extract.Validated]],
    cons_loc: str,
    prod_loc: str,
) -> Outcome:
    # Every enum check of a path counts (same control-flow caveat as ``_consumer``): a contract value no check accepts is a
    # break; one that only some checks reject is undetermined; a value every check accepts is accepted.
    narrowed: dict[str, list[str]] = {}
    uncertain: dict[str, list[str]] = {}
    widened: dict[str, list[str]] = {}
    rows: list[extract.Validated] = []
    for f in c.fields.values():
        if f.enum is None:
            continue
        found = [r for r in validated.get(f.path, []) if r.enum is not None]
        if not found:
            continue  # validated as a plain string, or not validated: every contract value is accepted
        sets = [set(r.enum or ()) for r in found]
        rows += found
        everywhere, somewhere = set.intersection(*sets), set.union(*sets)
        if missing := sorted(set(f.enum) - somewhere):
            narrowed[f.path] = missing
        if partly := sorted((set(f.enum) & somewhere) - everywhere):
            uncertain[f.path] = partly
        if extra := sorted(everywhere - set(f.enum)):
            widened[f.path] = extra
    detail = _detail(
        c, rejected_contract_values=narrowed, rejected_by_some_checks=uncertain, accepted_beyond_contract=widened
    )
    enum_paths = sorted(f.path for f in c.fields.values() if f.enum)
    comparison = Comparison(
        "superset", enum_paths, sorted(narrowed), "not_superset" if narrowed else "superset", detail
    )
    ev = _evidence(ctx, art, rows, f"{c.document} accepted values")
    if narrowed:
        listing = "; ".join(f"{p}: {', '.join(v)}" for p, v in sorted(narrowed.items()))
        return ctx.inconsistent(
            rel, "shape:enums", f"{c.document}: the consumer rejects values contract v{c.contract_version} allows ({listing})",
            comparison, ev, [cons_loc, prod_loc], affected=[c.consumer_repo], investigate=[cons_loc, prod_loc],
            fix_sites=[FixSite(c.consumer_repo, c.consumer_path, "accept every contract value")], detail=detail,
        )  # fmt: skip
    if uncertain:
        listing = "; ".join(f"{p}: {', '.join(v)} rejected by some of its checks" for p, v in sorted(uncertain.items()))
        return _undetermined(ctx, rel, "shape:enums", c, [listing], ev, [cons_loc, prod_loc])
    return ctx.consistent(
        rel, "shape:enums",
        f"{c.document}: the consumer accepts every value of the {len(enum_paths)} enumerated path(s) of contract v{c.contract_version}",
        comparison, ev, [cons_loc], detail=detail,
    )  # fmt: skip


POLICY = Policy(META, prepare, applies, requests, evaluate)
