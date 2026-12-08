## Stéphane Hamel

Platform engineer — AI-native engineering, platform engineering and DevEx. I build agentic SDLC pipelines and the infrastructure they run on.

**Thesis — bounded autonomy.** Let agents do the work, but enforce in code what a prompt can only ask, ground every verdict in executed evidence, and keep a human at the irreversible step. Every repo below is that idea under a different constraint.

### Agentic SDLC

| | |
|---|---|
| [`autonomous-dev-loop`](https://github.com/koydas/autonomous-dev-loop) | Issue → AI PR → evidence-backed AI review → auto-fix → human merge, on GitHub Actions. Built after an agent replaced a 26-test suite with an 18-line stub; 11 of its own features were shipped by the loop. 2,400+ tests, 59 ADRs. [Dashboard](https://koydas.github.io/autonomous-dev-loop/). [Test Protocol skill: Security Grade A](https://www.skillsdirectory.com/skills/koydas-test-protocol) (automated scan of its `SKILL.md`). |
| [`harness-bench`](https://github.com/koydas/harness-bench) | Offline LLMOps benchmark for agentic SDLC reliability: controlled ablations, pinned configurations and an independent test oracle. With Qwen3 14B held fixed, guards and visible-test feedback increased the resolved-run rate from 10% to 33.3% (30 runs per configuration). |
| [`ai-dev-tools`](https://github.com/koydas/ai-dev-tools) | The interactive counterpart in Claude Code: typed builders, an adversarial challenger, and a reviewer that runs your tests before it calls a patch done. [Dashboard](https://koydas.github.io/ai-dev-tools/). |
| [`agent-patterns`](https://github.com/koydas/agent-patterns) | 21 multi-agent patterns indexed by the problem they solve — diagrams, trade-offs, failure modes, runnable code, and an [interactive playground](https://koydas.github.io/agent-patterns/) where each pattern runs as a simulation. 16 run in public repos. |
| [`repo-orchestrator`](https://github.com/koydas/repo-orchestrator) | **M1–M3 implemented; M4–M5 design only.** Read-only cross-repository drift scans and PR impact analysis, with evidence pinned to commits. M3 adds opt-in, bounded LLM investigation with code-verified evidence and human validation; evaluated offline, not yet with a live model. [Dashboard](https://koydas.github.io/repo-orchestrator/). |

### Infrastructure

| | |
|---|---|
| [`gitops-homelab`](https://github.com/koydas/gitops-homelab) | Chat, code, vision, speech-to-text and text-to-speech models on one 6 GB GTX 1060 — bare-metal microk8s, ArgoCD, GPU time-slicing. 25 ADRs, 13 incidents written up with root cause. |
| [`ollama-chat`](https://github.com/koydas/ollama-chat) | Self-hosted chat UI for local LLMs, deployed by the repo above. |

### Platform fundamentals

| | |
|---|---|
| [`sync-engine`](https://github.com/koydas/sync-engine) | Webhooks drop events, polling is late: a Python sync engine built around 11 integration failure modes, each mapped to an ADR and a test. |
| [`fullstack-pilot`](https://github.com/koydas/fullstack-pilot) | Node, Python and .NET on MongoDB, PostgreSQL and SQL Server — with CI that tests database image upgrades against existing data. |

```mermaid
flowchart LR
    subgraph sdlc["Agentic SDLC"]
        adl["autonomous-dev-loop<br/>headless · GitHub Actions"]
        adt["ai-dev-tools<br/>interactive · Claude Code"]
        ap["agent-patterns"]
        ro["repo-orchestrator<br/>M1–M3 · scan, PR impact, investigation"]
    end
    subgraph infra["Self-hosted infrastructure"]
        gh["gitops-homelab<br/>microk8s · ArgoCD · GTX 1060"]
        oc["ollama-chat"]
    end
    subgraph fund["Platform fundamentals"]
        se["sync-engine"]
        fp["fullstack-pilot"]
    end
    adl -- "patterns extracted to" --> ap
    adt -- "patterns extracted to" --> ap
    adl -.-|"same pipeline, two modes"| adt
    adl -.-|"LangGraph lessons"| ro
    gh -- "deploys" --> oc
```

### How I multiply engineering impact

- **Design for leverage.** *Maestro* (professional work): a reusable engine with extension contracts; around ten developers across several teams built templates on it without modifying the engine.
- **Enable, don't bottleneck.** *Ravyx* (professional work): AI-assisted workflows for implementation, pull request review and QA automation, standardised across engineers. [`ai-dev-tools`](https://github.com/koydas/ai-dev-tools) ships as a Claude Code plugin a repository adopts with two settings keys ([ADR-018](https://github.com/koydas/ai-dev-tools/blob/main/docs/adr/ADR-018-consumer-repo-adoption.md)).
- **Standardize across models and repositories.** A shared Markdown documentation policy is deployed across 42 repositories: assess documentation impact on every change, update affected docs with the change, and report the outcome. The ADR-writing skill pilot has identical copies for Claude Code and Codex/Qwen Code, with deterministic drift checks. The policy is LLM-agnostic; tool execution depends on the harness, and behavior across models still requires evaluation. [Portability and evidence](https://github.com/koydas/ai-dev-tools/blob/main/docs/portability.md).
- **Make quality systemic.** In [`autonomous-dev-loop`](https://github.com/koydas/autonomous-dev-loop) a failing test run forces the review verdict to `REQUEST_CHANGES` in code and each LLM stage is gated by offline evals; in [`sync-engine`](https://github.com/koydas/sync-engine) every failure mode maps to an ADR and a test.
- **Lead through architecture.** [`agent-patterns`](https://github.com/koydas/agent-patterns) records trade-offs and failure modes; [`repo-orchestrator`](https://github.com/koydas/repo-orchestrator) detects drift between repositories, measures PR impact, and investigates selected claims without writing to the repos. Remediation is design only.

The goal is to make the engineering organization stronger without making it dependent on me.

### How I work

- **Decisions in writing.** 100+ ADRs across these repos, each with rejected alternatives and consequences.
- **Incidents, not hypotheticals.** Guardrails and config trace back to a specific failure: a deleted test suite, a CUDA OOM, a Helm setting that never reached the pod.
- **Measure, then decide.** Quantization chosen by benchmark and by executing the generated code, not by reputation.
- **Honest scope.** What's enforced in code and what's only asked of a model are documented separately.

### Current focus

- Executable evals for code-writing stages: a generated patch is graded by running the target's tests in a separate, secret-free job, and a crash or an incomplete test run is never scored as success ([ADR-0052](https://github.com/koydas/autonomous-dev-loop/blob/main/docs/adr/0052-isolated-grader-for-executable-evals.md), proposed; grader phase shipped).
- Evaluating local models on constrained hardware by running what they produce ([ADR-0011](https://github.com/koydas/gitops-homelab/blob/main/docs/adr/0011-ollama-q4-quantization.md)).

`Node.js` · `.NET` · `Python` · `Kubernetes` · `ArgoCD` · `GitHub Actions` · `Claude API` · `Ollama`
