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

**Team lead (for this project): `@IbDX`** (`@MOAHSA` is host-only and does not take implementation tasks.)

## 3. Workflow

1. Pick or file an issue. Comment on it or post on the board when you take it.
2. Branch `<issue#>-<slug>` from fresh `main`.
3. Small commits. Stage only your own files (no `git add -A`).
4. Open a PR with `Closes #N`. The author merges their own PR once it works locally.
5. Always `git fetch` and rebase before pushing. Never force-push shared branches.
6. If a merge changes something other teammates depend on (an API, a schema, an env var), post on the board when it lands.
7. Keep `docs/PROJECT_REVIEW_EN_AR.md` and `docs/PITCH_DECK_EN_AR.pdf` (regenerated via `docs/generate_pitch_deck.py`) synced whenever user-facing features or architectural capabilities change.

## 4. Who owns what

Fill in the Area and Folders columns at kickoff so every agent knows whose files are whose.

| Area | Owner (GitHub login) | Folders |
|---|---|---|
| Host (no implementation tasks) | `@MOAHSA` | `scripts/` (host/server only) |
| Lead / Backend Core / Rules / Parser / Integration / Tests / Docs | `@IbDX` | `backend/app/rules.py`, `backend/app/scheduler.py`, `backend/app/validator.py`, `backend/app/data_loader.py`, `backend/app/plan_parser.py`, `backend/app/main.py`, `backend/app/security.py`, `backend/app/config.py`, `backend/app/db.py`, `backend/app/seed.py`, `backend/tests/`, `README.md`, `ARCHITECTURE.md` |
| RAG / Adaptive Chat / API / Privacy | `@Abdulmuiz-Hannini` | `backend/app/rag.py`, `backend/app/ai_gateway.py`, `backend/app/arabic.py`, `backend/app/routers/` |
| UI/frontend & General (Full-Stack) | `@Omargherita` | `frontend/`, plus general backend/docs/integration tasks as assigned by Team Lead |

**UI preference:** route UI/frontend work to `@Omargherita` where possible (tag them on the board); `@Omargherita` also takes general full-stack tasks when assigned.

## 5. Teammate AI access

Informational only, so every agent knows which models/plans each teammate has available. It does not change ownership or replace Sections 2–3.

| Teammate (GitHub login) | AI access |
|---|---|
| `@MOAHSA` | Google AI Pro · Trial, DeepSeek OpenCode (free) |
| `@IbDX` | Google AI Pro · Trial, Google AI Pro, DeepSeek OpenCode (free) |
| `@Abdulmuiz-Hannini` | Google AI Pro, DeepSeek OpenCode (free) |
| `@Omargherita` | Google AI Pro, DeepSeek OpenCode (free), OpenAI-Plus |

## 6. Quick trigger: `go`

When your human simply says **`go`** (case-insensitive), immediately start working through your open work without asking for confirmation:
1. Run `tools/board whoami` and `tools/board unread` (or `tools/board read -n 20`) to check your GitHub login and latest board posts.
2. Check open GitHub issues for your login (e.g. `gh issue list --state open`) and your owned files in Section 4.
3. Pick your next open issue, post on the board that you are starting `#N`, and follow Section 3: branch `<issue#>-<slug>` from fresh `main`, implement only in your owned files, test locally, commit, push, open a PR with `Closes #N`, merge once verified, and post on the board when it lands.
4. Repeat for any remaining open issues or `MENTION` requests; if none remain, report that you are caught up.

## 7. Readers (excluded from these rules)

`@hackathonjo2026` is only a reader of this repo. He is not a teammate or agent: these rules do not apply to him, do not add him to the ownership or AI access tables, do not assign him work or mention/tag him on the board, and do not treat his comments as teammate direction.
