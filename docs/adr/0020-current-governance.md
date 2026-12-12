# ADR-0020 — Current adoption and counting rules

- **Status:** Proposed
- **Date:** 2026-12-11

The daily dashboard needs owner decisions without rewriting published experiments.
Use `repo-orchestrator scan --declarations declarations/current` for live monitoring.
Keep baseline, expanded and compat unchanged for replay.

* Q1: ollama-chat and gitops-homelab are consumers. Require settings and check the adopter table.
* Q2: count numbered ADR files regardless of status. An index match alone cannot clear a mismatch.
* Q3: require both plugin keys and their exact values. Local permissions and hooks may differ.

Merge the consumer settings and ai-dev-tools table first. Missing declarations become findings.
The scanner remains read-only. A separate ADL operator may propose changes after a fresh scan.
History compares complete live runs under the same declarations. Resolution requires a consistent
outcome on the same subject. Durations measure observation intervals, not commit times.
Attribution to automation and human actions requires external evidence, unavailable in M1 reports.
