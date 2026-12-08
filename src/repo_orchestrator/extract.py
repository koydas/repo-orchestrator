"""Narrow, deterministic extractors over *untrusted text* (docs/architecture.md → Security boundaries).

Nothing here executes, imports or evaluates analyzed content. Every extractor handles one documented format and
fails with an explicit :class:`ExtractionError` (a stable ``cause`` code) rather than guessing: a policy turns
that into ``cannot_evaluate``, never into a pass.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote

import yaml

from .models import Cause

EXTRACTOR_VERSION = "1"
MAX_QUOTE = 800
MAX_YAML_EXPANDED_NODES = 200_000


class ExtractionError(Exception):
    def __init__(self, cause: str, detail: str) -> None:
        super().__init__(f"{cause}: {detail}")
        self.cause = cause
        self.detail = detail


@dataclass(frozen=True)
class Extracted:
    value: Any
    quote: str
    line_start: int
    line_end: int
    extractor: str
    detail: dict[str, Any] = field(default_factory=dict)


def decode(data: bytes) -> str:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ExtractionError(Cause.PARSE_ERROR, f"not valid UTF-8 ({exc.reason})") from exc
    return text.removeprefix("﻿")


def _line_at(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _quote(text: str) -> str:
    return text[:MAX_QUOTE]


def _ext(name: str) -> str:
    return f"{name}@{EXTRACTOR_VERSION}"


# --------------------------------------------------------------------------------------------------
# JavaScript (read as text; never executed)
# --------------------------------------------------------------------------------------------------


def _skip_string(t: str, i: int) -> int:
    quote = t[i]
    i += 1
    while i < len(t):
        c = t[i]
        if c == "\\":
            i += 2
            continue
        if quote == "`" and c == "$" and t[i + 1 : i + 2] == "{":
            i = _skip_balanced(t, i + 1)
            continue
        if c == quote:
            return i + 1
        i += 1
    raise ExtractionError(Cause.PARSE_ERROR, "unterminated string literal")


_PAIRS = {"{": "}", "(": ")", "[": "]"}


def _skip_trivia(t: str, i: int) -> int | None:
    """If a comment starts at i, return the index after it."""
    if t.startswith("//", i):
        j = t.find("\n", i)
        return len(t) if j < 0 else j
    if t.startswith("/*", i):
        j = t.find("*/", i + 2)
        if j < 0:
            raise ExtractionError(Cause.PARSE_ERROR, "unterminated comment")
        return j + 2
    return None


def _skip_balanced(t: str, i: int) -> int:
    stack = [_PAIRS[t[i]]]
    i += 1
    while i < len(t) and stack:
        c = t[i]
        if c in "'\"`":
            i = _skip_string(t, i)
            continue
        if c == "/":
            nxt = _skip_trivia(t, i)
            if nxt is not None:
                i = nxt
                continue
        if c in _PAIRS:
            stack.append(_PAIRS[c])
        elif c in ")]}":
            if c != stack[-1]:
                raise ExtractionError(Cause.PARSE_ERROR, "mismatched brackets")
            stack.pop()
        i += 1
    if stack:
        raise ExtractionError(Cause.PARSE_ERROR, "unbalanced brackets")
    return i


def _top_level_entries(t: str, open_idx: int) -> tuple[list[str], int]:
    """Split the object literal opening at ``open_idx`` into its top-level entries; return them and the end index."""
    end = _skip_balanced(t, open_idx)
    entries: list[str] = []
    start = open_idx + 1
    i = start
    while i < end - 1:
        c = t[i]
        if c in "'\"`":
            i = _skip_string(t, i)
            continue
        if c == "/":
            nxt = _skip_trivia(t, i)
            if nxt is not None:
                i = nxt
                continue
        if c in _PAIRS:
            i = _skip_balanced(t, i)
            continue
        if c == ",":
            entries.append(t[start:i])
            start = i + 1
        i += 1
    entries.append(t[start : end - 1])
    return [e for e in entries if _strip_leading_comments(e).strip()], end


_LEADING_COMMENT = re.compile(r"^\s*(?://[^\n]*(?:\n|$)|/\*.*?\*/)", re.DOTALL)
_ENTRY_KEY = re.compile(
    r"""^(?:(?P<ident>[A-Za-z_$][\w$]*)|'(?P<sq>[^']*)'|"(?P<dq>[^"]*)")\s*(?::(?P<value>.*))?$""", re.DOTALL
)


def _strip_leading_comments(entry: str) -> str:
    while (m := _LEADING_COMMENT.match(entry)) is not None:
        entry = entry[m.end() :]
    return entry


def _entry_key_value(entry: str) -> tuple[str, str]:
    body = _strip_leading_comments(entry).strip()
    if body.startswith("..."):
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "spread in object literal")
    m = _ENTRY_KEY.match(body)
    if m is None:
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"unsupported object entry: {body[:40]!r}")
    key = m.group("ident") or m.group("sq") or m.group("dq") or ""
    value = m.group("value")
    return key, (value.strip() if value is not None else key)


def _literal(text: str, after: str, literal: str) -> tuple[int, int, str]:
    """Locate the object literal matched by ``literal`` after the single match of ``after``."""
    live = mask_comments(text)
    anchors = list(re.finditer(after, live, re.MULTILINE))
    if len(anchors) != 1:
        raise ExtractionError(
            Cause.LOCATOR_NO_MATCH if not anchors else Cause.LOCATOR_AMBIGUOUS,
            f"anchor {after!r} matched {len(anchors)} times",
        )
    m = re.compile(literal).search(live, anchors[0].end())
    if m is None or not text[: m.end()].endswith("{"):
        raise ExtractionError(Cause.LOCATOR_NO_MATCH, f"object literal {literal!r} not found after anchor")
    open_idx = m.end() - 1
    end = _skip_balanced(text, open_idx)
    return open_idx, end, text[open_idx:end]


def js_object_keys(text: str, after: str, literal: str) -> Extracted:
    open_idx, _, quote = _literal(text, after, literal)
    entries, end = _top_level_entries(text, open_idx)
    keys = tuple(_entry_key_value(e)[0] for e in entries)
    return Extracted(keys, _quote(quote), _line_at(text, open_idx), _line_at(text, end - 1), _ext("js_object_keys"))


def js_object_value(text: str, after: str, literal: str, key: str) -> Extracted:
    open_idx, _, quote = _literal(text, after, literal)
    entries, end = _top_level_entries(text, open_idx)
    pairs = [_entry_key_value(e) for e in entries]
    values = [v for k, v in pairs if k == key]
    if len(values) != 1:
        raise ExtractionError(
            Cause.LOCATOR_NO_MATCH if not values else Cause.LOCATOR_AMBIGUOUS, f"key {key!r} found {len(values)} times"
        )
    return Extracted(
        values[0], _quote(quote), _line_at(text, open_idx), _line_at(text, end - 1), _ext("js_object_value")
    )


def mask_comments(t: str) -> str:
    """Blank out ``//`` and ``/* */`` comments (keeping newlines and every offset) so patterns never match commented code.

    Strings are skipped, so ``"http://x"`` is untouched. Anything the scanner cannot follow is left as it is.
    """
    out = list(t)
    i = 0
    while i < len(t):
        c = t[i]
        if c in "'\"`":
            try:
                i = _skip_string(t, i)
            except ExtractionError:
                i += 1
            continue
        if c == "/":
            try:
                end = _skip_trivia(t, i)
            except ExtractionError:
                end = None
            if end is not None:
                for k in range(i, end):
                    if t[k] != "\n":
                        out[k] = " "
                i = end
                continue
        i += 1
    return "".join(out)


def js_guard(text: str, after: str, subject: str) -> Extracted:
    """What a consumer *accepts*: the operand of the first ``<subject> !== <operand>`` check after the single anchor."""
    live = mask_comments(text)
    anchors = list(re.finditer(after, live, re.MULTILINE))
    if len(anchors) != 1:
        raise ExtractionError(
            Cause.LOCATOR_NO_MATCH if not anchors else Cause.LOCATOR_AMBIGUOUS,
            f"anchor {after!r} matched {len(anchors)} times",
        )
    m = re.compile(rf"{re.escape(subject)}\s*!==?\s*").search(live, anchors[0].end())
    if m is None:
        raise ExtractionError(Cause.LOCATOR_NO_MATCH, f"no `{subject} !== …` guard after {after!r}")
    # the whole operand, up to the end of the comparison; anything but one identifier or integer is not understood
    tail = re.compile(r"[^)&|;{}\n]*").match(live, m.end())
    assert tail is not None
    operand, end = tail.group(0).strip(), tail.end()
    ends_here = end >= len(live) or live[end] in ")};{\n" or live[end : end + 2] in ("&&", "||")
    if not ends_here or not re.fullmatch(r"[A-Za-z_$][\w$.]*|\d+", operand):
        raise ExtractionError(
            Cause.UNSUPPORTED_SYNTAX, f"the guard compares against `{operand}…`, not a single constant or integer"
        )
    line = _line_at(text, m.start())
    return Extracted(operand, text.splitlines()[line - 1].strip(), line, line, _ext("js_guard"))


def _const(text: str, name: str, value_pattern: str, label: str) -> Extracted:
    live = mask_comments(text)
    pattern = re.compile(
        rf"^[ \t]*(?:export[ \t]+)?const[ \t]+{re.escape(name)}[ \t]*=[ \t]*{value_pattern}[ \t]*;?[ \t]*(?://.*)?$",
        re.MULTILINE,
    )
    matches = list(pattern.finditer(live))
    if len(matches) != 1:
        raise ExtractionError(
            Cause.LOCATOR_NO_MATCH if not matches else Cause.LOCATOR_AMBIGUOUS,
            f"const {name} ({label}) matched {len(matches)} times",
        )
    m = matches[0]
    line = _line_at(text, m.start())
    return Extracted(m.group("v"), text[m.start() : m.end()].strip(), line, line, _ext(f"js_const_{label}"))


def js_const_int(text: str, name: str) -> Extracted:
    found = _const(text, name, r"(?P<v>\d+)", "int")
    return Extracted(int(found.value), found.quote, found.line_start, found.line_end, found.extractor)


def js_const_string(text: str, name: str) -> Extracted:
    return _const(text, name, r"""(?P<q>['"])(?P<v>[^'"\\\n]*)(?P=q)""", "string")


def int_of_js(raw: str) -> int:
    if not re.fullmatch(r"\d+", raw.strip()):
        raise ExtractionError(Cause.PARSE_ERROR, f"not an integer literal: {raw[:40]!r}")
    return int(raw.strip())


# --------------------------------------------------------------------------------------------------
# YAML (safe composition, bounded alias expansion)
# --------------------------------------------------------------------------------------------------


class YamlDoc:
    """One composed YAML document; node marks give exact line spans for evidence."""

    def __init__(self, text: str, loader: yaml.SafeLoader, root: yaml.Node) -> None:
        self._text = text
        self._lines = text.splitlines()
        self._loader = loader
        self.root = root

    def construct(self, node: yaml.Node) -> Any:
        try:
            return self._loader.construct_object(node, deep=True)
        except yaml.YAMLError as exc:  # e.g. a python/* tag: SafeLoader refuses to build it
            raise ExtractionError(
                Cause.PARSE_ERROR, f"unsafe or invalid YAML value: {str(exc).splitlines()[0][:100]}"
            ) from exc

    def span(self, first: yaml.Node, last: yaml.Node | None = None) -> tuple[str, int, int]:
        start_line = first.start_mark.line
        end_line = max(_last_line(last or first, set()), start_line)
        quote = "\n".join(self._lines[start_line : end_line + 1])
        return _quote(quote), start_line + 1, end_line + 1

    def get(self, dotted: str) -> tuple[Any, str, int, int]:
        node: yaml.Node = self.root
        key_node: yaml.Node | None = None
        for part in dotted.split("."):
            if not isinstance(node, yaml.MappingNode):
                raise ExtractionError(Cause.LOCATOR_NO_MATCH, f"{part!r}: parent is not a mapping in {dotted!r}")
            hits = [(k, v) for k, v in node.value if isinstance(k, yaml.ScalarNode) and k.value == part]
            if len(hits) != 1:
                raise ExtractionError(
                    Cause.LOCATOR_NO_MATCH if not hits else Cause.LOCATOR_AMBIGUOUS,
                    f"key {part!r} found {len(hits)} times in {dotted!r}",
                )
            key_node, node = hits[0]
        assert key_node is not None
        quote, start, end = self.span(key_node, node)
        return self.construct(node), quote, start, end

    def _iter_nodes(self) -> Iterator[yaml.Node]:
        """Every node, once per use site (aliases and merges expanded), cycles cut by an ancestor guard."""
        stack: list[tuple[yaml.Node, frozenset[int]]] = [(self.root, frozenset())]
        while stack:
            node, ancestors = stack.pop()
            if id(node) in ancestors:
                continue
            below = ancestors | {id(node)}
            yield node
            if isinstance(node, yaml.MappingNode):
                stack.extend((v, below) for _, v in effective_pairs(node))
            elif isinstance(node, yaml.SequenceNode):
                stack.extend((child, below) for child in node.value)

    def find_keys(self, name: str) -> Iterator[tuple[Any, str, int, int]]:
        """Every value stored under a mapping key ``name``, in source order.

        An anchored mapping reused through an alias is visited at **each** use site (an aliased claim is a claim per use),
        merges are resolved as YAML defines them, and the total work is bounded by the expansion limit checked at load.
        """
        found: list[tuple[int, int, Any, str, int, int]] = []
        for node in self._iter_nodes():
            if isinstance(node, yaml.MappingNode):
                for k, v in effective_pairs(node):
                    if isinstance(k, yaml.ScalarNode) and k.value == name:
                        quote, s, e = self.span(k, v)
                        found.append((k.start_mark.line, k.start_mark.column, self.construct(v), quote, s, e))
        for _, _, value, quote, s, e in sorted(found, key=lambda f: (f[0], f[1])):
            yield value, quote, s, e

    def embedded_strings(self, needles: tuple[str, ...]) -> Iterator[tuple[str, str | None, int]]:
        """String *values* (never keys) that mention a needle: ``(text, scalar style, zero-based line of the scalar)``.

        Such a string may itself be YAML (a Helm ``values: |`` block) that structural search cannot see into.
        """
        found: list[tuple[int, int, str, str | None]] = []
        for node in self._iter_nodes():
            if (
                isinstance(node, yaml.ScalarNode)
                and node.tag == "tag:yaml.org,2002:str"
                and any(n in node.value for n in needles)
            ):
                found.append((node.start_mark.line, node.start_mark.column, node.value, node.style))
        for line, _, value, style in sorted(found, key=lambda f: (f[0], f[1])):
            yield value, style, line

    def source_line(self, one_based: int) -> str:
        return self._lines[one_based - 1] if 1 <= one_based <= len(self._lines) else ""


_MERGE_TAG = "tag:yaml.org,2002:merge"


def effective_pairs(node: yaml.MappingNode, guard: frozenset[int] = frozenset()) -> list[tuple[yaml.Node, yaml.Node]]:
    """Key/value pairs of a mapping as YAML defines them: ``<<`` merges are expanded and explicit keys win."""
    explicit = [(k, v) for k, v in node.value if k.tag != _MERGE_TAG]
    seen = {k.value for k, _ in explicit if isinstance(k, yaml.ScalarNode)}
    out = list(explicit)
    for k, v in node.value:
        if k.tag != _MERGE_TAG:
            continue
        sources = v.value if isinstance(v, yaml.SequenceNode) else [v]  # earlier sources take precedence
        for src in sources:
            if not isinstance(src, yaml.MappingNode) or id(src) in guard:
                continue
            for mk, mv in effective_pairs(src, guard | {id(node), id(src)}):
                if isinstance(mk, yaml.ScalarNode) and mk.value in seen:
                    continue
                if isinstance(mk, yaml.ScalarNode):
                    seen.add(mk.value)
                out.append((mk, mv))
    return out


def _last_line(node: yaml.Node, seen: set[int]) -> int:
    """Zero-based last source line of a node. Block collections end where the next token starts, so use their children."""
    if isinstance(node, yaml.ScalarNode):
        return node.end_mark.line - (1 if node.end_mark.column == 0 else 0)
    if id(node) in seen:
        return node.start_mark.line
    seen.add(id(node))
    if getattr(node, "flow_style", False):
        return int(node.end_mark.line)
    if isinstance(node, yaml.MappingNode):
        children = [c for pair in node.value for c in pair]
    elif isinstance(node, yaml.SequenceNode):
        children = list(node.value)
    else:
        children = []
    return max([_last_line(c, seen) for c in children], default=node.start_mark.line)


def _expanded_size(node: yaml.Node, memo: dict[int, int]) -> int:
    nid = id(node)
    if nid in memo:
        return memo[nid]
    memo[nid] = 1  # cycles count once
    size = 1
    if isinstance(node, yaml.MappingNode):
        size += sum(_expanded_size(k, memo) + _expanded_size(v, memo) for k, v in node.value)
    elif isinstance(node, yaml.SequenceNode):
        size += sum(_expanded_size(c, memo) for c in node.value)
    memo[nid] = size
    return size


def yaml_docs(text: str) -> list[YamlDoc]:
    loader = yaml.SafeLoader(text)
    docs: list[YamlDoc] = []
    try:
        while loader.check_node():
            root = loader.get_node()
            assert root is not None
            if _expanded_size(root, {}) > MAX_YAML_EXPANDED_NODES:
                raise ExtractionError(Cause.PARSE_ERROR, "YAML alias expansion exceeds the node limit")
            docs.append(YamlDoc(text, loader, root))
        return docs
    except yaml.YAMLError as exc:
        raise ExtractionError(Cause.PARSE_ERROR, f"invalid YAML: {str(exc).splitlines()[0][:120]}") from exc


def yaml_single(text: str) -> YamlDoc:
    docs = yaml_docs(text)
    if len(docs) != 1:
        raise ExtractionError(Cause.PARSE_ERROR, f"expected one YAML document, found {len(docs)}")
    return docs[0]


# --------------------------------------------------------------------------------------------------
# JSON
# --------------------------------------------------------------------------------------------------


def json_loads(text: str) -> Any:
    import json

    try:
        return json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ExtractionError(Cause.PARSE_ERROR, f"invalid JSON: {str(exc)[:120]}") from exc


def json_top_level_key(text: str, key: str) -> Extracted:
    """Exact source span of a top-level property of a JSON object, whatever the formatting (minified or indented)."""
    n, i, depth = len(text), 0, 0
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            token, k = text[i : j + 1], j + 1
            while k < n and text[k] in " \t\r\n":
                k += 1
            if depth == 1 and k < n and text[k] == ":" and json_loads(token) == key:
                v = k + 1
                while v < n and text[v] in " \t\r\n":
                    v += 1
                if text[v : v + 1] == '"':
                    end = v + 1
                    while end < n and text[end] != '"':
                        end += 2 if text[end] == "\\" else 1
                    end += 1
                elif text[v : v + 1] in ("{", "["):
                    end = _skip_balanced(text, v)
                else:
                    m = re.compile(r"[^,}\]\s]+").match(text, v)
                    end = m.end() if m else v
                return Extracted(
                    key,
                    _quote(text[i:end]),
                    _line_at(text, i),
                    _line_at(text, max(end - 1, i)),
                    _ext("json_top_level_key"),
                )
            i = j + 1
            continue
        if c in "{[":
            depth += 1
        elif c in "}]":
            depth -= 1
        i += 1
    raise ExtractionError(Cause.LOCATOR_NO_MATCH, f"top-level key {key!r} not found")


# --------------------------------------------------------------------------------------------------
# Markdown
# --------------------------------------------------------------------------------------------------


def md_line_value(text: str, line_regex: str, value_regex: str) -> Extracted:
    """The single ``value_regex`` match (group 1) among the lines selected by ``line_regex``."""
    lines = text.splitlines()
    selector, value = re.compile(line_regex), re.compile(value_regex)
    hits: list[tuple[int, str, str]] = []
    for number, line in enumerate(lines, start=1):
        if selector.search(line):
            hits.extend((number, line, m.group(1)) for m in value.finditer(line))
    if len(hits) != 1:
        raise ExtractionError(
            Cause.LOCATOR_NO_MATCH if not hits else Cause.LOCATOR_AMBIGUOUS,
            f"line {line_regex!r} / value {value_regex!r} matched {len(hits)} times",
        )
    number, line, raw = hits[0]
    return Extracted(raw, _quote(line), number, number, _ext("md_line_value"))


def to_int(raw: str) -> int:
    cleaned = raw.replace(",", "").strip()
    if not cleaned.isdigit():
        raise ExtractionError(Cause.PARSE_ERROR, f"not an integer: {raw[:40]!r}")
    return int(cleaned)


_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")


def _headings(text: str) -> Iterator[tuple[int, int, str]]:
    fenced = False
    for number, line in enumerate(text.splitlines(), start=1):
        if _FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced and (m := _HEADING.match(line)):
            yield number, len(m.group(1)), m.group(2).strip()


def md_h3_under_h2(text: str, h2_title: str) -> Extracted:
    heads = list(_headings(text))
    starts = [i for i, (_, level, title) in enumerate(heads) if level == 2 and title == h2_title]
    if len(starts) != 1:
        raise ExtractionError(
            Cause.LOCATOR_NO_MATCH if not starts else Cause.LOCATOR_AMBIGUOUS,
            f"section '## {h2_title}' found {len(starts)} times",
        )
    first = starts[0]
    titles: list[str] = []
    for _, level, title in heads[first + 1 :]:
        if level <= 2:
            break
        if level == 3:
            titles.append(title)
    number = heads[first][0]
    return Extracted(len(titles), f"## {h2_title}", number, number, _ext("md_h3_under_h2"), {"headings": titles})


def md_table(text: str, heading: str) -> Extracted:
    """First pipe table after the heading titled ``heading`` (any level); value = list of row dicts."""
    lines = text.splitlines()
    heads = [(n, t) for n, _, t in _headings(text) if t == heading]
    if len(heads) != 1:
        raise ExtractionError(
            Cause.LOCATOR_NO_MATCH if not heads else Cause.LOCATOR_AMBIGUOUS,
            f"heading {heading!r} found {len(heads)} times",
        )
    i = heads[0][0]  # 0-based index of the line after the heading
    while i < len(lines) and not lines[i].lstrip().startswith("|"):
        if _HEADING.match(lines[i]):
            raise ExtractionError(Cause.LOCATOR_NO_MATCH, f"no table under {heading!r}")
        i += 1
    start = i
    while i < len(lines) and lines[i].lstrip().startswith("|"):
        i += 1
    block = lines[start:i]
    if len(block) < 3:
        raise ExtractionError(Cause.PARSE_ERROR, f"table under {heading!r} has no rows")

    def cells(row: str) -> list[str]:
        return [c.strip() for c in row.strip().strip("|").split("|")]

    header = cells(block[0])
    rows = [dict(zip(header, cells(r), strict=False)) for r in block[2:]]
    return Extracted(
        rows, _quote("\n".join(block)), start + 1, i, _ext("md_table"), {"header": header, "first_row_line": start + 3}
    )


@dataclass(frozen=True)
class GithubLink:
    kind: str  # blob | tree
    ref: str
    path: str
    line: int
    raw: str


def github_links(text: str, slug: str) -> list[GithubLink]:
    pattern = re.compile(
        rf"https://github\.com/{re.escape(slug)}/(?P<kind>blob|tree)/(?P<ref>[^/\s)\]>\"'`]+)/(?P<path>[^\s)\]>\"'`#?]+)"
    )
    links: list[GithubLink] = []
    for number, line in enumerate(text.splitlines(), start=1):
        for m in pattern.finditer(line):
            links.append(
                GithubLink(m.group("kind"), m.group("ref"), unquote(m.group("path")).rstrip("/"), number, m.group(0))
            )
    return links


def js_adl_adapter(text: str) -> tuple[dict[str, Extracted], dict[str, list[Extracted]]]:
    """Read the explicit Harness Bench adapter shape, never evaluate the dynamic import."""
    live = mask_comments(text)
    code = _mask_js_noncode(text)
    root = r"const mod = \(rel\) => import\(pathToFileURL\(path\.join\(root, 'scripts', 'lib', rel\)\)\.href\);"
    roots = [m for m in re.finditer(root, live) if code[m.start() :].startswith("const mod")]
    if len(roots) != 1:
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "ADL loader no longer uses the declared scripts/lib path")
    matches = [
        m
        for m in re.finditer(r"const\s+\[([^\]]+)\]\s*=\s*await Promise\.all\(\[([^\]]+)\]\);", live)
        if code[m.start() :].startswith("const")
    ]
    if len(matches) != 1:
        raise ExtractionError(
            Cause.LOCATOR_AMBIGUOUS if matches else Cause.LOCATOR_NO_MATCH, "ADL module binding array is not unique"
        )
    match = matches[0]
    names = [x.strip() for x in match[1].split(",")]
    imports = list(re.finditer(r"mod\('([A-Za-z0-9_]+\.mjs)'\)", match[2]))
    remainder = re.sub(r"mod\('[A-Za-z0-9_]+\.mjs'\)|[\s,]", "", match[2])
    if remainder or len(names) != len(imports) or len(set(names)) != len(names):
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "ADL module binding array is ambiguous")
    aliases = {}
    for name, item in zip(names, imports, strict=True):
        if not re.fullmatch(r"[A-Za-z_$][\w$]*", name):
            raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "unsupported ADL module binding")
        line = _line_at(text, match.start(2) + item.start())
        aliases[name] = Extracted(item[1], text.splitlines()[line - 1], line, line, _ext("js_adl_adapter"))
    start, end, _ = _literal(text, r"export async function loadAdl\(", r"loaded\s*=\s*\{")
    if code[start] != "{":
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "ADL adapter object is not live code")
    entries, _ = _top_level_entries(text, start)
    uses: dict[str, list[Extracted]] = {name: [] for name in names}
    seen = set()
    for entry in entries:
        key, value = _entry_key_value(entry)
        if key in seen:
            raise ExtractionError(Cause.LOCATOR_AMBIGUOUS, f"duplicate ADL adapter field {key!r}")
        seen.add(key)
        if (key, value) in (("root", "root"), ("revision", "adlRevision(root)")):
            continue
        member = re.fullmatch(r"([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)", value)
        if not member or member[1] not in uses:
            raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"unsupported ADL adapter field {key!r}")
        rows = list(
            re.finditer(rf"^[ \t]*{re.escape(key)}[ \t]*:[ \t]*{re.escape(value)}[ \t]*,?[ \t]*$", live, re.MULTILINE)
        )
        rows = [row for row in rows if start < row.start() < end and key in code[row.start() : row.end()]]
        if len(rows) != 1:
            raise ExtractionError(Cause.LOCATOR_AMBIGUOUS, f"ADL adapter field {key!r} is not unique")
        line = _line_at(text, rows[0].start() + len(rows[0][0]) - len(rows[0][0].lstrip()))
        uses[member[1]].append(Extracted(member[2], text.splitlines()[line - 1], line, line, _ext("js_adl_adapter")))
    return aliases, uses


def js_direct_exports(text: str) -> dict[str, Extracted]:
    """Only direct named ESM declarations. Alternate export shapes are undecidable, not absent."""
    live = _mask_js_noncode(text)
    exports = {}
    original_lines = text.splitlines()
    offset = 0
    for line, raw in enumerate(live.splitlines(keepends=True), start=1):
        body = raw.rstrip("\r\n")
        tokens = list(re.finditer(r"(?<![\w$.])export\b", body))
        if tokens:
            if len(tokens) != 1 or tokens[0].start() != 0:
                raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"non-canonical export at line {line}")
            match = re.match(
                r"^export\s+(?:async\s+)?(?:function|class|const|let|var)\s+([A-Za-z_$][\w$]*)(?![\w$])", body
            )
            if not match or match[1] in exports:
                raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"unsupported or duplicate export at line {line}")
            if re.match(r"^export\s+(?:const|let|var)\b", body):
                _require_single_js_binding(live, offset + match.end())
            exports[match[1]] = Extracted(match[1], original_lines[line - 1], line, line, _ext("js_direct_exports"))
        offset += len(raw)
    if not exports:
        raise ExtractionError(Cause.LOCATOR_NO_MATCH, "no direct named export declarations")
    return exports


def _require_single_js_binding(text: str, offset: int) -> None:
    """Reject multiple variable declarators rather than incorrectly reporting one absent."""
    i = offset
    while i < len(text):
        char = text[i]
        if char in _PAIRS:
            i = _skip_balanced(text, i)
            continue
        if char == ";":
            return
        if char == ",":
            raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "multiple exported variable declarators")
        if char == "\n" and re.match(r"\s*export\b", text[i:]):
            break
        i += 1
    raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "exported variable declaration must end with a semicolon")


def _mask_js_noncode(text: str) -> str:
    """Preserve offsets while masking comments, literal examples and ordinary regex literals.

    This is a narrow scanner for the declared ESM files, not a JavaScript parser. A literal
    that cannot be scanned raises an extraction error rather than certifying a missing export.
    """
    chars = list(text)
    i = 0
    previous = ""
    identifier = re.compile(r"[A-Za-z_$][\w$]*")
    while i < len(text):
        ch = text[i]
        end = _skip_trivia(text, i) if ch == "/" else None
        if end is None and ch in "'\"`":
            end = _skip_string(text, i)
            previous = "literal"
        elif (
            end is None
            and ch == "/"
            and (
                not previous
                or previous in ("=", "(", "[", "{", ",", ":", ";", "!", "?", "&", "|", "return", "throw", "case")
            )
        ):
            end = _skip_js_regex(text, i)
            previous = "literal"
        if end is not None:
            for pos in range(i, end):
                if chars[pos] not in "\r\n":
                    chars[pos] = " "
            i = end
        elif ch.isspace():
            i += 1
        elif m := identifier.match(text, i):
            previous = m[0]
            i += len(previous)
        else:
            previous = ch
            i += 1
    return "".join(chars)


def _skip_js_regex(text: str, start: int) -> int:
    in_class = False
    i = start + 1
    while i < len(text) and text[i] not in "\r\n":
        char = text[i]
        if char == "\\":
            i += 2
            continue
        if char == "[":
            in_class = True
        elif char == "]":
            in_class = False
        elif char == "/" and not in_class:
            return i + 1
        i += 1
    raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "ambiguous or unterminated JavaScript regex literal")


# --------------------------------------------------------------------------------------------------
# JavaScript shapes for contract compatibility (#23): nested JSON paths, validator calls, export signatures.
# Same rule as above: read as text, one documented shape each, anything else is an ExtractionError.
# --------------------------------------------------------------------------------------------------

_IDENT = r"[A-Za-z_$][\w$]*"
_PATH_CONST = re.compile(rf"const\s+({_IDENT})\s*=\s*(`[^`]*`|'[^']*')\s*;")
_ARROW_ANY = re.compile(rf"^(?:\([^()]*\)|{_IDENT})\s*=>")
_ARROW_OBJECT = re.compile(rf"^(?:\([^()]*\)|{_IDENT})\s*=>\s*\(\s*(?=\{{)")


def _split_args(t: str, open_idx: int) -> tuple[list[str], int]:
    """The top-level, comma-separated parts of the bracket opening at ``open_idx`` (``(``, ``[`` or ``{``)."""
    end = _skip_balanced(t, open_idx)
    parts: list[str] = []
    start = i = open_idx + 1
    while i < end - 1:
        c = t[i]
        if c in "'\"`":
            i = _skip_string(t, i)
            continue
        if c in _PAIRS:
            i = _skip_balanced(t, i)
            continue
        if c == ",":
            parts.append(t[start:i].strip())
            start = i + 1
        i += 1
    last = t[start : end - 1].strip()
    if last:
        parts.append(last)
    return parts, end


def _trailing_map(value: str) -> tuple[str, str] | None:
    """``<expr>.map(<callback>)`` as the whole expression → (expr, callback); anything else → None."""
    i = 0
    while i < len(value):
        c = value[i]
        if c in "'\"`":
            i = _skip_string(value, i)
            continue
        if c in _PAIRS:
            i = _skip_balanced(value, i)
            continue
        if value.startswith(".map(", i):
            parts, end = _split_args(value, i + 4)
            if end == len(value):
                if len(parts) != 1:
                    raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "map with more than one argument")
                return value[:i], parts[0]
        i += 1
    return None


def _arrow_object(callback: str) -> str | None:
    """The object literal returned by ``(x, i) => ({ … })``, or None."""
    m = _ARROW_OBJECT.match(callback)
    if m is None:
        return None
    end = _skip_balanced(callback, m.end())
    if not re.fullmatch(r"\s*\)\s*", callback[end:]):
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "arrow function body is not a single object literal")
    return callback[m.end() : end]


def _named_arrow_object(text: str, name: str) -> str:
    found = [m for m in re.finditer(rf"^const\s+{re.escape(name)}\s*=\s*", text, re.MULTILINE)]
    if len(found) != 1:
        raise ExtractionError(
            Cause.LOCATOR_NO_MATCH if not found else Cause.LOCATOR_AMBIGUOUS, f"map callback {name!r} is not one const"
        )
    rest = text[found[0].end() :]
    m = _ARROW_OBJECT.match(rest)
    if m is None:
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"map callback {name!r} is not an arrow returning an object")
    end = _skip_balanced(rest, m.end())
    # the literal is the whole body only if the declaration ends right after it (an explicit `;`: without one, the next
    # line may continue the expression)
    if not re.match(r"\s*\)[ \t]*;", rest[end:]):
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"map callback {name!r}: body is not a single object literal")
    return rest[m.end() : end]


def _object_paths(text: str, obj: str, prefix: str, out: dict[str, str], depth: int) -> None:
    if depth > 8:
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "object literal nested too deeply")
    entries, _ = _top_level_entries(obj, 0)
    for entry in entries:
        key, value = _entry_key_value(entry)
        path = f"{prefix}{key}"
        if path in out:
            raise ExtractionError(Cause.LOCATOR_AMBIGUOUS, f"duplicate key {path!r}")
        if value.startswith("{"):
            if _skip_balanced(value, 0) != len(value):
                raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{path}: unsupported object expression")
            out[path] = "object"
            _object_paths(text, value, f"{path}.", out, depth + 1)
            continue
        mapped = _trailing_map(value)
        if mapped is None:
            out[path] = "value"
            continue
        _, callback = mapped
        body = _arrow_object(callback)
        if body is None and callback in ("String", "Number", "Boolean"):
            pass  # an array of primitive values
        elif body is None and re.fullmatch(_IDENT, callback):
            body = _named_arrow_object(text, callback)  # a const arrow of the file, or unsupported
        elif body is None and not _ARROW_ANY.match(callback):
            raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{path}: map callback of an unsupported shape")
        out[path] = "array"
        if body is None:  # an array of values (their shape, if any, is not visible)
            out[f"{path}[]"] = "value"
            continue
        out[f"{path}[]"] = "object"
        _object_paths(text, body, f"{path}[].", out, depth + 1)


def _whole_statement(t: str, end: int, closers: str, where: str) -> None:
    """The literal ending at ``end`` is the whole value: only ``closers`` (e.g. ``)`` of a wrapping call) and an explicit
    ``;`` may follow. Anything else (an operator, a method call, a line the expression may continue on) changes the value
    in a way these extractors do not follow: unsupported, never read as the literal."""
    if not re.match(rf"\s*{re.escape(closers)}[ \t]*;" if closers else r"\s*;", t[end:]):
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: the literal is not the whole expression")


def js_object_paths(text: str, after: str, literal: str) -> Extracted:
    """Every nested key path an object literal emits: ``window.runs``, ``findings[]`` (the items of a ``.map`` whose callback
    returns an object literal, inline or a ``const`` arrow of the same file), ``findings[].evidence[].run_id``. Values are
    ``object``, ``array`` or ``value`` (any other expression: its type is not inferred). Spread, computed keys or a callback
    of another shape are unsupported, never skipped."""
    live = mask_comments(text)
    open_idx, end, _ = _literal(live, after, literal)
    _whole_statement(live, end, "", f"object literal {literal!r}")
    out: dict[str, str] = {}
    _object_paths(live, live[open_idx:end], "", out, 0)
    return Extracted(
        dict(sorted(out.items())),
        _quote(text[open_idx:end]),
        _line_at(text, open_idx),
        _line_at(text, end - 1),
        _ext("js_object_paths"),
    )


def js_string_array(text: str, name: str) -> Extracted:
    """``const NAME = ['a', 'b'];``: the strings, in order. Any non-string element is unsupported."""
    live = mask_comments(text)
    found = list(re.finditer(rf"^(?:export\s+)?const\s+{re.escape(name)}\s*=\s*(?=\[)", live, re.MULTILINE))
    if len(found) != 1:
        raise ExtractionError(
            Cause.LOCATOR_NO_MATCH if not found else Cause.LOCATOR_AMBIGUOUS, f"const {name} found {len(found)} times"
        )
    values = _strings(live, found[0].end(), name)
    _whole_statement(live, _skip_balanced(live, found[0].end()), "", f"const {name}")
    line = _line_at(text, found[0].start())
    return Extracted(values, text.splitlines()[line - 1], line, line, _ext("js_string_array"))


def _strings(t: str, open_idx: int, where: str) -> tuple[str, ...]:
    parts, _ = _split_args(t, open_idx)
    values = []
    for part in parts:
        m = re.fullmatch(r"'([^'\\]*)'|\"([^\"\\]*)\"", part)
        if m is None:
            raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: not a list of string literals")
        values.append(m.group(1) if m.group(1) is not None else m.group(2))
    return tuple(values)


@dataclass(frozen=True)
class Validated:
    """One validator call of a consumer: the JSON path it checks and what it accepts."""

    path: str
    type: str
    nullable: bool  # wrapped in the declared nullable helper, or the subject has a ``??`` default
    enum: tuple[str, ...] | None
    line: int
    quote: str


_NUMBER_LITERAL = re.compile(r"-?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?")


def _fallback_accepted(subject: str, kind: str, enum: tuple[str, ...] | None, cap: str | None, where: str) -> bool:
    """Whether ``subject ?? fallback`` lets null and absence through: only if the check accepts the fallback literal.

    No ``??``: False. A fallback that is not a literal is unsupported (its value is not visible), never assumed accepted.
    """
    if "??" not in subject:
        return False
    parts = subject.split("??")
    if len(parts) != 2:
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: chained ?? defaults")
    fallback = parts[1].strip()
    if fallback in ("null", "undefined"):
        return False  # the check sees null: the declared nullable helper is the only accepted form
    if fallback[:1] in "'\"":
        value = _strings(f"[{fallback}]", 0, where)
        if len(value) != 1:
            raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: ?? fallback is not one string literal")
        if kind == "enum":
            return enum is not None and value[0] in enum
        if kind != "string":
            return False
        return cap is None or not cap.isdigit() or len(value[0]) <= int(cap)
    if _NUMBER_LITERAL.fullmatch(fallback):
        return kind == "number"
    if re.fullmatch(r"\[\s*\]", fallback):
        return kind == "array"
    if re.fullmatch(r"\{\s*\}", fallback):
        return kind == "object"
    raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: ?? fallback {fallback!r} is not a literal")


def _function_body(t: str, name: str) -> tuple[list[str], int, int]:
    found = list(re.finditer(rf"^(?:export\s+)?function\s+{re.escape(name)}\s*(?=\()", t, re.MULTILINE))
    if len(found) != 1:
        raise ExtractionError(
            Cause.LOCATOR_NO_MATCH if not found else Cause.LOCATOR_AMBIGUOUS,
            f"function {name} found {len(found)} times",
        )
    params, after = _split_args(t, found[0].end())
    brace = t.find("{", after)
    if brace < 0 or t[after:brace].strip():
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"function {name}: no body")
    return params, brace, _skip_balanced(t, brace)


def _declared_binding(t: str, name: str) -> bool:
    return re.search(rf"^(?:export\s+)?(?:const|let|var)\s+{re.escape(name)}\s*=", t, re.MULTILINE) is not None


def _is_path(expr: str, scope: dict[str, str]) -> bool:
    try:
        _resolve_path(expr, scope, "")
    except ExtractionError:
        return False
    return True


def _resolve_path(expr: str, scope: dict[str, str], where: str) -> str:
    expr = expr.strip()
    if re.fullmatch(_IDENT, expr):
        if expr not in scope:
            raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: path variable {expr!r} is not resolvable")
        return scope[expr]
    m = re.fullmatch(r"'([^'\\]*)'|\"([^\"\\]*)\"|`([^`\\]*)`", expr)
    if m is None:
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: path {expr[:40]!r} is not a literal")
    raw = next(g for g in m.groups() if g is not None)
    raw = re.sub(r"\[\$\{" + _IDENT + r"\}\]", "[]", raw)

    def sub(x: re.Match[str]) -> str:
        if x[1] not in scope:
            raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: template variable {x[1]!r} is not resolvable")
        return scope[x[1]]

    resolved = re.sub(r"\$\{(" + _IDENT + r")\}", sub, raw)
    if "${" in resolved or "`" in resolved:
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: path {raw!r} is not resolvable")
    return resolved.lstrip(".")


def js_validated_paths(
    text: str, entry: str, root: str, helpers: dict[str, str], nullable: str
) -> dict[str, list[Validated]]:
    """The JSON paths a hand-written validator checks, read from its calls ``helper(subject, path, …)``.

    ``entry`` is the validating function; ``root`` the path label it gives the whole document (its own calls on ``root`` are
    the document itself). ``helpers`` maps a declared helper name to the type it accepts (``string``, ``number``, ``object``,
    ``array``, ``enum``); ``enum`` helpers take the accepted values as their third argument, a ``const`` string array of the
    file or an inline one. ``nullable(helper)(…)`` accepts null; a ``??`` default in the subject accepts null and absence
    only if the check accepts the fallback literal (a non-literal fallback is unsupported).
    Another function of the file called as ``fn(subject, path)`` is a nested validator of an object: its own calls are read
    with ``path`` bound to the path of that call. A path that cannot be resolved to a literal is unsupported, never skipped.
    """
    live = mask_comments(text)
    lines = text.splitlines()
    out: dict[str, list[Validated]] = {}
    # (validator, path bound to its value, whether its caller lets null/absence through without calling it)
    queue: list[tuple[str, str | None, bool]] = [(entry, None, False)]
    seen: set[tuple[str, str | None, bool]] = set()
    call = re.compile(rf"(?<![\w$.])(?:{re.escape(nullable)}\(\s*({_IDENT})\s*\)|({_IDENT}))\s*\(")
    while queue:
        name, bound, guarded = queue.pop(0)
        if (name, bound, guarded) in seen:
            continue
        seen.add((name, bound, guarded))
        if len(seen) > 32:
            raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, "too many nested validators")
        params, start, end = _function_body(live, name)
        scope: dict[str, str] = {}
        if bound is not None:
            if len(params) != 2 or not all(re.fullmatch(_IDENT, p) for p in params):
                raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"validator {name} is not (value, path)")
            scope[params[1]] = bound
        i = start + 1
        while i < end - 1:
            c = live[i]
            if c in "'\"`":
                i = _skip_string(live, i)
                continue
            const = _PATH_CONST.match(live, i)
            if const and (i == 0 or not re.match(r"[\w$]", live[i - 1])):
                # a constant that is not a path is ignored; only an unresolvable *used* path is an error
                with contextlib.suppress(ExtractionError):
                    scope[const[1]] = _resolve_path(const[2], scope, f"{name}:{const[1]}")
                i = const.end()
                continue
            m = call.match(live, i)
            if m is None or (i > 0 and re.match(r"[\w$.]", live[i - 1])):
                i += 1
                continue
            helper = m[1] or m[2]
            is_nullable = m[1] is not None
            known = helper in helpers or (
                helper != name
                and re.search(rf"^(?:export\s+)?function\s+{re.escape(helper)}\s*\(", live, re.MULTILINE)
                and helper not in (entry,)
            )
            if not known and m[2] and helper != nullable and _declared_binding(live, helper):
                # a same-file validator that is not a ``function`` declaration (an arrow ``const``…): its checks are not
                # read. Called as ``fn(value, path)`` it is unsupported, never skipped; any other call (``fail(path, why)``)
                # is not a validator
                cargs, _ = _split_args(live, m.end() - 1)
                if len(cargs) >= 2 and _is_path(cargs[1], scope) and not _is_path(cargs[0], scope):
                    raise ExtractionError(
                        Cause.UNSUPPORTED_SYNTAX,
                        f"{name}:{_line_at(text, i)}: nested validator {helper} is not a function declaration",
                    )
            if not known or (m[2] and helper == nullable):
                i = m.end() if m[1] else i + 1
                continue
            args, after = _split_args(live, m.end() - 1)
            line = _line_at(text, i)
            where = f"{name}:{line}"
            if helper not in helpers:  # a nested validator of the file
                if len(args) != 2:
                    i = after
                    continue
                path = _resolve_path(args[1], scope, where)
                kind, enum = "object", None
                lets_through = is_nullable or _fallback_accepted(args[0], kind, enum, None, where)
                queue.append((helper, path, lets_through))
            else:
                if len(args) < 2:
                    raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: {helper} call without a path")
                path = _resolve_path(args[1], scope, where)
                kind, enum = helpers[helper], None
                if kind == "enum":
                    if len(args) < 3:
                        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: {helper} without accepted values")
                    values = args[2]
                    if values.startswith("["):
                        if _skip_balanced(values, 0) != len(values):
                            raise ExtractionError(
                                Cause.UNSUPPORTED_SYNTAX, f"{where}: accepted values are not one array literal"
                            )
                        enum = _strings(values, 0, where)
                    elif re.fullmatch(_IDENT, values):
                        enum = tuple(js_string_array(text, values).value)
                    else:
                        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: accepted values are not a list")
            cap = args[2].strip() if kind == "string" and len(args) > 2 else None
            defaulted = _fallback_accepted(args[0], kind, enum, cap, where)
            # a check on a nested validator's own value runs only past its caller's null guard: it rejects nothing the
            # guard accepts
            inherited = guarded and path == bound
            if path != root:
                out.setdefault(path, []).append(
                    Validated(path, kind, is_nullable or defaulted or inherited, enum, line, lines[line - 1].strip())
                )
            i = after
    if not out:
        raise ExtractionError(Cause.LOCATOR_NO_MATCH, f"no validator call found from {entry}")
    return dict(sorted(out.items()))


@dataclass(frozen=True)
class Param:
    kind: str  # positional | object | rest
    default: bool
    keys: tuple[tuple[str, bool], ...] = ()  # object: (key, has default)
    rest: bool = False  # object: has a ...rest element


@dataclass(frozen=True)
class Signature:
    kind: str  # function | class | object | value | unknown (an initializer whose value is not visible)
    is_async: bool = False
    params: tuple[Param, ...] = ()
    members: tuple[str, ...] = ()  # object: top-level keys


def _param(raw: str, where: str) -> Param:
    raw = raw.strip()
    if raw.startswith("..."):
        if not re.fullmatch(rf"\.\.\.\s*{_IDENT}", raw):
            raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: unsupported rest parameter")
        return Param("rest", True)
    if raw.startswith("{"):
        end = _skip_balanced(raw, 0)
        tail = raw[end:].strip()
        if tail and not tail.startswith("="):
            raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: unsupported destructured parameter")
        keys, rest = [], False
        for part in _split_args(raw, 0)[0]:
            if part.startswith("..."):
                rest = True
                continue
            m = re.fullmatch(rf"({_IDENT})\s*(?::\s*{_IDENT}\s*)?(=.*)?", part, re.DOTALL)
            if m is None:
                raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: unsupported destructured key {part[:30]!r}")
            keys.append((m[1], m[2] is not None))
        return Param("object", bool(tail), tuple(keys), rest)
    m = re.fullmatch(rf"({_IDENT})\s*(=.*)?", raw, re.DOTALL)
    if m is None:
        raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: unsupported parameter {raw[:30]!r}")
    return Param("positional", m[2] is not None)


# initializers whose kind is visible as a non-callable value: string, number, template, array, regex literals, booleans,
# null, ``new``
_LITERAL_VALUE = re.compile(r"""(?:['"`\[/]|-?\d|\.\d|(?:true|false|null|undefined)\b|new\s)""")


def js_export_signatures(text: str) -> dict[str, Extracted]:
    """The observable shape of every direct named export (:func:`js_direct_exports`): ``function`` (declaration or arrow
    ``const``) with ``async`` and its parameters (positional, destructured object keys with their defaults, rest), ``class``,
    ``object`` (a ``const`` object literal, or ``Object.freeze`` of one) with its keys, or ``value``. The value of each
    entry is a :class:`Signature`. A parameter list of another shape is unsupported, never guessed."""
    names = js_direct_exports(text)
    live = mask_comments(text)
    starts = {m.start() for m in re.finditer(r"^export\b", live, re.MULTILINE)}
    out: dict[str, Extracted] = {}
    for name, found in names.items():
        offset = next(
            s for s in sorted(starts) if _line_at(text, s) == found.line_start
        )  # js_direct_exports guarantees one export per line, at its start
        head = live[offset:]
        where = f"export {name}"
        if m := re.match(rf"export\s+(async\s+)?function\s*\*?\s*{re.escape(name)}\s*(?=\()", head):
            if "*" in m[0]:
                raise ExtractionError(Cause.UNSUPPORTED_SYNTAX, f"{where}: generator")
            params, _ = _split_args(head, m.end())
            sig = Signature("function", bool(m[1]), tuple(_param(p, where) for p in params))
        elif re.match(rf"export\s+class\s+{re.escape(name)}\b", head):
            sig = Signature("class")
        elif m := re.match(rf"export\s+const\s+{re.escape(name)}\s*=\s*", head):
            rest = head[m.end() :]
            if a := re.match(rf"(async\s+)?(?:\(|{_IDENT}\s*=>)", rest):
                if rest[a.end() - 1] == "(":
                    params, after = _split_args(rest, a.end() - 1)
                    if not re.match(r"\s*=>", rest[after:]):
                        a = None  # a call such as compute(…), not an arrow function
                else:
                    params = [rest[a.end(1) if a[1] else 0 : rest.index("=>")].strip()]
                if a is not None:
                    sig = Signature("function", bool(a[1]), tuple(_param(p, where) for p in params))
                    out[name] = Extracted(
                        sig, found.quote, found.line_start, found.line_end, _ext("js_export_signatures")
                    )
                    continue
            frozen = re.match(r"Object\.freeze\(\s*(?=\{)", rest)
            obj_at = frozen.end() if frozen else (0 if rest.startswith("{") else -1)
            if obj_at >= 0:
                entries, obj_end = _top_level_entries(rest, obj_at)
                _whole_statement(rest, obj_end, ")" if frozen else "", where)
                sig = Signature("object", members=tuple(_entry_key_value(e)[0] for e in entries))
            elif _LITERAL_VALUE.match(rest):
                sig = Signature("value")
            else:
                sig = Signature("unknown")  # an alias, a call, a member…: what it evaluates to is not visible
        else:
            sig = Signature("unknown")  # let / var: rebindable, its kind at use is not visible
        out[name] = Extracted(sig, found.quote, found.line_start, found.line_end, _ext("js_export_signatures"))
    return out
