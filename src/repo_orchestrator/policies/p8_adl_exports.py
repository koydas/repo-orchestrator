"""P8: static named-export availability for the declared Harness Bench/ADL boundary."""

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
    id="P8",
    version="1.0.0",
    title="ADL direct named exports used by Harness Bench",
    aspect="adl_exports",
    scope=Scope(ScopeKind.RELATIONSHIP, ("R12",)),
    impact=Impact.BREAKS,
    intent=Intent.UNDETERMINED,
)


@dataclass(frozen=True)
class Contract:
    adapter: str
    modules: tuple[str, ...]


def prepare(decl: Declarations, graph: Graph) -> dict[str, Contract]:
    configs = {}
    for rel in graph.trusted():
        if not applies(rel):
            continue
        raw = rel.contract["adl_exports"]
        if not isinstance(raw, dict) or raw.get("adapter") != "src/adl.mjs":
            raise ConfigError(f"{rel.id}: adl_exports.adapter must be src/adl.mjs")
        modules = raw.get("modules")
        if (
            not isinstance(modules, list)
            or not modules
            or not all(isinstance(m, str) and re.fullmatch(r"[A-Za-z0-9_]+\.mjs", m) for m in modules)
            or len(set(modules)) != len(modules)
        ):
            raise ConfigError(f"{rel.id}: adl_exports.modules must be unique module filenames")
        if not decl.policy_params.get(META.id, {}).get("authority"):
            raise ConfigError(f"{rel.id}: P8 requires an authority")
        configs[rel.id] = Contract(raw["adapter"], tuple(modules))
    return configs


def applies(rel: Relationship) -> bool:
    return rel.id == "R12" and "adl_exports" in rel.contract


def requests(cfg: dict[str, Contract], rel: Relationship) -> Sequence[ArtifactRequest]:
    c = cfg[rel.id]
    return [
        ArtifactRequest(rel.target, c.adapter),
        *(ArtifactRequest(rel.source, f"scripts/lib/{m}") for m in c.modules),
    ]


def evaluate(cfg: dict[str, Contract], ctx: EvalContext, rel: Relationship) -> list[Outcome]:
    c = cfg[rel.id]
    consumer_loc = f"{rel.target}:{c.adapter}"
    adapter, text = ctx.text(rel.target, c.adapter)
    try:
        aliases, uses = extract.js_adl_adapter(text)
    except extract.ExtractionError as exc:
        return [ctx.cannot(rel, "*", CannotEvaluate(exc.cause, exc.detail), [consumer_loc])]
    if sorted(str(x.value) for x in aliases.values()) != sorted(c.modules):
        return [
            ctx.cannot(
                rel,
                "*",
                CannotEvaluate(
                    Cause.UNSUPPORTED_SYNTAX, "adapter module set differs from the declared collection plan"
                ),
                [consumer_loc],
            )
        ]
    out = []
    for alias, binding in aliases.items():
        module = str(binding.value)
        path = f"scripts/lib/{module}"
        locators = [consumer_loc, f"{rel.source}:{path}"]
        subject = f"exports:{module}"
        needed = sorted({str(x.value) for x in uses[alias]})
        consumer_ev = [ctx.text_ev("consumer", adapter, x, alias) for x in [binding, *uses[alias]]]
        try:
            provider, source = ctx.text(rel.source, path)
            available = extract.js_direct_exports(source)
        except (CannotEvaluate, extract.ExtractionError) as exc:
            out.append(ctx.cannot(rel, subject, CannotEvaluate(exc.cause, exc.detail, tuple(consumer_ev)), locators))
            continue
        missing = sorted(set(needed) - set(available))
        comparison = Comparison("subset", needed, sorted(available), "not_subset" if missing else "subset")
        evidence = consumer_ev + [ctx.text_ev("provider", provider, x, name) for name, x in available.items()]
        if missing:
            out.append(
                ctx.inconsistent(
                    rel,
                    subject,
                    f"{module} lacks required direct exports: {', '.join(missing)} at the compared revisions",
                    comparison,
                    evidence,
                    locators,
                    affected=[rel.target],
                    investigate=locators,
                    fix_sites=[
                        FixSite(rel.target, c.adapter, "review the adapter or select a compatible ADL revision")
                    ],
                    detail={"missing": missing},
                )
            )
        else:
            out.append(
                ctx.consistent(
                    rel,
                    subject,
                    f"{module} declares all {len(needed)} required direct exports",
                    comparison,
                    evidence,
                    locators,
                )
            )
    return out


POLICY = Policy(META, prepare, applies, requests, evaluate)
