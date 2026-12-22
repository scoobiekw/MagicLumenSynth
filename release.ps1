# Release MagicLumenSynth, on Windows, in the order that keeps a broken build from going out:
#   1. set APP_VERSION, commit and push     4. self-test the exe (its own window opens)
#   2. wait for the Tests run to pass       5. publish the GitHub release with the exe
#   3. build the Windows exe                6. wait for the Mac builds to attach
#
# Tagged magiclumensynth-vX.Y.Z, a full release marked latest (an -rc.N one a prerelease), and its notes get a macOS line, so say
# whether a Mac tester checked the Mac build (it asks if -MacOS isn't given):
#   powershell -File release.ps1 -Version 0.2.0 -Notes notes.md -MacOS unchecked
#       -MacOS checked     "macOS: checked by a Mac tester."
#       -MacOS unchecked   "macOS: not yet checked on a Mac."
#   powershell -File release.ps1 -Version 0.2.0 -Notes notes.md -MacOS unchecked -DryRun
#       everything but commit, push and publish: checks CI on HEAD, builds and self-tests
#   powershell -File release.ps1 -Version 0.2.0 -Notes notes.md -MacOS unchecked -WaitOnly
#       for a release already published: only step 6, wait for the Mac builds and check its files
#   powershell -File release.ps1 -DraftNotes [-Notes notes.md]
#       drafts notes from the PRs merged since the last release (tools\release_notes.py), then stops;
#       give -Notes for a file: PowerShell 5.1 garbles non-ASCII text redirected with >
[CmdletBinding(DefaultParameterSetName = "Release")]
param(
    [Parameter(Mandatory = $true, ParameterSetName = "Release")][string]$Version,
    [Parameter(Mandatory = $true, ParameterSetName = "Release")][Parameter(ParameterSetName = "Draft")]
    [string]$Notes,                                    # release notes, Markdown
    [Parameter(Mandatory = $true, ParameterSetName = "Draft")][switch]$DraftNotes,
    [string]$MacOS = "",                               # checked or unchecked
    [switch]$DryRun,
    [switch]$WaitOnly
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ($DraftNotes) {   # the Python launcher, as build_lumensynth.bat uses
    if ($Notes) { & py -3 tools\release_notes.py --out $Notes } else { & py -3 tools\release_notes.py }
    exit $LASTEXITCODE
}
$Tag = "magiclumensynth-v$Version"
$Pre = $Version -match "-rc\.\d+$"      # a release candidate is a prerelease; the rest are full releases, marked latest
$Title = "MagicLumenSynth " + ($Version -replace "-rc\.(\d+)$", ' RC $1')
$Exes = @("MagicLumenSynth.exe")
$Assets = $Exes + "MagicLumenSynth-mac-arm64.zip", "MagicLumenSynth-mac-x86_64.zip"
$VersionFile = "lumensynth\version.py"
$BuildScript = "build_lumensynth.bat"
$ConfigEnv = "LUMENSYNTH_CONFIG_DIR"
$Workflows = @("MagicLumenSynth release builds")
$MacLines = @{ checked = "macOS: checked by a Mac tester."; unchecked = "macOS: not yet checked on a Mac." }

function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Fail($m) { Unlock; Write-Host "!! $m" -ForegroundColor Red; exit 1 }
# The release lock (tools\merge_when_green.py): held from the push until the Tests run ends, so a merge
# can't cancel that run. In the git folder every worktree of this clone shares; merge_when_green leaves
# one behind alone once its process is gone.
$LockFile = $null
function Unlock { if ($script:LockFile) { Remove-Item -Force $script:LockFile -ErrorAction SilentlyContinue; $script:LockFile = $null } }
function Native {   # runs a program; stops the release if it fails
    $exe, $rest = $args
    & $exe @rest
    if ($LASTEXITCODE) { Fail "$($args -join ' ') failed (exit $LASTEXITCODE)" }
}
# Quote a list of --json fields: unquoted, a,b,c is a PowerShell array and reaches gh as separate arguments.
# Windows PowerShell 5.1's ConvertFrom-Json passes a JSON array on as ONE object, so a Where-Object
# after it would test the whole list at once and match nothing; ForEach-Object unrolls it.
function Json { (& gh @args) -join "`n" | ConvertFrom-Json | ForEach-Object { $_ } }
function WaitForBuilds {
    Step "Waiting for the $($Workflows -join ' and ') to attach their files"
    $end = (Get-Date).AddMinutes(40)
    while ($true) {
        $runs = @(Json run list --event release --limit 20 --json "headBranch,name,status,conclusion" |
                  Where-Object { $_.headBranch -eq $Tag -and $Workflows -contains $_.name })
        if ($runs.Count -ge $Workflows.Count -and -not ($runs | Where-Object { $_.status -ne "completed" })) { break }
        if ((Get-Date) -gt $end) { Fail "The $($Workflows -join ' and ') didn't finish in 40 minutes: see gh run list --event release." }
        Start-Sleep 30
    }
    $runs | ForEach-Object { "$($_.name): $($_.status) $($_.conclusion)" }
    $have = (Json release view $Tag --json assets).assets.name
    $missing = $Assets | Where-Object { $have -notcontains $_ }
    if ($missing) { Fail "$Tag is missing: $($missing -join ', ')" }
    if ($runs | Where-Object { $_.conclusion -ne "success" }) { Fail "$Tag has all its files, but a build above failed: look before announcing it." }
    Step "Released $Tag with all $($Assets.Count) files: https://github.com/scoobiekw/MagicLumenSynth/releases/tag/$Tag"
}

if ($WaitOnly) { WaitForBuilds; exit 0 }

Step "Checking $Tag ($Title$(if ($Pre) { ', prerelease' }))"
if ($Version -notmatch "^\d+\.\d+\.\d+(-rc\.\d+)?$") { Fail "Version must look like 0.2.0 or 0.2.0-rc.2" }
if (-not (Test-Path $Notes)) { Fail "No release notes at $Notes" }
if (-not $MacOS) {
    try { $MacOS = Read-Host "Did a Mac tester check this build? (checked / unchecked)" } catch { $MacOS = "" }
}
if (-not $MacLines.ContainsKey("$MacOS".Trim())) {
    Fail "A MagicLumenSynth release needs its macOS line: -MacOS checked (a Mac tester checked it) or -MacOS unchecked (not yet checked on a Mac)."
}
$MacLine = $MacLines["$MacOS".Trim()]
"Notes get: $MacLine"
if ((git branch --show-current) -ne "main") { Fail "Release from main." }
# Level with origin/main (#233): a main that's behind fails only at the push, after the version commit;
# one that's ahead would release unpushed work.
Native git fetch -q origin
$behind, $ahead = "$(Native git rev-list --left-right --count origin/main...HEAD)".Trim() -split "\s+"
if ([int]$ahead) { Fail "main has commits not on origin/main:`n$(git log --oneline origin/main..HEAD | Out-String)" }
if ([int]$behind) { Fail "main is behind origin/main by $behind commit(s): git pull --ff-only first." }
if (-not $DryRun -and (git status --porcelain)) { Fail "Commit or stash your changes first:`n$(git status --short | Out-String)" }
$ErrorActionPreference = "Continue"   # PowerShell 5.1 stops on a program's error output when it's redirected
gh release view $Tag 2>&1 | Out-Null
$released = $LASTEXITCODE -eq 0
$ErrorActionPreference = "Stop"
if ($released) { Fail "$Tag is already released." }

Step "Version"
$state = [IO.File]::ReadAllText("$PSScriptRoot\$VersionFile")
$current = [regex]::Match($state, '(?m)^APP_VERSION = "([^"]+)"').Groups[1].Value
if ($current -eq $Version) { "APP_VERSION is already $Version." }
elseif ($DryRun) { "Would set APP_VERSION $current -> $Version, commit and push (dry run: building $current)." }
else {
    $state = [regex]::Replace($state, '(?m)^APP_VERSION = "[^"]+"', "APP_VERSION = `"$Version`"")
    [IO.File]::WriteAllText("$PSScriptRoot\$VersionFile", $state, (New-Object Text.UTF8Encoding $false))
    $message = "MagicLumenSynth $Version"
    Native git commit -q -m $message -- $VersionFile
}
if (-not $DryRun) {
    $LockFile = Join-Path "$(Native git rev-parse --path-format=absolute --git-common-dir)".Trim() "release.lock"
    [IO.File]::WriteAllText($LockFile, (@{pid = $PID; version = $Version;
        started = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()} | ConvertTo-Json -Compress))
    Native git push -q origin main
}
$sha = (git rev-parse HEAD).Trim()

Step "Waiting for the Tests run on $($sha.Substring(0, 7))"
$run = $null
for ($i = 0; $i -lt 40 -and -not $run; $i++) {
    $run = @(Json run list --commit $sha --workflow tests.yml --json databaseId --limit 1) | Select-Object -First 1
    if (-not $run) { Start-Sleep 3 }
}
if (-not $run) { Fail "No Tests run started for $sha (pushed?)." }
gh run watch $run.databaseId --exit-status --interval 10
if ($LASTEXITCODE) {
    $short = $sha.Substring(0, 7)
    $conclusion = (Json run view $run.databaseId --json conclusion).conclusion
    if ($conclusion -eq "failure") { Fail "Tests failed on ${short}: fix them, then run this again. Nothing was released." }
    if ($conclusion -ne "cancelled") {
        $how = if ($conclusion) { "ended $conclusion" } else { "is still going, but watching it broke off" }
        Fail "The Tests run on $short (run $($run.databaseId)) ${how}: see gh run view $($run.databaseId). Nothing was released."
    }
    # Not failed tests: Tests cancels a branch's older run when a newer commit lands on it (its
    # concurrency group), so a PR merged on top of the version commit cancels the release's run.
    Native git fetch -q origin
    $newest = "$(Native git rev-parse origin/main)".Trim()
    if ($newest -ne $sha) {
        $subject = "$(Native git log -1 --format=%s $newest)".Trim()
        Fail ("The Tests run on $short was cancelled, not failed: a newer commit landed on main, " +
              "$($newest.Substring(0, 7)) ($subject), and GitHub cancelled the older run. No test failed. " +
              "Nothing was released. Run the release again: git pull --ff-only, then the same release.ps1 " +
              "command; it tests and releases main's new head.")
    }
    Fail "The Tests run on $short (run $($run.databaseId)) was cancelled, not failed, and main hasn't moved since. Nothing was released. Run the release again."
}
Unlock

Step "Building the Windows exe"
$env:LUMENSYNTH_RELEASE = "1"            # not a local build (lumensynth\devices.py)
try {
    Native cmd /c "$PSScriptRoot\$BuildScript"   # its full path: cmd may not start in this folder; it moves a copy running from dist\ aside
} finally {
    Remove-Item Env:LUMENSYNTH_RELEASE   # a build by hand in this window afterwards is a local one
}

Step "Self-testing the exe (it opens its window for a few seconds)"
foreach ($exe in $Exes) {
    $cfg = Join-Path $env:TEMP "lumensynth-self-test-$PID"
    Remove-Item -Recurse -Force $cfg -ErrorAction SilentlyContinue
    New-Item -ItemType Directory $cfg | Out-Null
    '{"osc_enabled": false, "check_updates": false}' | Set-Content -Encoding ascii "$cfg\settings.json"
    Set-Item "env:$ConfigEnv" $cfg
    $p = Start-Process "dist\$exe" -ArgumentList "--self-test" -PassThru
    if (-not $p.WaitForExit(180000)) { $p.Kill(); Fail "$exe --self-test didn't finish in 3 minutes." }
    Remove-Item "env:$ConfigEnv"
    if (-not (Test-Path "$cfg\self-test.json")) { Fail "$exe --self-test wrote no report (exit $($p.ExitCode)); see $cfg\log.txt" }
    $r = Get-Content -Raw "$cfg\self-test.json" | ConvertFrom-Json
    "$exe : result $($r.result), version $($r.version), $($r.instances) instances, $($r.frames) preview frames, graph walk $($r.graph_walk)"
    if ($r.result -ne 0) { Fail "$exe failed its self-test: $cfg\self-test.json" }
    $built = if ($DryRun) { $current } else { $Version }
    if ($r.version -ne $built) { Fail "$exe reports version $($r.version), not $built." }
    Remove-Item -Recurse -Force $cfg
}

$notesFile = $Notes
if ($MacLine) {   # the notes as written, then the macOS line
    $notesFile = Join-Path $env:TEMP "release-notes-$PID.md"
    [IO.File]::WriteAllText($notesFile, ([IO.File]::ReadAllText((Resolve-Path $Notes)).TrimEnd() + "`n`n$MacLine`n"),
                            (New-Object Text.UTF8Encoding $false))
}
$create = @("release", "create", $Tag, "--target", $sha, "--title", $Title, "--notes-file", $notesFile,
            $(if ($Pre) { "--prerelease" } else { "--latest" })) + ($Exes | ForEach-Object { "dist\$_" })
if ($DryRun) {
    Step "Dry run: would now run"
    "gh $($create -join ' ')"
    "then wait for $($Workflows -join ' and ') and check $Tag has: $($Assets -join ', ')"
    if ($MacLine) { "with these notes ($notesFile):"; Get-Content $notesFile }
    exit 0
}

Step "Publishing $Tag"
Native gh @create

WaitForBuilds
