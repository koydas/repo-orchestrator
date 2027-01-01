# Review a proposed M4 remediation plan

Use this checklist before a human decides whether a plan is ready for
implementation review. [M4](mvp.md#milestones) and
[W5](workflows.md#w5-remediation-planning-m4) are proposed designs.
Reviewing a plan grants no permission to edit the repositories it describes.

- [ ] **Reproduce the finding.** Record the policy, relationship, repository,
      commit SHA, path and lines for each claim. Read both sides at those
      revisions. Separate the observed values from the proposed correction.
      Stop if evidence is missing, the check cannot evaluate it or the current
      revisions tell a different story. Pin and check again.
- [ ] **Identify the authority.** Name the owner and source for each value.
      Ask the owner to settle any open interpretation before choosing a fix.
      Stop if the policy cannot express the agreed rule.
- [ ] **Check the order.** For each step, identify its repository, file,
      prerequisite and owner. Explain which relationship requires that order.
      A downstream description can follow an upstream change only after the
      corrected source is available at a verified revision.
- [ ] **Specify a read-only check after each step.** Record the expected
      observation and the revision to check. Stop on a mismatch. Name a
      repeatable prevention check, its owner and the drift it would catch.
- [ ] **Review decision records.** List constraints checked, candidate
      conflicts and unexamined ADRs separately. Hold approval until a human
      dismisses each conflict with a reason or the owner records a superseding
      decision. Limit conclusions to the evidence actually reviewed.

## Worked decision for D2

In the [pinned D2 example](m4/d2-remediation-plan.md#inputs), both READMEs
said 59. The upstream directory and index each showed 65 entries
([evidence F1–F6](m4/d2-remediation-plan.md#observed-facts-verified-at-the-pins)).
The profile followed its source. Changing the profile first would break that
agreement.

**Hold for Q2.** Ask the upstream owner which ADRs count. Once that rule
is supported, recount at fresh pins, check the upstream README against the
result, then check the profile against the verified upstream README. Propose
a test that compares the upstream count with its README using the agreed
rule. The [sample plan](m4/d2-remediation-plan.md#proposed-plan-sample)
identifies the owners and the human review still needed.
