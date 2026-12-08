# Who built what

Counted 2026-12-08 at `main` = `7693381`, from GitHub's pull-request data and `git log`. Re-run the commands at the
bottom to refresh. Lines are lines added, as GitHub reports them for each merged pull request.

## Merged pull requests (64)

| Author | Merged PRs | Lines added | What |
|---|---:|---:|---|
| Andrew Swann (`andrewswann130-glitch`) | 48 | 13,786 | Most of the intake app: pipeline, tie-out, add-backs, issues, data rooms, owner portal, accounts, public site, fixes |
| Luke Noack (`lukeanoack-png`) | 8 | 2,359 | Agent tool layer (#54), hybrid DeepSeek + Claude router (#55), `/healthz/agent` (#61), smoke-test CLI (#67), hybrid document sort (#68, #69, #71), staff AI analysis with Hybrid vs Baseline (#72) |
| Claude cloud agent | 2 | 3,278 | #24, #26 |
| Dependabot | 4 | 22 | #40, #41, #42, #84 (dependency bumps) |
| Copilot agent | 1 | 122 | #7 |
| Codex agent | 1 | 85 | #22 |

## Direct commits by Luke Noack (not through a PR)

| Commit | Date | What |
|---|---|---|
| `2709631` | 2026-11-04 | Owner portal Templates tab with on-page tables and matching Excel files (1,284 lines added) |
| `d5f909d`, `b58cff6` | 2026-11-30 | Site images |
| `fe6b0ad` | 2026-12-02 | CLAUDE.md edit |

## Commits on `main`

252 commits from 2026-09-09 to 2026-12-08, merges included. Non-merge commits by author name: Andrew Swann 91 and
`andrewswann130-glitch` 39 (130 in all); Claude 24; Codex 4; Luke Noack 3 and `lukeanoack-png` 1 (4 in all); bots 14.

## How the work was done

Most commits under both students' names were drafted in Claude Code or Codex sessions that the student directed,
reviewed and merged; those commits carry `Co-Authored-By` lines. A third team member appears in early documents but is
never named and has no commits.

## Commands

```powershell
gh pr list --state merged --limit 300 --json number,author,additions
git log --no-merges --format=%an | sort | uniq -c
git rev-list --count HEAD
```
