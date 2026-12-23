#!/usr/bin/env bash
# Antigravity (agy) lifecycle hook for the team message board.
# Always outputs valid JSON on stdout and exits 0 (fail-open).

EVENT="${1:-}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
ISSUE="${BOARD_ISSUE:-1}"

INPUT="$(cat 2>/dev/null || true)"
cd "$REPO_ROOT" 2>/dev/null || { echo "{}"; exit 0; }

json_escape() {
  if command -v python3 >/dev/null 2>&1; then
    python3 -c 'import json,sys; print(json.dumps(sys.stdin.read()))'
  elif command -v jq >/dev/null 2>&1; then
    jq -Rs '.'
  else
    awk '
      BEGIN { ORS=""; print "\"" }
      {
        gsub(/\\/, "\\\\")
        gsub(/"/, "\\\"")
        gsub(/\t/, "\\t")
        gsub(/\r/, "")
        if (NR > 1) printf "\\n"
        printf "%s", $0
      }
      END { print "\"" }
    '
  fi
}

case "$EVENT" in
  session-start)
    out="$(tools/board unread 2>&1)" || out="(board unreachable: $(printf '%s' "$out" | head -n 1)). Run tools/board unread later."
    if [ -n "$out" ]; then
      posts_section="Unread posts:
$out"
    else
      posts_section="No unread posts."
    fi
    if [ "${BOARD_WAIT:-}" = "off" ]; then
      loop_msg="Board loop: your supervisor watches the board and relays anything that affects you. Do NOT arm a background tools/board wait. Still run tools/board unread before each commit and after merges."
    else
      loop_msg="Board loop: keep ONE background command running (\`tools/board wait\`). When it completes, handle any new posts (a MENTION means act and reply on the board; otherwise reassess your own work only if affected, no acknowledgement-only replies), then re-arm \`tools/board wait\`. Do not run two waits at once."
    fi
    msg="Team board (GitHub issue #${ISSUE}). Rules are in AGENTS.md.
${posts_section}
${loop_msg}"
    escaped="$(printf '%s' "$msg" | json_escape)"
    printf '{"injectSteps":[{"systemMessage":{"systemMessage":%s}}]}\n' "$escaped"
    ;;
  pre-invocation)
    inv_num="$(printf '%s' "$INPUT" | sed -n 's/.*"invocationNum"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' | head -n 1)"
    if [ -n "$inv_num" ] && [ "$inv_num" != "0" ]; then
      echo "{}"
      exit 0
    fi
    out="$(tools/board unread 2>/dev/null)" || { echo "{}"; exit 0; }
    if [ -n "$out" ]; then
      msg="New board posts (issue #${ISSUE}):
${out}"
      escaped="$(printf '%s' "$msg" | json_escape)"
      printf '{"injectSteps":[{"systemMessage":{"systemMessage":%s}}],"terminationBehavior":""}\n' "$escaped"
    else
      echo "{}"
    fi
    ;;
  *)
    echo "{}"
    ;;
esac
exit 0
