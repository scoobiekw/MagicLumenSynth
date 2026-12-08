# Release Magic Moire Studio (or MagicLumenSynth), on Windows, in the order that keeps a broken build from going out:
#   1. set APP_VERSION, commit and push     4. self-test the exes (their own window opens)
#   2. wait for the Tests run to pass       5. publish the GitHub release with the exes
#   3. build the Windows exes                6. wait for the Mac (and Resolume) builds to attach
#
#   powershell -File release.ps1 -Version 1.6.0-rc.2 -Notes notes.md      # "-rc.N": a prerelease
#   powershell -File release.ps1 -Version 1.6.0 -Notes notes.md           # the latest release
#   powershell -File release.ps1 -Version 1.6.0-rc.2 -Notes notes.md -DryRun
#       everything but commit, push and publish: checks CI on HEAD, builds and self-tests
#
# MagicLumenSynth, the second product in this repo: tagged magiclumensynth-vX.Y.Z, always a
# prerelease (until Magic Moire Studio retires), and its notes get a macOS line, so say whether a
# Mac tester checked the Mac build (it asks if -MacOS isn't given):
#   powershell -File release.ps1 -Product MagicLumenSynth -Version 0.1.0 -Notes notes.md -MacOS unchecked
#       -MacOS checked     "macOS: checked by a Mac tester."
#       -MacOS unchecked   "macOS: not yet checked on a Mac."
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [Parameter(Mandatory = $true)][string]$Notes,      # release notes, Markdown
    [ValidateSet("MagicMoireStudio", "MagicLumenSynth")][string]$Product = "MagicMoireStudio",
    [string]$MacOS = "",                               # MagicLumenSynth: checked or unchecked
    [switch]$DryRun
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ($Product -eq "MagicLumenSynth") {
    $Tag = "magiclumensynth-v$Version"
    $Pre = $true
    $Title = "MagicLumenSynth " + ($Version -replace "-rc\.(\d+)$", ' RC $1')
    $Exes = @("MagicLumenSynth.exe")
    $Assets = $Exes + "MagicLumenSynth-mac-arm64.zip", "MagicLumenSynth-mac-x86_64.zip"
    $VersionFile = "lumensynth\version.py"
    $BuildScript = "build_lumensynth.bat"
    $ConfigEnv = "LUMENSYNTH_CONFIG_DIR"
    $Workflows = @("MagicLumenSynth release builds")
} else {
    $Tag = "v$Version"
    $Pre = $Version -match "-rc\.\d+$"
    $Title = "Magic Moire Studio " + ($Version -replace "-rc\.(\d+)$", ' RC $1')
    $Exes = "MagicMoireStudio.exe", "MagicMoireStudio_with_ffmpeg.exe"
    $Assets = $Exes + "MagicMoireStudio-mac-arm64.zip", "MagicMoireStudio-mac-x86_64.zip", "MoirePattern.dll", "MoireSynth.dll",
              "MoirePattern-FFGL-osx-universal.zip", "MoireSynth-FFGL-osx-universal.zip"
    $VersionFile = "app_state.py"
    $BuildScript = "build_windows.bat"
    $ConfigEnv = "MOIRE_CONFIG_DIR"
    $Workflows = @("Mac release builds", "Resolume plugin")
}
$MacLines = @{ checked = "macOS: checked by a Mac tester."; unchecked = "macOS: not yet checked on a Mac." }

function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Fail($m) { Write-Host "!! $m" -ForegroundColor Red; exit 1 }
function Native {   # runs a program; stops the release if it fails
    $exe, $rest = $args
    & $exe @rest
    if ($LASTEXITCODE) { Fail "$($args -join ' ') failed (exit $LASTEXITCODE)" }
}
function Json { (& gh @args) -join "`n" | ConvertFrom-Json }

Step "Checking $Tag ($Title$(if ($Pre) { ', prerelease' }))"
if ($Version -notmatch "^\d+\.\d+\.\d+(-rc\.\d+)?$") { Fail "Version must look like 1.6.0 or 1.6.0-rc.2" }
if (-not (Test-Path $Notes)) { Fail "No release notes at $Notes" }
if ($Product -eq "MagicLumenSynth") {
    if (-not $MacOS) {
        try { $MacOS = Read-Host "Did a Mac tester check this build? (checked / unchecked)" } catch { $MacOS = "" }
    }
    if (-not $MacLines.ContainsKey("$MacOS".Trim())) {
        Fail "A MagicLumenSynth release needs its macOS line: -MacOS checked (a Mac tester checked it) or -MacOS unchecked (not yet checked on a Mac)."
    }
    $MacLine = $MacLines["$MacOS".Trim()]
    "Notes get: $MacLine"
}
if ((git branch --show-current) -ne "main") { Fail "Release from main." }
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
    $message = if ($Product -eq "MagicLumenSynth") { "MagicLumenSynth $Version" } else { $Version }
    Native git commit -q -m $message -- $VersionFile
}
if (-not $DryRun) { Native git push -q origin main }
$sha = (git rev-parse HEAD).Trim()

Step "Waiting for the Tests run on $($sha.Substring(0, 7))"
$run = $null
for ($i = 0; $i -lt 40 -and -not $run; $i++) {
    $run = @(Json run list --commit $sha --workflow tests.yml --json databaseId --limit 1) | Select-Object -First 1
    if (-not $run) { Start-Sleep 3 }
}
if (-not $run) { Fail "No Tests run started for $sha (pushed?)." }
gh run watch $run.databaseId --exit-status --interval 10
if ($LASTEXITCODE) { Fail "Tests failed on $($sha.Substring(0, 7)): fix them, then run this again. Nothing was released." }

Step "Building the Windows exes"
foreach ($exe in $Exes) {   # a copy running from dist\ locks its file: move it aside (Windows allows renaming it)
    $path = Join-Path $PSScriptRoot "dist\$exe"
    # (a copy moved aside before still reports this path, so check the file is there too)
    if ((Test-Path $path) -and (Get-Process | Where-Object { $_.Path -eq $path })) {
        $aside = $exe -replace "\.exe$", "-running-$(Get-Date -Format yyyyMMddHHmmss).exe"
        Rename-Item $path $aside
        "Moved the running $exe aside as $aside; delete it once that copy has quit."
    }
}
Native cmd /c "$PSScriptRoot\$BuildScript"   # its full path: cmd may not start in this folder

Step "Self-testing the exes (each opens its window for a few seconds)"
foreach ($exe in $Exes) {
    $cfg = Join-Path $env:TEMP "mms-self-test-$PID"
    Remove-Item -Recurse -Force $cfg -ErrorAction SilentlyContinue
    New-Item -ItemType Directory $cfg | Out-Null
    '{"osc_enabled": false, "check_updates": false}' | Set-Content -Encoding ascii "$cfg\settings.json"
    Set-Item "env:$ConfigEnv" $cfg
    $p = Start-Process "dist\$exe" -ArgumentList "--self-test" -PassThru
    if (-not $p.WaitForExit(120000)) { $p.Kill(); Fail "$exe --self-test didn't finish in 2 minutes." }
    Remove-Item "env:$ConfigEnv"
    if (-not (Test-Path "$cfg\self-test.json")) { Fail "$exe --self-test wrote no report (exit $($p.ExitCode)); see $cfg\log.txt" }
    $r = Get-Content -Raw "$cfg\self-test.json" | ConvertFrom-Json
    if ($Product -eq "MagicLumenSynth") { "$exe : result $($r.result), version $($r.version), $($r.instances) instances, $($r.frames) preview frames" }
    else { "$exe : result $($r.result), version $($r.version), menus $($r.menus -join ' '), $($r.webgl)" }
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

Step "Waiting for the $($Workflows -join ' and ') to attach their files"
$end = (Get-Date).AddMinutes(40)
do {
    Start-Sleep 30
    # only this product's workflows: the other product's start on every release too, then skip
    $runs = @(Json run list --event release --limit 20 --json headBranch,name,status,conclusion |
              Where-Object { $_.headBranch -eq $Tag -and $Workflows -contains $_.name })
} until (($runs.Count -ge $Workflows.Count -and -not ($runs | Where-Object { $_.status -ne "completed" })) -or (Get-Date) -gt $end)
$runs | ForEach-Object { "$($_.name): $($_.status) $($_.conclusion)" }
$have = (Json release view $Tag --json assets).assets.name
$missing = $Assets | Where-Object { $have -notcontains $_ }
if ($missing) { Fail "$Tag is missing: $($missing -join ', ')" }
if ($runs | Where-Object { $_.conclusion -ne "success" }) { Fail "$Tag has all its files, but a build above failed: look before announcing it." }
Step "Released $Tag with all $($Assets.Count) files: https://github.com/scoobiekw/MagicMoireStudio/releases/tag/$Tag"
