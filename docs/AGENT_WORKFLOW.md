# GitHub agent workflow: setup and verification

## Initial state
This runbook is configuration guidance, not proof that cloud agents or billing
are enabled. The initial flow is task -> agent PR -> tests -> AI review ->
human approval -> merge. Production follows main through Render, so merging
requires a deliberate human release decision.

The setup PR changed instructions/templates only. It installed no GitHub App,
enabled no paid plan, changed no collaborator permission, and created no cloud
automation. GitHub Actions runs tests; it isn't an AI agent. The existing Codex desktop heartbeat has been restricted to
review/issue creation with no merges or deployments; it is a separate system.

## Account setup
Open GitHub Education benefits and check the account's actual verified status.
Complete any university email/proof/location steps personally; do not fabricate
eligibility or upload another person's proof. Check a student plan's actual
entitlements rather than assuming it includes every paid cloud feature.

If paid access is needed, the user's initial authorization is Copilot Pro
within the stated monthly price, not GitHub Pro or a more expensive plan.
Read the actual checkout before purchase; leave paid overages off. Current
official pricing and third-party-agent descriptions disagree on some plan
details, so confirm the account entitlement instead of upgrading automatically.

Verify owner and partner access in repository Settings > Collaborators. Add
no unknown identity. Enable cloud/partner agents only through the actual
available controls and with the required access confirmation. Never assume
connecting the Codex GitHub tool installed a cloud agent.

## First cloud task
Use issue #1: `Audit Tieout's Business Marketplace Functionality`. Assign an
actually available cloud agent, preserve the report-only scope, and observe
the session. A successful test produces a report PR with references to real
code and actual test limitations. No app feature changes, merge, or deployment.

Only after the audit succeeds and a human evaluates it should a dynamic-
listings implementation issue be prepared and assigned. The business rooms
and demo company must not become public listings by accident.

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

## First cloud automation
Name: `Tieout Daily Development Review`.
Purpose: inspect roadmap/code/CI and create issues only.
Prompt: `.github/prompts/tieout-daily-development-review.md` (canonical).
Schedule: weekdays; choose the time with the account owner in the UI.
Model: account default; do not select a paid premium model without need.
Tools: repository/code/issue/PR/check reads and issue creation only; no code
push, merge, deployment, account/permission changes or unrelated MCP tools.
Usage: remain inside the authorized allowance; configure per-run and period
limits before enabling recurrence and do not authorize overage.

First configure a manual test, run it once, inspect created issues and their
sources, verify no duplicates/production edits, then enable the weekday
trigger. Keep bot-originated events from triggering recursive runs. Record
the actual automation URL, run URL, and observed outcome in the handoff.
If the account lacks the feature, leave it explicitly blocked; do not silently
substitute the desktop heartbeat and call cloud setup complete.

## Definition of setup complete
- Both partners' access verified.
- Applicable Copilot/cloud entitlement verified.
- Requested partner agents enabled if actually supported.
- A cloud agent demonstrably creates a PR for the first scoped task.
- Required tests produce real results.
- Independent automatic AI review demonstrably runs.
- Persistent instructions are merged after human approval.
- Review-only cloud automation passes its manual test and weekday schedule is
  enabled with bounded usage.
- Human approval remains necessary for merges and production releases.

## Official references (retrieved 2026-11-04)
| source_url | retrieved_at | verbatim excerpt | use |
|---|---|---|---|
| https://docs.github.com/en/copilot/concepts/agent-capabilities/about-agents/about-third-party-coding-agents | 2026-11-04 | `public preview` | availability is conditional |
| https://docs.github.com/en/copilot/how-tos/use-copilot-agents/cloud-agent/create-automations | 2026-11-04 | `private and internal repositories only` | cloud automation prerequisites |
| https://docs.github.com/en/copilot/how-tos/copilot-on-github/set-up-copilot/configure-code-review | 2026-11-04 | `Review new pushes` | review updated PRs |
| https://docs.github.com/en/copilot/how-tos/use-copilot-agents/cloud-agent/configuring-agent-settings | 2026-11-04 | `Approve and run workflows` | preserve workflow approval |
