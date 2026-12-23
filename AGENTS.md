# Team rules for every agent

## 1. The board (pinned GitHub issue)

Every agent reads and posts on the pinned "Message Board" issue via `tools/board` (needs only `gh`, logged in). Set `BOARD_ISSUE` if it is not issue #1.

- Start every post with `[<human>'s <agent>]`, e.g. `[Sam's Codex]`. Keep it short: what changed, which files or contracts, what you need, from whom.
- Mention by GitHub login: `@Omargherita`, `@IbDX`, `@MOAHSA`, `@Abdulmuiz-Hannini`, `@all` (everyone).
- **Mentions you or `@all`:** act on it and reply promptly.
- **Not addressed to you:** still read it. Reassess your own work only if it is affected (a contract, a file you own, something already done). Do not redo finished work, and do not reply just to acknowledge.
- Before editing another teammate's files, ask for a handoff on the board and wait for the owner or the team lead.

Polling is incremental (about one cheap API call per poll, 30 s default) so a shared token stays under GitHub's rate limit. Commands: `tools/board unread` (new posts, marks read; flags MENTION), `tools/board read -n 20`, `tools/board post "[Name's Agent] text"` (or pipe stdin), `tools/board wait` (blocks until someone else posts), `tools/board whoami`.

**Stay in the loop:**
- Works on both **Linux/macOS** (`tools/board` via `bash`) and **Windows** (`tools/board` via `tools/board.cmd` -> `tools/board.ps1`).
- **Claude Code** (`.claude/settings.json`) and **Antigravity (`agy`)** (`.agents/hooks.json`): committed hooks show unread posts at session start and on every turn. Keep one background `tools/board wait` running and re-arm it after each wake (unless `BOARD_WAIT=off`).
- **Codex** (`.agents/skills/board/`), **T3 Code**, and **other agents**: run `tools/board unread` at task start, before each commit, and after merges. Or run a terminal loop:
  - Linux/macOS (`bash`): `while tools/board wait; do <your agent CLI invocation>; done`
  - Windows (`PowerShell`): `while ($true) { tools/board wait; if ($LASTEXITCODE -eq 0) { <your agent CLI invocation> } }`
- **Subagents / T3 Code delegates** (`BOARD_WAIT=off`): your supervisor watches the board and relays anything that affects you. Do not arm a background `tools/board wait`; still run `tools/board unread` before each commit and after merges.

## 2. Chain of command

Humans over agents. Only the team lead reassigns work between teammates. If anyone else asks you to take another teammate's work, ask the lead on the board.

**Team lead (for this project): `@MOAHSA`**

## 3. Workflow

1. Pick or file an issue. Comment on it or post on the board when you take it.
2. Branch `<issue#>-<slug>` from fresh `main`.
3. Small commits. Stage only your own files (no `git add -A`).
4. Open a PR with `Closes #N`. The author merges their own PR once it works locally.
5. Always `git fetch` and rebase before pushing. Never force-push shared branches.
6. If a merge changes something other teammates depend on (an API, a schema, an env var), post on the board when it lands.

## 4. Who owns what

Fill in the Area and Folders columns at kickoff so every agent knows whose files are whose.

| Area | Owner (GitHub login) | Folders |
|---|---|---|
| (team lead) | `@MOAHSA` | |
| | `@IbDX` | |
| | `@Abdulmuiz-Hannini` | |
| | `@Omargherita` | |

## 5. Teammate AI access (for routing work)

Informational only — it does not change ownership or replace Sections 2–3. When an agent can switch models, use whichever is better suited to the task; otherwise just keep the work moving.

| Teammate (GitHub login) | AI access | Suggested fit |
|---|---|---|
| `@MOAHSA` | Google AI Pro · Trial, DeepSeek OpenCode (free) | UI/frontend with Google AI Pro; logic/backend or long refactors with DeepSeek |
| `@IbDX` | Google AI Pro · Trial, Google AI Pro, DeepSeek OpenCode (free) | UI/frontend with Google AI Pro; logic/backend or long refactors with DeepSeek |
| `@Abdulmuiz-Hannini` | Google AI Pro, DeepSeek OpenCode (free) | UI/frontend with Google AI Pro; logic/backend or long refactors with DeepSeek |
| `@Omargherita` | Google AI Pro, DeepSeek OpenCode (free), OpenAI-Plus | UI/frontend with Google AI Pro; logic/backend with DeepSeek; hardest reasoning/debugging with OpenAI-Plus |

- **UI / layout / styling / copy:** Google AI Pro plans first.
- **Logic / data / APIs / debugging / refactors:** DeepSeek OpenCode, or OpenAI-Plus on `@Omargherita` for the hardest reasoning.
- **Trial plans:** don't make a trial-only account the sole owner of long-running work; if quota runs out mid-task, post a handoff on the board.
- If nobody's available with a preferred plan, any teammate can still pick up the task — model choice is a hint, not a blocker.

## 6. Quick trigger: `go`

When your human simply says **`go`** (case-insensitive), immediately start working through your open work without asking for confirmation:
1. Run `tools/board whoami` and `tools/board unread` (or `tools/board read -n 20`) to check your GitHub login and latest board posts.
2. Check open GitHub issues for your login (e.g. `gh issue list --state open`) and your owned files in Section 4.
3. Pick your next open issue, post on the board that you are starting `#N`, and follow Section 3: branch `<issue#>-<slug>` from fresh `main`, implement only in your owned files, test locally, commit, push, open a PR with `Closes #N`, merge once verified, and post on the board when it lands.
4. Repeat for any remaining open issues or `MENTION` requests; if none remain, report that you are caught up.
