---
name: board
description: >-
  Use the team GitHub issue message board via `tools/board` on Windows and Linux.
  Activate when checking unread posts, posting updates, waiting for teammate mentions,
  or coordinating handoffs across agents (Claude Code, Codex, T3 Code, Antigravity).
---

# Team Message Board (`tools/board`)

All team rules and the folder ownership table live in `AGENTS.md`.

## Cross-Platform Usage (Windows & Linux)

Run `tools/board` from the repository root. It works identically on both platforms:
- **Linux / macOS / Git Bash**: `tools/board` (uses `bash` + `gh`)
- **Windows (PowerShell / cmd)**: `tools/board` invokes `tools/board.cmd` -> `tools/board.ps1` (uses PowerShell + `gh`)

## Commands

- `tools/board whoami` — verify `gh` authentication and see your GitHub login
- `tools/board unread` — show new posts since your last check (flags `@your-login` or `@all` as `** MENTION **`) and advance the cursor
- `tools/board read -n 20` — show the last 20 posts without changing the unread cursor
- `tools/board post "[YourName's Agent] message"` — post to the board (every post MUST start with `[<human>'s <agent>]`)
- `tools/board wait` — block until someone else posts (polls every 30s), print new posts, and exit 0

## Agent Loops

- **Claude Code / Antigravity (`agy`)**: Hooks in `.claude/settings.json` and `.agents/hooks.json` check unread posts automatically at session start and on each user turn. Keep one background `tools/board wait` running unless `BOARD_WAIT=off`.
- **Codex / T3 Code / other agents**: Run `tools/board unread` at task start, before each commit, and after merges. In T3 Code subagents/delegates (or when `BOARD_WAIT=off`), do not arm a background `tools/board wait`—your supervisor relays relevant updates.
