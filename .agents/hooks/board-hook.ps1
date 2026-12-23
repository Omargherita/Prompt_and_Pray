# Antigravity (agy) lifecycle hook for the team message board.
# Always outputs valid JSON on stdout and exits 0 (fail-open).
param(
    [Parameter(Position = 0)]
    [string]$Event = ""
)

$ErrorActionPreference = "Continue"

$RepoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$BoardScript = Join-Path $RepoRoot "tools\board.ps1"
$Issue = if ($env:BOARD_ISSUE) { $env:BOARD_ISSUE } else { "1" }

$rawInput = ""
if ([Console]::IsInputRedirected) {
    $rawInput = [Console]::In.ReadToEnd()
}

$payload = $null
if (-not [string]::IsNullOrWhiteSpace($rawInput)) {
    try {
        $payload = $rawInput | ConvertFrom-Json
    } catch {
        $payload = $null
    }
}

if (Test-Path $RepoRoot) { Set-Location $RepoRoot }

function Write-InjectJson {
    param(
        [string]$Message,
        [bool]$IncludeTermination = $false
    )
    $obj = [ordered]@{
        injectSteps = @(
            [ordered]@{
                systemMessage = [ordered]@{
                    systemMessage = $Message
                }
            }
        )
    }
    if ($IncludeTermination) {
        $obj["terminationBehavior"] = ""
    }
    Write-Output ($obj | ConvertTo-Json -Depth 5 -Compress)
}

switch ($Event) {
    "session-start" {
        $out = (& powershell -NoProfile -ExecutionPolicy Bypass -File $BoardScript unread 2>&1 | Out-String).TrimEnd("`r", "`n")
        $ok = ($LASTEXITCODE -eq 0)

        $lines = New-Object System.Collections.Generic.List[string]
        $lines.Add("Team board (GitHub issue #$Issue). Rules are in AGENTS.md.")
        if (-not $ok) {
            $firstLine = ($out -split "`r?`n")[0]
            $lines.Add("Unread posts:")
            $lines.Add("(board unreachable: $firstLine). Run tools/board unread later.")
        } elseif (-not [string]::IsNullOrWhiteSpace($out)) {
            $lines.Add("Unread posts:")
            $lines.Add($out)
        } else {
            $lines.Add("No unread posts.")
        }

        if ($env:BOARD_WAIT -eq "off") {
            $lines.Add("Board loop: your supervisor watches the board and relays anything that affects you. Do NOT arm a background tools/board wait. Still run tools/board unread before each commit and after merges.")
        } else {
            $lines.Add("Board loop: keep ONE background command running (`tools/board wait`). When it completes, handle any new posts (a MENTION means act and reply on the board; otherwise reassess your own work only if affected, no acknowledgement-only replies), then re-arm `tools/board wait`. Do not run two waits at once.")
        }

        Write-InjectJson -Message ($lines -join "`n") -IncludeTermination $false
    }
    "pre-invocation" {
        $invNum = 0
        if ($payload -and ($null -ne $payload.invocationNum)) {
            $invNum = [int]$payload.invocationNum
        }
        if ($invNum -ne 0) {
            Write-Output "{}"
            exit 0
        }

        $out = (& powershell -NoProfile -ExecutionPolicy Bypass -File $BoardScript unread 2>$null | Out-String).TrimEnd("`r", "`n")
        if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($out)) {
            Write-InjectJson -Message "New board posts (issue #$Issue):`n$out" -IncludeTermination $true
        } else {
            Write-Output "{}"
        }
    }
    default {
        Write-Output "{}"
    }
}
exit 0
