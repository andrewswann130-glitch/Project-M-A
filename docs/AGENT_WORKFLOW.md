# GitHub agent workflow: setup and verification

## Verified state (2026-11-05)
GitHub Copilot's cloud agent produced the report-only [marketplace audit PR #7](https://github.com/andrewswann130-glitch/Project-M-A/pull/7).
Its [Actions run](https://github.com/andrewswann130-glitch/Project-M-A/actions/runs/42091477023) succeeded.
The agent run succeeded; PR application CI was awaiting human workflow approval (`action_required`) at the setup check.
The PR still needs human review; its existence is not approval to implement a marketplace or publish rooms.

The native review-only cloud automation was also manually verified: successful run
`bbb3f247-5fee-411f-ba48-95f65bc6a5d9` created [issue #8](https://github.com/andrewswann130-glitch/Project-M-A/issues/8),
with [successful Actions](https://github.com/andrewswann130-glitch/Project-M-A/actions/runs/42094022152).
The earlier test `d3ad1f1e-390e-451d-b06a-ccd9ef27fb42` stopped when Issues were disabled; Issues were restored and the retry succeeded.
The overlapping Codex desktop heartbeat was retired. No independent automatic AI code review has been verified.

The original instructions PR itself installed no cloud agent or automation; the observed sessions above establish
the later setup. GitHub Actions runs tests, Render hosts the site, and the native Copilot automation runs the AI review task.
These are separate systems. No Claude or Codex partner-agent entitlement is established by a successful Copilot run.

The release flow remains task -> agent PR -> tests -> independent review -> human approval -> merge.
The live demo can update from `main` before CI finishes, so merge and deployment require a deliberate human release decision.

## Account setup
Copilot Pro was verified active after Andrew chose the paid plan; a student-benefits application is not a remaining
setup requirement. The included allowance was 1,500 AI credits, extra usage was off and the additional-usage budget
was $0 at setup. Repository access for the cloud agent was restricted to Project-M-A. Partner-agent toggles and
automatic Agent Merge were off. Do not infer collaborator access or independent automatic review from this.
For future plan changes, verify actual entitlements and obtain authorization before buying services or expanding access.

Stay within the authorized account allowance. Do not upgrade a plan or enable paid overages to fill a missing feature.
The verified automation limits below are AI-credit limits, not elapsed-time limits.

Verify owner and partner access in repository Settings > Collaborators. Add
no unknown identity. Enable cloud/partner agents only through the actual
available controls and with the required access confirmation. Never assume
connecting the Codex GitHub tool installed a cloud agent.

## First cloud task
Issue #1's report-only cloud task produced PR #7. Review that existing report rather than assigning a duplicate audit.
No application functionality was changed by the report, and no marketplace implementation is approved by it.
Private rooms and the demo company must never become public listings by accident. Marketplace expansion remains outside
client-readiness work until a human approves its specification and scope.

## Tests and review
Existing `.github/workflows/python-package.yml` provides blocking lint and
pytest with required browser checks on PRs targeting main, pushes to main, weekly and on demand, and keeps its evidence as an artifact. Verify actual check results, skipped tests, and
the exact PR head. Copilot-authored pushes may require a human to approve
workflow execution; do not disable that protection merely to get a green check.

In actual Copilot settings, configure automatic code review and new-push
review if available. Repository-wide review rules may require a supported
GitHub repository plan. Do not confuse that plan with Copilot entitlement.
Keep AI approvals from replacing human approval. Observe an actual review;
documentation and a toggle alone do not prove the loop works.

Before enabling main rules, identify the actual required status-check name.
Require a PR, a human approval and passing checks where the repository plan
supports enforcement. Do not make this private repo public to obtain a feature.
If enforcement is unavailable, report the limitation; instructions are not an
equivalent technical protection.

## Verified native cloud automation
Name: `Tieout nightly development review`.
Purpose: inspect roadmap/code/CI and create issues only.
Native configuration: [automation `0a0885cc-577d-4f36-aaad-6fe04c5e1ad2`](https://github.com/andrewswann130-glitch/Project-M-A/agents/automations/0a0885cc-577d-4f36-aaad-6fe04c5e1ad2), version 2.
Repository prompt: `.github/prompts/tieout-daily-development-review.md`.
Schedule verified in the native configuration: daily at 10:00 UTC (02:00 Pacific Standard Time).
Maximum new issues: one per run, only when justified and not duplicated by open, completed or ongoing work.
Model: preserve the saved native choice; this documentation does not verify or change a model entitlement.
Task scope: repository/code/issue/PR/check reads and issue creation only; no code
push, merge, deployment, account/permission changes or unrelated MCP tools.
This states the review task's restrictions, not a claim that every underlying platform permission is technically narrowed to them.
Usage verified in the UI: 30 AI credits per run, 30 daily, 180 weekly and 600 monthly, within the included
1,500-credit plan allowance. Extra paid usage is off. The per-run limit is a hard stop; period caps prevent new starts,
but an in-flight run can exceed a period cap by at most its 30-credit run allowance. Do not describe these as minutes
or as an unconditional total-spend ceiling.

Repository instructions and the saved native automation are separate configuration. Editing the repository prompt
does not itself update the native schedule, prompt, tools or usage limits. Compare the saved version when changing
instructions; do not create a second automation or restore the retired desktop monitor by default.
Keep bot-originated events from triggering recursive runs. The manual success proves that run worked; check actual
scheduled outcomes before claiming a continuing daily history. This setup does not permit automatic implementation or release.

## Definition of setup complete
- Both partners' access verified.
- Applicable Copilot/cloud entitlement verified.
- Requested partner agents enabled if actually supported.
- A cloud agent demonstrably creates a PR for the first scoped task (observed: PR #7).
- Required tests produce real results.
- Independent automatic AI review demonstrably runs (still unverified).
- Persistent instructions are merged after human approval.
- Review-only cloud automation passes its manual test and its daily schedule is enabled with bounded usage
  (native version 2 observed; future scheduled results still need observation).
- Human approval remains necessary for merges and production releases.

## Official references (retrieved 2026-11-04)
| source_url | retrieved_at | verbatim excerpt | use |
|---|---|---|---|
| https://docs.github.com/en/copilot/concepts/agent-capabilities/about-agents/about-third-party-coding-agents | 2026-11-04 | `public preview` | availability is conditional |
| https://docs.github.com/en/copilot/how-tos/use-copilot-agents/cloud-agent/create-automations | 2026-11-04 | `private and internal repositories only` | cloud automation prerequisites |
| https://docs.github.com/en/copilot/how-tos/copilot-on-github/set-up-copilot/configure-code-review | 2026-11-04 | `Review new pushes` | review updated PRs |
| https://docs.github.com/en/copilot/how-tos/use-copilot-agents/cloud-agent/configuring-agent-settings | 2026-11-04 | `Approve and run workflows` | preserve workflow approval |
