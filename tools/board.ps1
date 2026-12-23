# Agent message board on a GitHub issue. Needs only `gh` (authenticated).
# Usage: tools/board <post|read|unread|wait|whoami> [args]   (see `tools/board help`)
# Env: BOARD_ISSUE (default 1), BOARD_REPO (default: from git remote), BOARD_LOGIN (override gh user, for tests)
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$Command = "help",

    [Parameter(Position = 1, ValueFromRemainingArguments = $true)]
    [string[]]$Rest = @()
)

$ErrorActionPreference = "Stop"

$Issue = if ($env:BOARD_ISSUE) { $env:BOARD_ISSUE } else { "1" }
$Root = (& git rev-parse --show-toplevel 2>$null)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($Root)) {
    $Root = (Get-Location).Path
} else {
    $Root = $Root.Trim()
}
$StateDir = Join-Path $Root ".board"

function Write-Die {
    param([string]$Message)
    [Console]::Error.WriteLine("board: $Message")
    exit 1
}

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    $ghCandidates = @(
        @(
            (Join-Path $env:ProgramFiles "GitHub CLI\gh.exe"),
            (Join-Path ${env:ProgramFiles(x86)} "GitHub CLI\gh.exe"),
            (Join-Path $env:LOCALAPPDATA "Programs\GitHub CLI\gh.exe")
        ) | Where-Object { $_ -and (Test-Path $_) }
    )
    if ($ghCandidates.Count -gt 0) {
        $env:PATH = "$(Split-Path -Parent $ghCandidates[0]);$env:PATH"
    }
}
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Write-Die "gh not found (https://cli.github.com), then run: gh auth login"
}

function Test-ValidRepo {
    param([string]$Value)
    return ($Value -match '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')
}

function Test-ValidLogin {
    param([string]$Value)
    return ($Value -match '^[A-Za-z0-9-]+$')
}

function Get-RepoFromRemote {
    $url = (& git remote get-url origin 2>$null)
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($url)) { return $null }
    $url = $url.Trim()
    $path = $null
    if ($url -match '^(?:https?|ssh)://[^/]+/(.+)$') {
        $path = $Matches[1]
    } elseif ($url -match '^git@[^:]+:(.+)$') {
        $path = $Matches[1]
    } else {
        return $null
    }
    $path = $path -replace '\.git$', '' -replace '/$', ''
    if (Test-ValidRepo $path) { return $path }
    return $null
}

function Resolve-BoardRepo {
    $repoFile = Join-Path $StateDir "repo"
    $r = ""
    $cached = ""

    if ($env:BOARD_REPO) {
        if (-not (Test-ValidRepo $env:BOARD_REPO)) { return $null }
        $r = $env:BOARD_REPO
    } else {
        if (Test-Path $repoFile) {
            $cached = (Get-Content -Raw -Path $repoFile -ErrorAction SilentlyContinue)
            if ($cached) { $cached = $cached.Trim() }
            if (-not (Test-ValidRepo $cached)) { $cached = "" }
        }
        $r = Get-RepoFromRemote
        if (-not $r) { $r = $cached }
        if (-not $r) {
            $r = (& gh repo view --json nameWithOwner --jq .nameWithOwner 2>$null)
            if ($LASTEXITCODE -ne 0 -or -not $r) { $r = "" } else { $r = $r.Trim() }
            if (-not (Test-ValidRepo $r)) { $r = "" }
        }
        if (-not $r) { return $null }
    }

    if (-not (Test-Path $StateDir)) { New-Item -ItemType Directory -Path $StateDir -Force | Out-Null }
    Set-Content -Path $repoFile -Value $r -NoNewline
    return $r
}

$Repo = Resolve-BoardRepo
if (-not $Repo) {
    Write-Die "cannot determine repo; set BOARD_REPO=owner/name"
}

# Resolve canonical repository name in case of rename/redirect
$CanonicalRepo = (& gh api "repos/$Repo" --jq .full_name 2>$null)
if ($LASTEXITCODE -eq 0 -and $CanonicalRepo) {
    $CanonicalRepo = $CanonicalRepo.Trim()
    if (Test-ValidRepo $CanonicalRepo) {
        $Repo = $CanonicalRepo
        if (-not (Test-Path $StateDir)) { New-Item -ItemType Directory -Path $StateDir -Force | Out-Null }
        Set-Content -Path (Join-Path $StateDir "repo") -Value $Repo -NoNewline
    }
}

function Get-Me {
    if ($env:BOARD_LOGIN) {
        if (Test-ValidLogin $env:BOARD_LOGIN) { return $env:BOARD_LOGIN }
        return $null
    }
    if (-not (Test-Path $StateDir)) { New-Item -ItemType Directory -Path $StateDir -Force | Out-Null }
    $loginFile = Join-Path $StateDir "login"
    if (Test-Path $loginFile) {
        $cached = (Get-Content -Raw -Path $loginFile -ErrorAction SilentlyContinue)
        if ($cached) {
            $cached = $cached.Trim()
            if (Test-ValidLogin $cached) { return $cached }
        }
    }
    $login = (& gh api user --jq .login 2>$null)
    if ($LASTEXITCODE -ne 0 -or -not $login) { return $null }
    $login = $login.Trim()
    if (Test-ValidLogin $login) {
        Set-Content -Path $loginFile -Value $login -NoNewline
        return $login
    }
    return $null
}

function ConvertTo-Rows {
    param($Data)
    $rows = New-Object System.Collections.Generic.List[string]
    foreach ($c in @($Data)) {
        if ($null -eq $c -or $null -eq $c.id) { continue }
        $body = [string]$c.body
        $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($body))
        $rows.Add("$($c.id)`t$($c.user.login)`t$($c.created_at)`t$b64")
    }
    return $rows.ToArray()
}

function Invoke-FetchPage {
    param([string]$Query)
    $raw = (& gh api "repos/$Repo/issues/$Issue/comments?$Query" 2>$null)
    if ($LASTEXITCODE -ne 0) { return @{ Ok = $false; Rows = @(); Count = 0 } }
    if ([string]::IsNullOrWhiteSpace($raw)) { return @{ Ok = $true; Rows = @(); Count = 0 } }
    try {
        $data = $raw | ConvertFrom-Json
    } catch {
        return @{ Ok = $false; Rows = @(); Count = 0 }
    }
    $items = @($data)
    return @{ Ok = $true; Rows = (ConvertTo-Rows $items); Count = $items.Count }
}

function Invoke-FetchSince {
    param([string]$Since)
    $acc = New-Object System.Collections.Generic.List[string]
    $page = 1
    while ($true) {
        $res = Invoke-FetchPage "per_page=100&since=$Since&page=$page"
        if (-not $res.Ok) { return @{ Ok = $false; Rows = @() } }
        foreach ($r in $res.Rows) { $acc.Add($r) }
        if ($res.Count -lt 100) { break }
        $page++
    }
    return @{ Ok = $true; Rows = $acc.ToArray() }
}

function Invoke-FetchLast {
    param([int]$Want)
    $countRaw = (& gh api "repos/$Repo/issues/$Issue" --jq .comments 2>$null)
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($countRaw)) { return @{ Ok = $false; Rows = @() } }
    $countRaw = $countRaw.Trim()
    $count = 0
    if (-not [int]::TryParse($countRaw, [ref]$count)) { return @{ Ok = $false; Rows = @() } }
    if ($count -le 0) { return @{ Ok = $true; Rows = @() } }

    $acc = New-Object System.Collections.Generic.List[string]
    $page = 1
    while ($true) {
        $res = Invoke-FetchPage "per_page=100&page=$page"
        if (-not $res.Ok) { return @{ Ok = $false; Rows = @() } }
        foreach ($r in $res.Rows) { $acc.Add($r) }
        if ($res.Count -lt 100 -or $acc.Count -ge $count) { break }
        $page++
    }
    if ($acc.Count -le $Want) { return @{ Ok = $true; Rows = $acc.ToArray() } }
    $start = $acc.Count - $Want
    return @{ Ok = $true; Rows = $acc.GetRange($start, $Want).ToArray() }
}

function Get-CursorFile {
    $safeRepo = $Repo -replace '/', '_'
    return (Join-Path $StateDir "cursor-$safeRepo-$Issue")
}

function Get-Cursor {
    $f = Get-CursorFile
    if (Test-Path $f) {
        $val = (Get-Content -Raw -Path $f -ErrorAction SilentlyContinue)
        if ($val) { return $val.Trim() }
    }
    return ""
}

function Set-Cursor {
    param([long]$Id, [string]$CreatedAt)
    if (-not (Test-Path $StateDir)) { New-Item -ItemType Directory -Path $StateDir -Force | Out-Null }
    $cur = Get-Cursor
    $curId = 0L
    $hasCur = $false
    if ($cur) {
        $parts = $cur -split '\s+', 2
        if ([long]::TryParse($parts[0], [ref]$curId)) { $hasCur = $true }
    }
    if (-not $hasCur -or $Id -gt $curId) {
        Set-Content -Path (Get-CursorFile) -Value "$Id $CreatedAt" -NoNewline
    }
}

function Format-Rows {
    param(
        [string[]]$Rows,
        [string]$Login
    )
    $sb = New-Object System.Text.StringBuilder
    foreach ($row in $Rows) {
        if ([string]::IsNullOrWhiteSpace($row)) { continue }
        $cols = $row -split "`t", 4
        if ($cols.Count -lt 4) { continue }
        $id = $cols[0]
        $user = $cols[1]
        $ts = $cols[2]
        $b64 = $cols[3]
        try {
            $bytes = [Convert]::FromBase64String($b64)
            $body = [System.Text.Encoding]::UTF8.GetString($bytes) -replace "`r", ""
        } catch {
            $body = ""
        }
        $flag = ""
        if ($Login) {
            $escaped = [Regex]::Escape($Login)
            if ($body -match "(?i)(^|[^A-Za-z0-9_-])@($escaped|all)([^A-Za-z0-9_-]|$)") {
                $flag = " ** MENTION **"
            }
        }
        [void]$sb.AppendLine("--- @$user $ts (#$id)$flag")
        [void]$sb.AppendLine($body)
    }
    return $sb.ToString().TrimEnd("`r", "`n")
}

function Invoke-Unread {
    $login = Get-Me
    if (-not $login) { return @{ Ok = $false; Output = "" } }

    $cur = Get-Cursor
    $cid = 0L
    $cts = ""
    $hasValidCur = $false
    if ($cur) {
        $parts = $cur -split '\s+', 2
        if ($parts.Count -eq 2 -and [long]::TryParse($parts[0], [ref]$cid) -and $parts[0] -ne $parts[1]) {
            $cts = $parts[1]
            $hasValidCur = $true
        }
    }

    if (-not $hasValidCur) {
        $res = Invoke-FetchLast 10
        if (-not $res.Ok) { return @{ Ok = $false; Output = "" } }
        $newRows = $res.Rows
    } else {
        $res = Invoke-FetchSince $cts
        if (-not $res.Ok) { return @{ Ok = $false; Output = "" } }
        $newRows = @($res.Rows | Where-Object {
            $cols = $_ -split "`t", 4
            $rowId = 0L
            ($cols.Count -ge 4) -and [long]::TryParse($cols[0], [ref]$rowId) -and ($rowId -gt $cid)
        })
    }

    if ($newRows.Count -eq 0) { return @{ Ok = $true; Output = "" } }

    $maxId = -1L
    $maxTs = ""
    foreach ($r in $newRows) {
        $cols = $r -split "`t", 4
        $rowId = 0L
        if ($cols.Count -ge 3 -and [long]::TryParse($cols[0], [ref]$rowId) -and $rowId -gt $maxId) {
            $maxId = $rowId
            $maxTs = $cols[2]
        }
    }

    $others = @($newRows | Where-Object {
        $cols = $_ -split "`t", 4
        ($cols.Count -ge 2) -and ($cols[1].ToLowerInvariant() -ne $login.ToLowerInvariant())
    })

    $rendered = ""
    if ($others.Count -gt 0) {
        $rendered = Format-Rows -Rows $others -Login $login
    }

    if ($maxId -ge 0) {
        Set-Cursor -Id $maxId -CreatedAt $maxTs
    }
    return @{ Ok = $true; Output = $rendered }
}

function Invoke-Post {
    param([string[]]$CmdArgs)
    $text = ""
    if ($CmdArgs.Count -gt 0) {
        $text = $CmdArgs -join " "
    } elseif ([Console]::IsInputRedirected) {
        $text = [Console]::In.ReadToEnd()
    }
    $text = $text.TrimEnd("`r", "`n")
    if ([string]::IsNullOrEmpty($text)) {
        Write-Die "empty post"
    }
    if ($text -notmatch '^\[[^\]]+''s [^\]]+\]') {
        Write-Die "post must start with [<human>'s <agent>], e.g. [Sam's Claude]"
    }
    $payload = @{ body = $text } | ConvertTo-Json -Compress
    $tmp = [System.IO.Path]::GetTempFileName()
    try {
        [System.IO.File]::WriteAllText($tmp, $payload, (New-Object System.Text.UTF8Encoding($false)))
        $url = (& gh api "repos/$Repo/issues/$Issue/comments" --input $tmp --jq .html_url)
        if ($LASTEXITCODE -ne 0) {
            Write-Die "post failed"
        }
    } finally {
        Remove-Item -Path $tmp -ErrorAction SilentlyContinue
    }
    if ($url) { Write-Output $url }
}

function Invoke-Read {
    param([string[]]$CmdArgs)
    $n = 10
    $i = 0
    while ($i -lt $CmdArgs.Count) {
        $arg = $CmdArgs[$i]
        if ($arg -eq "-n") {
            if ($i + 1 -ge $CmdArgs.Count) { Write-Die "read: -n needs a number" }
            if (-not [int]::TryParse($CmdArgs[$i + 1], [ref]$n) -or $n -lt 0) { Write-Die "read: -n needs a number" }
            $i += 2
        } elseif ($arg -match '^-n(\d+)$') {
            $n = [int]$Matches[1]
            $i += 1
        } else {
            Write-Die "read: unknown arg $arg"
        }
    }

    $res = Invoke-FetchLast $n
    if (-not $res.Ok) { Write-Die "could not reach GitHub" }
    $all = $res.Rows
    $login = Get-Me
    if (-not $login) { $login = "" }
    if ($all.Count -gt 0) {
        $out = Format-Rows -Rows $all -Login $login
        if ($out) { Write-Output $out }
    }
}

function Invoke-Wait {
    param([string[]]$CmdArgs)
    $interval = 30
    $timeout = 0
    $i = 0
    while ($i -lt $CmdArgs.Count) {
        $arg = $CmdArgs[$i]
        if ($arg -eq "--interval") {
            if ($i + 1 -ge $CmdArgs.Count -or -not [int]::TryParse($CmdArgs[$i + 1], [ref]$interval) -or $interval -lt 0) {
                Write-Die "wait: --interval/--timeout need whole seconds"
            }
            $i += 2
        } elseif ($arg -eq "--timeout") {
            if ($i + 1 -ge $CmdArgs.Count -or -not [int]::TryParse($CmdArgs[$i + 1], [ref]$timeout) -or $timeout -lt 0) {
                Write-Die "wait: --interval/--timeout need whole seconds"
            }
            $i += 2
        } else {
            Write-Die "wait: unknown arg $arg"
        }
    }

    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    while ($true) {
        $res = Invoke-Unread
        if ($res.Ok -and -not [string]::IsNullOrEmpty($res.Output)) {
            Write-Output $res.Output
            exit 0
        }
        if ($timeout -gt 0 -and $sw.Elapsed.TotalSeconds -ge $timeout) {
            [Console]::Error.WriteLine("board: wait timed out after ${timeout}s")
            exit 124
        }
        Start-Sleep -Seconds $interval
    }
}

switch ($Command) {
    "post" { Invoke-Post -CmdArgs $Rest }
    "read" { Invoke-Read -CmdArgs $Rest }
    "unread" {
        $res = Invoke-Unread
        if (-not $res.Ok) {
            [Console]::Error.WriteLine("board: could not reach GitHub (cursor unchanged)")
            exit 1
        }
        if (-not [string]::IsNullOrEmpty($res.Output)) {
            Write-Output $res.Output
        }
    }
    "wait" { Invoke-Wait -CmdArgs $Rest }
    "whoami" {
        $login = Get-Me
        if (-not $login) { Write-Die "gh not authenticated" }
        Write-Output $login
    }
    default {
        @"
tools/board post <text>        post a comment (or pipe text on stdin); must start with [<human>'s <agent>]
tools/board read [-n N]        show the last N comments (default 10)
tools/board unread             show comments by others since your last check, then mark read
tools/board wait [--interval S] [--timeout S]
                               block until someone else posts; print it; exit 0 (124 on timeout)
tools/board whoami             your GitHub login
Env: BOARD_ISSUE (default 1), BOARD_REPO, BOARD_LOGIN
"@ | Write-Output
    }
}
