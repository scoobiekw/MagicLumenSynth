# Release Magic Moire Studio, on Windows, in the order that keeps a broken build from going out:
#   1. set APP_VERSION, commit and push     4. self-test both exes (their own window opens)
#   2. wait for the Tests run to pass       5. publish the GitHub release with the exes
#   3. build the Windows exes                6. wait for the Mac and Resolume builds to attach
#
#   powershell -File release.ps1 -Version 1.6.0-rc.2 -Notes notes.md      # "-rc.N": a prerelease
#   powershell -File release.ps1 -Version 1.6.0 -Notes notes.md           # the latest release
#   powershell -File release.ps1 -Version 1.6.0-rc.2 -Notes notes.md -DryRun
#       everything but commit, push and publish: checks CI on HEAD, builds and self-tests
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [Parameter(Mandatory = $true)][string]$Notes,      # release notes, Markdown
    [switch]$DryRun
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$Tag = "v$Version"
$Pre = $Version -match "-rc\.\d+$"
$Title = "Magic Moire Studio " + ($Version -replace "-rc\.(\d+)$", ' RC $1')
$Exes = "MagicMoireStudio.exe", "MagicMoireStudio_with_ffmpeg.exe"
$Assets = $Exes + "MagicMoireStudio-mac-arm64.zip", "MagicMoireStudio-mac-x86_64.zip", "MoirePattern.dll", "MoireSynth.dll",
          "MoirePattern-FFGL-osx-universal.zip", "MoireSynth-FFGL-osx-universal.zip"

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
if ((git branch --show-current) -ne "main") { Fail "Release from main." }
if (-not $DryRun -and (git status --porcelain)) { Fail "Commit or stash your changes first:`n$(git status --short | Out-String)" }
$ErrorActionPreference = "Continue"   # PowerShell 5.1 stops on a program's error output when it's redirected
gh release view $Tag 2>&1 | Out-Null
$released = $LASTEXITCODE -eq 0
$ErrorActionPreference = "Stop"
if ($released) { Fail "$Tag is already released." }

Step "Version"
$state = [IO.File]::ReadAllText("$PSScriptRoot\app_state.py")
$current = [regex]::Match($state, '(?m)^APP_VERSION = "([^"]+)"').Groups[1].Value
if ($current -eq $Version) { "APP_VERSION is already $Version." }
elseif ($DryRun) { "Would set APP_VERSION $current -> $Version, commit and push (dry run: building $current)." }
else {
    $state = [regex]::Replace($state, '(?m)^APP_VERSION = "[^"]+"', "APP_VERSION = `"$Version`"")
    [IO.File]::WriteAllText("$PSScriptRoot\app_state.py", $state, (New-Object Text.UTF8Encoding $false))
    Native git commit -q -m $Version -- app_state.py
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
Native cmd /c "$PSScriptRoot\build_windows.bat"   # its full path: cmd may not start in this folder

Step "Self-testing the exes (each opens its window for a few seconds)"
foreach ($exe in $Exes) {
    $cfg = Join-Path $env:TEMP "mms-self-test-$PID"
    Remove-Item -Recurse -Force $cfg -ErrorAction SilentlyContinue
    New-Item -ItemType Directory $cfg | Out-Null
    '{"osc_enabled": false, "check_updates": false}' | Set-Content -Encoding ascii "$cfg\settings.json"
    $env:MOIRE_CONFIG_DIR = $cfg
    $p = Start-Process "dist\$exe" -ArgumentList "--self-test" -PassThru
    if (-not $p.WaitForExit(120000)) { $p.Kill(); Fail "$exe --self-test didn't finish in 2 minutes." }
    $env:MOIRE_CONFIG_DIR = $null
    if (-not (Test-Path "$cfg\self-test.json")) { Fail "$exe --self-test wrote no report (exit $($p.ExitCode)); see $cfg\log.txt" }
    $r = Get-Content -Raw "$cfg\self-test.json" | ConvertFrom-Json
    "$exe : result $($r.result), version $($r.version), menus $($r.menus -join ' '), $($r.webgl)"
    if ($r.result -ne 0) { Fail "$exe failed its self-test: $cfg\self-test.json" }
    $built = if ($DryRun) { $current } else { $Version }
    if ($r.version -ne $built) { Fail "$exe reports version $($r.version), not $built." }
    Remove-Item -Recurse -Force $cfg
}

$create = @("release", "create", $Tag, "--target", $sha, "--title", $Title, "--notes-file", $Notes,
            $(if ($Pre) { "--prerelease" } else { "--latest" })) + ($Exes | ForEach-Object { "dist\$_" })
if ($DryRun) { Step "Dry run: would now run"; "gh $($create -join ' ')"; exit 0 }

Step "Publishing $Tag"
Native gh @create

Step "Waiting for the Mac and Resolume builds to attach their files"
$end = (Get-Date).AddMinutes(40)
do {
    Start-Sleep 30
    $runs = @(Json run list --event release --limit 20 --json headBranch,name,status,conclusion | Where-Object { $_.headBranch -eq $Tag })
} until (($runs.Count -ge 2 -and -not ($runs | Where-Object { $_.status -ne "completed" })) -or (Get-Date) -gt $end)
$runs | ForEach-Object { "$($_.name): $($_.status) $($_.conclusion)" }
$have = (Json release view $Tag --json assets).assets.name
$missing = $Assets | Where-Object { $have -notcontains $_ }
if ($missing) { Fail "$Tag is missing: $($missing -join ', ')" }
if ($runs | Where-Object { $_.conclusion -ne "success" }) { Fail "$Tag has all its files, but a build above failed: look before announcing it." }
Step "Released $Tag with all $($Assets.Count) files: https://github.com/scoobiekw/MagicMoireStudio/releases/tag/$Tag"
