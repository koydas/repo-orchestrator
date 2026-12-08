"""Record the explicit eight-repository fixture from local git objects (read-only).

Run from repo-orchestrator: python tests/tools/record_expanded.py /path/to/clones
The directory must contain the eight repositories by their GitHub names.
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from repo_orchestrator.collector.cache import CachingSource
from repo_orchestrator.collector.snapshot import Artifact, RepoTarget, collect
from repo_orchestrator.collector.source import Tree, TreeEntry, git_blob_sha
from repo_orchestrator.declarations import load_declarations
from repo_orchestrator.engine import Engine

ROOT = Path(__file__).resolve().parents[2]


class GitObjects:
    """Never check out, execute or write analyzed repositories."""

    def __init__(self, clones: Path):
        self.clones = clones

    def git(self, slug: str, *args: str) -> bytes:
        return subprocess.check_output(["git", "-C", str(self.clones / slug.split("/")[1]), *args])

    def resolve(self, slug: str, ref: str | None) -> str:
        assert ref is not None, "a fixture is always pinned"
        sha = self.git(slug, "rev-parse", f"{ref}^{{commit}}").decode().strip()
        assert sha == ref
        return sha

    def tree(self, slug: str, sha: str) -> Tree:
        entries = []
        for row in self.git(slug, "ls-tree", "-r", "-t", "-l", "-z", sha).split(b"\0"):
            if not row:
                continue
            info, path = row.decode().split("\t", 1)
            _, kind, blob, size = info.split()
            entries.append(TreeEntry(path, kind, int(size) if size != "-" else None, blob))
        return Tree(sha, tuple(sorted(entries, key=lambda item: item.path)))

    def read(self, slug: str, sha: str, entry: TreeEntry) -> bytes:
        data = self.git(slug, "show", f"{sha}:{entry.path}")
        assert git_blob_sha(data) == entry.blob_sha
        return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clones", type=Path)
    args = parser.parse_args()
    engine = Engine(load_declarations(ROOT / "declarations/expanded"))
    pins = engine.decl.pins["expanded"].revisions
    targets = [RepoTarget(rid, engine.graph.repositories[rid].slug, sha) for rid, sha in sorted(pins.items())]
    source = CachingSource(GitObjects(args.clones), ROOT / "tests/fixtures/expanded")
    snapshot = collect(source, targets, engine.plan(set(pins)))
    for rid in snapshot.ids():
        repo = snapshot.repo(rid)
        assert repo.failure is None, repo.failure
        for path, artifact in repo.artifacts.items():
            assert isinstance(artifact, Artifact), (rid, path, artifact)


if __name__ == "__main__":
    main()
