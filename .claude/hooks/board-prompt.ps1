# UserPromptSubmit: surface board posts that arrived since the last check. Silent when none. Never fails.
$ErrorActionPreference = "SilentlyContinue"

$ProjectDir = if ($env:CLAUDE_PROJECT_DIR) { $env:CLAUDE_PROJECT_DIR } else { Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }
if (Test-Path $ProjectDir) { Set-Location $ProjectDir }

$Issue = if ($env:BOARD_ISSUE) { $env:BOARD_ISSUE } else { "1" }
$BoardScript = Join-Path $ProjectDir "tools\board.ps1"

$out = (& powershell -NoProfile -ExecutionPolicy Bypass -File $BoardScript unread 2>$null | Out-String).TrimEnd("`r", "`n")
if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($out)) {
    Write-Output "New board posts (issue #$Issue):"
    Write-Output $out
}
exit 0
