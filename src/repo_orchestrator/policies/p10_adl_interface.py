"""P10: the observable ADL interface Harness Bench consumes, against declared expectations (#23, ``declarations/compat``).

P8 checks that each name the bench adapter binds is a direct export. A name is not a contract: P10 compares what the
consumer's call sites need, *declared* with their evidence (bench call sites at a pinned revision), with the shape of the
provider's export at the compared revision:

* kind: ``function``, ``class`` or ``object`` (a frozen or plain object literal, with the members the consumer reads);
* result use: a consumer that uses the result synchronously (``sync``) breaks on an ``async`` provider; ``awaited`` accepts both;
* arguments: each positional argument the consumer passes is declared by the provider (else it is silently ignored), every
  further provider parameter has a default, and an object argument's declared keys are destructured by the provider
  (a provider that takes the object as one identifier hides what it reads: undetermined, never a pass).

Every name the adapter binds must have a declared expectation: compatibility is never inferred from a name alone.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from .. import extract
from ..collector.snapshot import ArtifactRequest
from ..declarations import Declarations
from ..graph import Graph
from ..models import Cause, Comparison, ConfigError, FixSite, Impact, Intent, Outcome, Relationship, ScopeKind
from .base import CannotEvaluate, EvalContext, Policy, PolicyMeta, Scope

META = PolicyMeta(
    id="P10",
    version="1.0.0",
    title="ADL interface used by Harness Bench matches the declared call expectations",
    aspect="adl_interface",
    scope=Scope(ScopeKind.RELATIONSHIP, ("R12",)),
    impact=Impact.BREAKS,
    intent=Intent.UNDETERMINED,
)

KINDS = ("function", "class", "object")
RESULTS = ("sync", "awaited", "none")


@dataclass(frozen=True)
class Arg:
    keys: tuple[str, ...] | None  # None: any value; a tuple: an object literal with these keys


@dataclass(frozen=True)
class Expectation:
    module: str
    name: str
    kind: str
    result: str
    args: tuple[Arg, ...]
    members: tuple[str, ...]
    evidence: str


@dataclass(frozen=True)
class Contract:
    adapter: str
    contract_version: int
    consumer_revision: str
    expectations: dict[str, tuple[Expectation, ...]]  # module → its expectations


def _names(raw: object, where: str) -> tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(k, str) and re.fullmatch(r"[A-Za-z_$][\w$]*", k) for k in raw):
        raise ConfigError(f"{where}: must be a list of identifiers")
    if len(set(raw)) != len(raw):
        raise ConfigError(f"{where}: duplicate names")
    return tuple(raw)


def _expectation(raw: object, where: str) -> Expectation:
    allowed = {"module", "name", "kind", "result", "args", "members", "evidence"}
    if not isinstance(raw, dict) or set(raw) - allowed:
        raise ConfigError(f"{where}: an expectation is a mapping of {sorted(allowed)}")
    module, name, kind = raw.get("module"), raw.get("name"), raw.get("kind")
    if not isinstance(module, str) or not re.fullmatch(r"[A-Za-z0-9_]+\.mjs", module):
        raise ConfigError(f"{where}: module must be a scripts/lib file name")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_$][\w$]*", name) or kind not in KINDS:
        raise ConfigError(f"{where}: name must be an identifier and kind one of {KINDS}")
    result = raw.get("result", "none")
    if result not in RESULTS or (kind != "function" and result != "none"):
        raise ConfigError(f"{where}.{name}: result is one of {RESULTS}, and only for a function")
    args = []
    for i, a in enumerate(raw.get("args") or []):
        if not isinstance(a, dict) or set(a) - {"keys"}:
            raise ConfigError(f"{where}.{name}.args[{i}]: an argument is {{}} or {{keys: [...]}}")
        args.append(Arg(_names(a["keys"], f"{where}.{name}.args[{i}].keys") if "keys" in a else None))
    if args and kind != "function":
        raise ConfigError(f"{where}.{name}: only a function takes arguments")
    members = _names(raw.get("members") or [], f"{where}.{name}.members")
    if members and kind != "object":
        raise ConfigError(f"{where}.{name}: only an object has members")
    evidence = raw.get("evidence")
    if not isinstance(evidence, str) or not evidence.strip():
        raise ConfigError(f"{where}.{name}: evidence (consumer call sites) is required")
    return Expectation(module, name, str(kind), str(result), tuple(args), members, evidence)


def prepare(decl: Declarations, graph: Graph) -> dict[str, Contract]:
    out: dict[str, Contract] = {}
    for rel in graph.trusted():
        if not applies(rel):
            continue
        where = f"{rel.id}.contract.adl_interface"
        raw = rel.contract["adl_interface"]
        exports = rel.contract.get("adl_exports")
        if not isinstance(raw, dict) or not isinstance(exports, dict):
            raise ConfigError(f"{where}: needs the relationship's adl_exports block (P8) and a mapping")
        version, revision = raw.get("contract_version"), raw.get("consumer_revision")
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise ConfigError(f"{where}: contract_version must be a positive integer")
        if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ConfigError(f"{where}: consumer_revision must be the 40-hex commit the expectations were read at")
        by_module: dict[str, list[Expectation]] = {m: [] for m in exports.get("modules") or []}
        seen: set[tuple[str, str]] = set()
        for i, item in enumerate(raw.get("exports") or []):
            e = _expectation(item, f"{where}.exports[{i}]")
            if e.module not in by_module:
                raise ConfigError(f"{where}: {e.module} is not a declared adl_exports module")
            if (e.module, e.name) in seen:
                raise ConfigError(f"{where}: duplicate expectation {e.module}:{e.name}")
            seen.add((e.module, e.name))
            by_module[e.module].append(e)
        if not seen:
            raise ConfigError(f"{where}: exports must not be empty")
        if not decl.policy_params.get(META.id, {}).get("authority"):
            raise ConfigError(f"{rel.id}: P10 requires an authority")
        out[rel.id] = Contract(
            str(exports.get("adapter")), version, revision, {m: tuple(v) for m, v in by_module.items()}
        )
    return out


def applies(rel: Relationship) -> bool:
    return rel.id == "R12" and "adl_interface" in rel.contract


def requests(cfg: dict[str, Contract], rel: Relationship) -> Sequence[ArtifactRequest]:
    c = cfg[rel.id]
    return [
        ArtifactRequest(rel.target, c.adapter),
        *(ArtifactRequest(rel.source, f"scripts/lib/{m}") for m in c.expectations),
    ]


def _check(e: Expectation, sig: extract.Signature) -> tuple[list[str], list[str]]:
    """(breaking differences, undecidable points) of one export against its expectation."""
    breaks: list[str] = []
    unknown: list[str] = []
    if sig.kind == "unknown":
        return [], [f"{e.name}: its initializer is not a function, class, object or literal; its kind is not visible"]
    if sig.kind != e.kind:
        return [f"{e.name}: is a {sig.kind}, the consumer uses a {e.kind}"], []
    if e.kind == "object":
        if missing := sorted(set(e.members) - set(sig.members)):
            breaks.append(f"{e.name}: lacks member(s) {', '.join(missing)}")
        return breaks, unknown
    if e.kind != "function":
        return breaks, unknown
    if e.result == "sync" and sig.is_async:
        breaks.append(f"{e.name}: is async, the consumer uses its result synchronously")
    positional = [p for p in sig.params if p.kind != "rest"]
    has_rest = any(p.kind == "rest" for p in sig.params)
    if len(e.args) > len(positional) and not has_rest:
        breaks.append(f"{e.name}: declares {len(positional)} parameter(s), the consumer passes {len(e.args)}")
    for i, p in enumerate(positional[len(e.args) :], start=len(e.args)):
        if not p.default:
            breaks.append(f"{e.name}: parameter {i + 1} has no default and the consumer does not pass it")
    for i, arg in enumerate(e.args):
        if arg.keys is None:
            continue
        if i >= len(positional):  # received through the rest parameter: the keys it reads are not visible
            unknown.append(
                f"{e.name}: argument {i + 1} is received through a rest parameter; the keys it reads are not visible"
            )
            continue
        p = positional[i]
        if p.kind != "object":
            unknown.append(f"{e.name}: parameter {i + 1} is not destructured; the keys it reads are not visible")
            continue
        declared = {k for k, _ in p.keys}
        if not p.rest and (ignored := sorted(set(arg.keys) - declared)):
            breaks.append(f"{e.name}: parameter {i + 1} no longer reads {', '.join(ignored)}")
        if required := sorted(k for k, has_default in p.keys if not has_default and k not in arg.keys):
            breaks.append(
                f"{e.name}: parameter {i + 1} requires {', '.join(required)}, which the consumer does not pass"
            )
    return breaks, unknown


def evaluate(cfg: dict[str, Contract], ctx: EvalContext, rel: Relationship) -> list[Outcome]:
    c = cfg[rel.id]
    consumer_loc = f"{rel.target}:{c.adapter}"
    _, text = ctx.text(rel.target, c.adapter)
    try:
        aliases, uses = extract.js_adl_adapter(text)
    except extract.ExtractionError as exc:
        return [ctx.cannot(rel, "*", CannotEvaluate(exc.cause, exc.detail), [consumer_loc])]
    bound = {str(aliases[a].value): {str(x.value) for x in uses[a]} for a in aliases}
    out = []
    for module, expectations in c.expectations.items():
        path = f"scripts/lib/{module}"
        subject = f"interface:{module}"
        locators = [consumer_loc, f"{rel.source}:{path}"]
        declared = {e.name for e in expectations}
        used = bound.get(module)
        if used is None or used != declared:
            why = "the adapter does not load it" if used is None else (
                f"adapter binds {sorted(used - declared)} without a declared expectation" if used - declared
                else f"declared expectations {sorted(declared - used)} are no longer bound by the adapter"
            )  # fmt: skip
            out.append(ctx.cannot(rel, subject, CannotEvaluate(Cause.LOCATOR_NO_MATCH, f"{module}: {why}"), locators))
            continue
        try:
            provider, source = ctx.text(rel.source, path)
            signatures = extract.js_export_signatures(source)
        except extract.ExtractionError as exc:
            out.append(ctx.cannot(rel, subject, CannotEvaluate(exc.cause, f"{path}: {exc.detail}"), locators))
            continue
        except CannotEvaluate as exc:
            out.append(ctx.cannot(rel, subject, exc, locators))
            continue
        breaks: list[str] = []
        unknown: list[str] = []
        evidence = []
        for e in expectations:
            found = signatures.get(e.name)
            if found is None:
                breaks.append(f"{e.name}: not a direct export")
                continue
            evidence.append(ctx.text_ev("provider", provider, found, e.name))
            b, u = _check(e, found.value)
            breaks += b
            unknown += u
        detail = {
            "contract_version": c.contract_version,
            "consumer_revision": c.consumer_revision,
            "breaking": breaks,
            "undetermined": unknown,
            "expectations": {e.name: e.evidence for e in expectations},
        }
        names = sorted(declared)
        if breaks:
            out.append(
                ctx.inconsistent(
                    rel, subject, f"{module}: {len(breaks)} incompatibility(ies) with the declared bench calls: " + "; ".join(breaks),
                    Comparison("compatible", names, names, "incompatible", detail), evidence, locators,
                    affected=[rel.target], investigate=locators,
                    fix_sites=[FixSite(rel.target, c.adapter, "adapt the bench calls or select a compatible ADL revision")],
                    detail=detail,
                )
            )  # fmt: skip
        elif unknown:
            out.append(
                ctx.cannot(
                    rel, subject,
                    CannotEvaluate(Cause.UNSUPPORTED_SYNTAX, f"{module}: " + "; ".join(unknown), tuple(evidence)),
                    locators,
                )
            )  # fmt: skip
        else:
            out.append(
                ctx.consistent(
                    rel, subject,
                    f"{module}: {len(names)} export(s) match the declared bench calls (kind, sync/async, arguments, members)",
                    Comparison("compatible", names, names, "compatible", detail), evidence, locators, detail=detail,
                )
            )  # fmt: skip
    return out


POLICY = Policy(META, prepare, applies, requests, evaluate)
