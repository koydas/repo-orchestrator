"""Verify owner decisions with the immutable expanded fixture and in-memory fixes."""

from datetime import date

from repo_orchestrator.collector.cache import CachingSource
from repo_orchestrator.collector.overlay import OverlaySource, add_file, replace_text
from repo_orchestrator.declarations import load_declarations
from repo_orchestrator.engine import Engine, RunOptions
from repo_orchestrator.runner import run_scan
from support import DECLARATIONS, ROOT


def test_current_governance():
    engine = Engine(load_declarations(DECLARATIONS / "current"))
    source = CachingSource(None, ROOT / "tests/fixtures/expanded")
    options = RunOptions(revisions=dict(engine.decl.pins["expanded"].revisions), as_of=date(2026, 12, 8))
    before = run_scan(engine, source, options).semantic
    assert not before["policy_clarifications"]
    assert {f["relationship_id"] for f in before["findings"]} == {"R1.adl", "R5.chat", "R5.homelab"}
    assert not any(f["open_questions"] for f in before["findings"])
    settings = (ROOT / "tests/fixtures/expanded/koydas/agent-patterns").glob("*/files/.claude/settings.json")
    content = next(settings).read_text()
    fixes = [add_file("koydas/" + repo, ".claude/settings.json", content) for repo in ("ollama-chat", "gitops-homelab")]
    fixes.append(replace_text("koydas/koydas", "README.md", "59 ADRs", "68 ADRs"))
    fixes.append(replace_text("koydas/autonomous-dev-loop", "README.md", "59 ADRs", "68 ADRs"))
    rows = (
        "| `ollama-chat` | `homelab-deploy`, `new-adr`, `test-and-lint` | CLAUDE.md |\n"
        "| `gitops-homelab` | `adr-new`, `gitops-model-bump`, `gpu-metrics-visibility` | CLAUDE.md |\n"
    )
    fixes.append(replace_text("koydas/ai-dev-tools", "docs/consumer-repos.md", "| `koydas`", rows + "| `koydas`"))
    after = run_scan(engine, OverlaySource(source, fixes), options).semantic
    assert after["run_status"] == "complete"
    assert not after["findings"] and not after["policy_clarifications"]
    assert after["summary"]["by_status"]["consistent"] == 45


def test_maintenance_history():
    from repo_orchestrator.dashboard import Report, _maintenance

    def sample(day, status, requested="HEAD"):
        row = {"policy_id": "P1", "relationship_id": "R1.adl", "subject": "claim:adrs"}
        inputs = {"revisions": [{"requested": requested}], "declarations_digest": "current"}
        sem = {"run_status": "complete", "inputs": inputs, "findings": [], "consistent": [], status: [row]}
        return Report(str(day), sem, {"started_at": f"2026-12-0{day}T00:00:00Z"}, ())

    current = sample(4, "findings")
    reports = [current, sample(3, "consistent"), sample(2, "consistent", "baseline"), sample(1, "findings")]
    html = _maintenance(current, reports)
    assert "2 finding episodes · 1 confirmed resolutions · 50%" in html and "48.0 h" in html
