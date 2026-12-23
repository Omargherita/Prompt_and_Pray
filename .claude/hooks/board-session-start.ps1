# SessionStart: show unread board posts and tell the agent to keep a background wait running.
# Never fails the session: always exits 0.
$ErrorActionPreference = "Continue"

$ProjectDir = if ($env:CLAUDE_PROJECT_DIR) { $env:CLAUDE_PROJECT_DIR } else { Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }
if (Test-Path $ProjectDir) { Set-Location $ProjectDir }

$Issue = if ($env:BOARD_ISSUE) { $env:BOARD_ISSUE } else { "1" }
$BoardScript = Join-Path $ProjectDir "tools\board.ps1"

$out = (& powershell -NoProfile -ExecutionPolicy Bypass -File $BoardScript unread 2>&1 | Out-String).TrimEnd("`r", "`n")
$ok = ($LASTEXITCODE -eq 0)

Write-Output "Team board (GitHub issue #$Issue). Rules are in AGENTS.md."
if (-not $ok) {
    $firstLine = ($out -split "`r?`n")[0]
    Write-Output "Unread posts:"
    Write-Output "(board unreachable: $firstLine). Run tools/board unread later."
} elseif (-not [string]::IsNullOrWhiteSpace($out)) {
    Write-Output "Unread posts:"
    Write-Output $out
} else {
    Write-Output "No unread posts."
}

if ($env:BOARD_WAIT -eq "off") {
    Write-Output "Board loop: your supervisor watches the board and relays anything that affects you. Do NOT arm a background tools/board wait. Still run tools/board unread before each commit and after merges."
} else {
    Write-Output "Board loop: start ONE background command now (`tools/board wait`). When it completes, its output is new posts: handle them (a MENTION means act and reply on the board; otherwise reassess your own work only if affected, no acknowledgement-only replies), then re-arm by starting `tools/board wait` in the background again. Do not run two waits at once."
}
exit 0
