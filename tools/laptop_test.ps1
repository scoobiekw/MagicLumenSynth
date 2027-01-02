# Measure a show computer for docs/research/performance-review.md, step by step, and put the
# results in one zip on its desktop. It reads the app's log and patch and changes neither.
#
#   powershell -ExecutionPolicy Bypass -File laptop_test.ps1            # asks before each step
#   powershell ... -File laptop_test.ps1 -Patch "C:\path\show.json"     # another patch than the last one open
#   powershell ... -File laptop_test.ps1 -Only 4                        # one step, added to the results so far
#
# 1  The computer: processor, graphics card, power, displays.
# 2  The app's log: sources that didn't open during the last shows.
# 3  The graphics card's clocks while the app runs: hold still, then crossfade.
# 4  Where a frame's time goes (tools/fader_sweep.py), from a copy of this branch in a folder of its
#    own, with a Python environment of its own. It needs Python 3.12 and offers to install it.
# 5  The same with the patch's Full Screen on its display, then with its Viewers read back too. It covers that
#    display for about a minute, and uses what step 4 downloaded and the patch it measured.
# 6  The app itself, run from this branch with your own settings, while you play as at the show: how many
#    refreshes of its display each frame stayed up (logs\present.log). It needs step 4's Python.
# 7  The app playing itself (tools/play_itself.py), for about 11 minutes: start it and walk away. It runs a copy
#    of your settings at 30 fps with Full Screen's spare frame and then without, moves the crossfader, and
#    counts the late frames.
param(
    [string]$Patch = "",
    [int]$Still = 20,        # s held still in step 3
    [int]$Fade = 40,         # s of crossfades in step 3
    [string]$Out = "",       # the results folder (default: on the desktop)
    [string]$Work = (Join-Path $env:USERPROFILE "LumenSynth test files"),
    [int]$Only = 0,          # this step only
    [string]$Branch = "main",    # the branch whose code steps 4 to 7 download
    [string]$Root = "",      # the code is already here, in this folder: download nothing (tools/laptop_job.ps1)
    [string]$Settings = "",  # step 6: another settings folder than your own (a trial that leaves yours alone)
    [string[]]$AppArgs = @(),    # step 6: more arguments for the app
    [switch]$NoAsk           # no questions: every step, with the defaults
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"         # Invoke-WebRequest is many times slower with its bar
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Zip = "https://github.com/scoobiekw/MagicLumenSynth/archive/refs/heads/$Branch.zip"
if ($Settings) { $env:LUMENSYNTH_CONFIG_DIR = $Settings } else { $Settings = Join-Path $env:APPDATA "MagicLumenSynth" }
if (-not $Out) { $Out = Join-Path ([Environment]::GetFolderPath("Desktop")) "LumenSynth laptop test" }
New-Item -ItemType Directory -Force $Out | Out-Null
Start-Transcript -Path (Join-Path $Out "what happened.txt") -Append | Out-Null
$Problems = @()
$Log = $null                 # what the last program said, if it is the one that failed

function Write-Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Wait-Enter($text) { if (-not $NoAsk) { [void](Read-Host "$text, then press Enter") } }
function Test-Yes($text) { if ($NoAsk) { return $true }; return (Read-Host "$text [Y/n]") -notmatch "^\s*n" }
function Get-AppProcess { @(Get-Process | Where-Object { $_.ProcessName -match "^(MagicLumenSynth|tonight|laptop test)" }) }
function Invoke-Program($exe, $arguments, $log) {
    # Runs a program with everything it says on screen and in the transcript, errors too (Windows
    # PowerShell turns a program's error lines into errors of its own unless they are made text).
    $ErrorActionPreference = "Continue"
    & $exe @arguments 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $log | Out-Host
    $script:Ended = $LASTEXITCODE
    $script:Log = if ($LASTEXITCODE) { $log } else { $null }
}
function Invoke-Step($number, $name, $body) {
    # A step that fails says why and the next one still runs.
    if ($Only -and $Only -ne $number) { return }
    $name = "Step $number$(if ($number -le 7) { ' of 7' }): $name"
    Write-Step $name
    try { & $body } catch {
        Write-Host "This step stopped: $($_.Exception.Message)" -ForegroundColor Yellow
        $script:Problems += "${name}: $($_.Exception.Message)"
        if ($script:Log) { $script:Problems += @(Get-Content $script:Log -Tail 25); $script:Log = $null }
    }
}
function Update-Code {
    # This branch's code, downloaded afresh into the test's own folder: the folder it is in.
    if ($Root) { return (Resolve-Path $Root).Path }
    New-Item -ItemType Directory -Force $Work | Out-Null
    $code = Join-Path $Work "code"
    $file = Join-Path $Work "code.zip"
    Write-Host "Downloading the test..."
    Invoke-WebRequest $Zip -OutFile $file -UseBasicParsing
    if (Test-Path $code) { Remove-Item -Recurse -Force $code }
    Expand-Archive $file $code
    (Get-ChildItem $code -Directory | Select-Object -First 1).FullName
}
function Get-PresentSummary($lines) {
    # What the present log's lines add up to: the frames, the uneven ones, and the lines that had any.
    $frames = 0; $uneven = 0; $never = 0; $counted = 0; $with = 0
    foreach ($line in $lines) {
        if ($line -match ": (\d+) frames in [\d.]+ s, usually up \d+ refresh(es)?; (\d+) uneven .*?; (\d+) never shown") {
            $counted++
            $frames += [int]$Matches[1]; $uneven += [int]$Matches[3]; $never += [int]$Matches[4]
            if ([int]$Matches[3] -or [int]$Matches[4]) { $with++ }
        }
    }
    $share = if ($frames) { [math]::Round(100.0 * $uneven / $frames, 1) } else { 0 }
    "$frames frames counted in $counted lines of about 10 s: $uneven uneven ($share%), $never never shown; $with of the $counted lines had one"
}
function Get-AppSeconds { [double](Get-AppProcess | Measure-Object -Property CPU -Sum).Sum }
function Show-Phase($name, $seconds, $text) {
    # Counts a phase down, and notes when it ran and how much processor time the app used in it.
    Write-Host ""; Write-Host $text -ForegroundColor Green
    [console]::Beep(880, 250)
    $start = Get-Date
    $before = Get-AppSeconds
    for ($left = $seconds; $left -gt 0; $left--) { Write-Host -NoNewline "`r  $left s  "; Start-Sleep -Seconds 1 }
    $took = ((Get-Date) - $start).TotalSeconds
    $used = (Get-AppSeconds) - $before
    Write-Host "`r  done   "
    [pscustomobject]@{ phase = $name; start = $start.ToString("yyyy/MM/dd HH:mm:ss.fff")
        end = (Get-Date).ToString("yyyy/MM/dd HH:mm:ss.fff"); cores_used = [math]::Round($used / $took, 2) }
}

Write-Host "LumenSynth laptop test. Results go to: $Out"

Invoke-Step 1 "this computer" {
    $c = Get-CimInstance Win32_Processor | Select-Object -First 1
    $battery = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1
    $info = @("processor: $($c.Name)",
        "memory: $([math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)) GB",
        "power plan: $((powercfg /getactivescheme) -replace '^.*\((.*)\).*$', '$1')",
        "plugged in: $(if ($battery) { $battery.BatteryStatus -ne 1 } else { 'no battery' })")
    Get-CimInstance Win32_VideoController | ForEach-Object {
        $info += "graphics: $($_.Name), driver $($_.DriverVersion), " +
            "$($_.CurrentHorizontalResolution)x$($_.CurrentVerticalResolution) at $($_.CurrentRefreshRate) Hz"
    }
    $info | Out-File -Encoding utf8 (Join-Path $Out "computer.txt")
    $info | Out-Host
    if ($battery -and $battery.BatteryStatus -eq 1) {
        Write-Host "It is on battery, which slows it down." -ForegroundColor Yellow
        Wait-Enter "Plug it in"
    }
}

Invoke-Step 2 "the app's log from the show" {
    $logs = @(Get-ChildItem (Join-Path $Settings "logs\lumensynth.log*") -ErrorAction SilentlyContinue)
    if (-not $logs) { throw "no log found in $Settings\logs" }
    $to = Join-Path $Out "logs"
    New-Item -ItemType Directory -Force $to | Out-Null
    $logs | Copy-Item -Destination $to
    $found = @($logs | Sort-Object LastWriteTime |
        Select-String -Pattern "no camera|isn't answering|couldn't open" | ForEach-Object { $_.Line })
    $found | Out-File -Encoding utf8 (Join-Path $Out "sources that did not open.txt")
    Write-Host "$($logs.Count) log files copied, $($found.Count) lines about sources that didn't open."
    $found | Select-Object -Last 5 | Out-Host
}

Invoke-Step 3 "the graphics card while the app runs" {
    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if (-not $smi) { throw "nvidia-smi isn't on this computer, so the card's clocks can't be read" }
    Write-Host "Start the app as at the show: the show patch, Full Screen on, cameras and NDI connected."
    Wait-Enter "Get the picture running"
    $app = Get-AppProcess
    if (-not $app) { Write-Host "I can't see the app running. Carrying on anyway." -ForegroundColor Yellow }
    $app | ForEach-Object { Write-Host "app: $($_.Path)" }
    # Read from its output: a file it writes itself (-f) loses its last 15 seconds when it is stopped.
    $how = New-Object Diagnostics.ProcessStartInfo $smi.Source, ("--format=csv -lms 250 " +
        "--query-gpu=timestamp,pstate,clocks.gr,clocks.mem,utilization.gpu,power.draw,temperature.gpu")
    $how.RedirectStandardOutput = $true
    $how.UseShellExecute = $false
    $how.CreateNoWindow = $true
    $log = [Diagnostics.Process]::Start($how)
    $said = $log.StandardOutput.ReadToEndAsync()
    try {
        $phases = @(Show-Phase "still" $Still "Hands off: leave every fader alone for $Still seconds.")
        $phases += Show-Phase "fade" $Fade "Now move the crossfader slowly from end to end, over and over, for $Fade seconds."
    } finally { Stop-Process -Id $log.Id -ErrorAction SilentlyContinue }
    $said.Result | Out-File -Encoding utf8 (Join-Path $Out "gpu.csv")
    Write-Host "$(($said.Result.Trim() -split "`n").Count - 1) readings of the graphics card."
    $phases | Export-Csv -NoTypeInformation (Join-Path $Out "phases.csv")
    $phases | Format-Table -AutoSize | Out-Host
    if (-not $NoAsk) {
        Read-Host "When did it stutter? Type still, fading, both or no" |
            Out-File -Encoding utf8 (Join-Path $Out "stutter.txt")
    }
}

Invoke-Step 4 "where a frame's time goes" {
    Write-Host "This downloads what it needs the first time, then measures for a few minutes."
    if (-not (Test-Yes "Run it?")) { Write-Host "Skipped."; return }
    if (-not $NoAsk) {
        Wait-Enter "Close the app, and leave the cameras and NDI connected"
        while (Get-AppProcess) { Wait-Enter "The app is still running. Close it" }
    }
    if (-not $Patch) { $Patch = Join-Path $Settings "last_patch.json" }
    if (-not $NoAsk) {
        Write-Host "Patch to measure: $Patch"
        $other = (Read-Host "Press Enter to use it, or paste the path of the show patch").Trim().Trim('"')
        if ($other) { $Patch = $other }
    }
    if (-not (Test-Path -LiteralPath $Patch)) { throw "there is no patch at $Patch" }
    $measured = Join-Path $Out "patch measured.json"
    Copy-Item -LiteralPath $Patch $measured

    function Find-Python {
        @((Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"),
            (Join-Path $env:ProgramFiles "Python312\python.exe")) |
            Where-Object { Test-Path $_ } | Select-Object -First 1
    }
    $python = Find-Python
    if (-not $python) {
        if (-not (Test-Yes "Python 3.12 isn't installed. Install it now, for this user only?")) { throw "it needs Python 3.12" }
        Invoke-Program "winget" @("install", "-e", "--id", "Python.Python.3.12", "--scope", "user",
            "--accept-source-agreements", "--accept-package-agreements") (Join-Path $Out "install python.txt")
        $python = Find-Python
        if (-not $python) { throw "Python 3.12 didn't install" }
    }
    $root = Update-Code
    $venv = Join-Path $Work "python"
    $run = Join-Path $venv "Scripts\python.exe"
    if (-not (Test-Path $run)) { Invoke-Program $python @("-m", "venv", $venv) (Join-Path $Out "install.txt") }
    Write-Host "Installing what it needs (a few minutes the first time)..."
    Invoke-Program $run @("-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r",
        (Join-Path $root "requirements\app-windows.txt")) (Join-Path $Out "install.txt")
    if ($Ended) { throw "the packages didn't install (see above)" }

    # A laptop with two graphics chips starts Python on the slow one. This asks for the NVIDIA card, for
    # the programs this window starts only (what "Run with graphics processor" sets).
    $env:SHIM_MCCOMPAT = "0x800000001"
    foreach ($kind in @("split", "stages")) {
        $extra = if ($kind -eq "split") { @("--gpu", "--lines", "40") } else { @("--stages") }
        Write-Host "Measuring ($kind), about a minute. Leave the computer alone."
        Invoke-Program $run (@((Join-Path $root "tools\fader_sweep.py"), "--patch", $measured, "--size", "1920x1080",
            "--fps", "30", "--json", (Join-Path $Out "sweep $kind.json")) + $extra) (Join-Path $Out "sweep $kind.txt")
        if ($Ended) { throw "the $kind run ended with code $Ended" }
        if ((Get-Command nvidia-smi -ErrorAction SilentlyContinue) -and
                -not (Select-String -Quiet -Path (Join-Path $Out "sweep $kind.txt") -Pattern "on NVIDIA")) {
            throw ("it drew on the built-in graphics, not the NVIDIA card. In Windows Settings, System, Display, Graphics, " +
                "add $python, choose High performance and run step 4 again")
        }
    }
}

Invoke-Step 5 "with Full Screen on" {
    $measured = Join-Path $Out "patch measured.json"
    $run = Join-Path $Work "python\Scripts\python.exe"
    $root = (Get-ChildItem (Join-Path $Work "code") -Directory -ErrorAction SilentlyContinue | Select-Object -First 1).FullName
    if (-not ($root -and (Test-Path $run) -and (Test-Path -LiteralPath $measured))) { throw "step 4 has to work first" }
    if (-not $NoAsk) {
        Wait-Enter "This covers the projector's display with the picture for about a minute. Close the app"
        while (Get-AppProcess) { Wait-Enter "The app is still running. Close it" }
    }
    $wanted = (Get-Content -LiteralPath $measured -Raw -Encoding UTF8 | ConvertFrom-Json).instances |
        Where-Object { $_.module -eq "fullscreen_out" } | Select-Object -First 1
    if (-not $wanted) { throw "the patch has no Full Screen" }
    $display = $wanted.params.display
    Push-Location $root
    try {
        $list = "from lumensynth import screens; [print(d.name) for d in screens.named(screens._Glfw().displays())]"
        $names = @(& $run -c $list | Where-Object { $_ })
        Write-Host "Displays: $($names -join ', '). The patch's Full Screen is on: $display"
        while ($names -notcontains $display) {
            if ($NoAsk) { throw "the display $display isn't connected" }
            $display = (Read-Host "That display isn't connected. Connect it, or type one of the names above").Trim()
            $names = @(& $run -c $list | Where-Object { $_ })
        }
    } finally { Pop-Location }
    $env:SHIM_MCCOMPAT = "0x800000001"       # the NVIDIA card, as in step 4
    foreach ($kind in @("full screen", "full screen and viewers")) {
        $extra = if ($kind -eq "full screen") { @() } else { @("--viewers", "640x360") }
        Write-Host "Measuring ($kind), about half a minute. Leave the computer alone."
        Invoke-Program $run (@((Join-Path $root "tools\fader_sweep.py"), "--patch", $measured, "--size", "1920x1080",
            "--fps", "30", "--stages", "--full-screen", $display, "--json", (Join-Path $Out "sweep $kind.json")) + $extra) (Join-Path $Out "sweep $kind.txt")
        if ($Ended) { throw "the $kind run ended with code $Ended" }
    }
}

Invoke-Step 6 "the app itself, with its display counted" {
    $run = Join-Path $Work "python\Scripts\python.exe"
    if (-not (Test-Path $run)) { throw "step 4 has to work first: it installs the Python this uses" }
    Write-Host "This starts the app from the test's copy, with your own settings and the patch you last had open."
    if (-not $NoAsk) {
        Wait-Enter "Close the app if it is open, and have the projector's display, the cameras and NDI connected"
        while (Get-AppProcess) { Wait-Enter "The app is still running. Close it" }
    }
    $root = Update-Code
    # The test's copy is newer than the show's exe and saves the patch and settings as it runs: keep what is there now.
    $kept = Join-Path $Out "settings before step 6"
    New-Item -ItemType Directory -Force $kept | Out-Null
    Get-ChildItem $Settings -File -ErrorAction SilentlyContinue | Copy-Item -Destination $kept -Force
    Write-Host "Your settings and current patch as they are now are copied to: $kept"
    $log = Join-Path $Settings "logs\present.log"
    $before = if (Test-Path $log) { (Get-Item $log).Length } else { 0 }
    $env:SHIM_MCCOMPAT = "0x800000001"       # the NVIDIA card, as in step 4
    Write-Host ""
    Write-Host "Play as at the show for five minutes or more: Full Screen on, the page open, the controllers you used." -ForegroundColor Green
    Write-Host "Note when it stutters. Then close the app's window, and this carries on."
    [console]::Beep(880, 250)
    $started = Get-Date
    $said = Join-Path $Out "app messages.txt"         # what the app says as it runs, its reason included if it stops
    $app = Start-Process -FilePath $run -ArgumentList (@("-m", "lumensynth") + $AppArgs) -WorkingDirectory $root -PassThru -RedirectStandardError $said
    $null = $app.Handle                               # without this Windows PowerShell forgets the exit code
    $app.WaitForExit()
    $code = $app.ExitCode
    Write-Host "The app ran for $([math]::Round(((Get-Date) - $started).TotalMinutes, 1)) minutes."
    $to = Join-Path $Out "logs"
    New-Item -ItemType Directory -Force $to | Out-Null
    Get-ChildItem (Join-Path $Settings "logs\*.log*") -ErrorAction SilentlyContinue | Copy-Item -Destination $to -Force
    $lines = @()
    if (Test-Path $log) {
        $stream = [IO.File]::Open($log, "Open", "Read", "ReadWrite")
        try {
            if ($stream.Length -ge $before) { [void]$stream.Seek($before, "Begin") }    # shorter: the file was started again
            $lines = @((New-Object IO.StreamReader $stream, ([Text.Encoding]::UTF8)).ReadToEnd() -split "`r?`n" | Where-Object { $_ })
        } finally { $stream.Close() }
    }
    if ($code) { Write-Host "The app ended with an error (exit $code); what it said is in: $said" -ForegroundColor Yellow }
    if (-not $lines) {
        if ($code) { throw "the app stopped with an error (exit $code): $(@(Get-Content $said -Tail 3 -ErrorAction SilentlyContinue) -join ' | ')" }
        throw "the present log has no lines from this run: a Full Screen has to be On and showing on a display"
    }
    $lines | Out-File -Encoding utf8 (Join-Path $Out "present this run.txt")
    $summary = Get-PresentSummary $lines
    $summary | Out-File -Encoding utf8 (Join-Path $Out "present summary.txt")
    Write-Host $summary -ForegroundColor Green
    $lines | Select-Object -Last 6 | Out-Host
    if (-not $NoAsk) {
        Read-Host "Did it stutter? Type no, a little or a lot, and when if you noticed" |
            Out-File -Encoding utf8 (Join-Path $Out "stutter in the app.txt")
    }
}

Invoke-Step 7 "the app playing itself" {
    if ($Only -ne 7) { Write-Host "Only when asked for: -Only 7"; return }
    $run = Join-Path $Work "python\Scripts\python.exe"
    if (-not (Test-Path $run)) { throw "step 4 has to work first: it installs the Python this uses" }
    while (Get-AppProcess) {
        if ($NoAsk) { throw "LumenSynth is open: close it first" }
        Wait-Enter "LumenSynth is open. Close it"
    }
    $root = Update-Code
    Invoke-Program $run @("-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r",
        (Join-Path $root "requirements\app-windows.txt")) (Join-Path $Out "install.txt")
    if ($Ended) { throw "the packages didn't install (see above)" }
    $env:SHIM_MCCOMPAT = "0x800000001"       # the NVIDIA card, as in step 4
    $env:PYTHONUNBUFFERED = "1"
    Write-Host "You can walk away now: it takes about 11 minutes, and the picture shows on your displays meanwhile." -ForegroundColor Green
    $arguments = @((Join-Path $root "tools\play_itself.py"), "--out", (Join-Path $Out "played itself"), "--settings", $Settings)
    if ($Patch) { $arguments += @("--patch", $Patch) }
    if ($AppArgs) { $arguments += @("--app") + $AppArgs }
    Invoke-Program $run $arguments (Join-Path $Out "play itself.txt")
    if ($Ended) { throw "the app didn't play to the end (see above)" }
}

Invoke-Step 8 "a script of this branch's own" {
    # tools/on_laptop.py <folder for its results> <this computer's patch>: started by tools/laptop.py script
    if ($Only -ne 8) { Write-Host "Only when asked for: -Only 8"; return }
    $run = Join-Path $Work "python\Scripts\python.exe"
    if (-not (Test-Path $run)) { throw "step 4 has to work first: it installs the Python this uses" }
    if (Get-AppProcess) { throw "LumenSynth is open: close it first" }
    $root = Update-Code
    Invoke-Program $run @("-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r",
        (Join-Path $root "requirements\app-windows.txt")) (Join-Path $Out "install.txt")
    if ($Ended) { throw "the packages didn't install (see above)" }
    $env:SHIM_MCCOMPAT = "0x800000001"       # the NVIDIA card, as in step 4
    $env:PYTHONUNBUFFERED = "1"
    $own = Join-Path $Out "script"
    New-Item -ItemType Directory -Force $own | Out-Null
    Invoke-Program $run @((Join-Path $root "tools\on_laptop.py"), $own, (Join-Path $Settings "last_patch.json")) (Join-Path $Out "script.txt")
    if ($Ended) { throw "the script failed (see above)" }
}

Write-Step "Finished"
if ($Problems) {
    Write-Host "Something didn't work:" -ForegroundColor Yellow
    $Problems | Out-Host
    $Problems | Set-Clipboard
    Write-Host "That message is on the clipboard: paste it into the chat." -ForegroundColor Yellow
}
Stop-Transcript | Out-Null
$result = "$Out.zip"
Compress-Archive -Path (Join-Path $Out "*") -DestinationPath $result -Force
$dropbox = $null                         # the user's own Dropbox folder, when it syncs on this computer
$info = Join-Path $env:LOCALAPPDATA "Dropbox\info.json"
if (Test-Path $info) { $dropbox = (Get-Content $info -Raw | ConvertFrom-Json).personal.path }
if ($dropbox -and -not $Root -and (Test-Path $dropbox)) {        # a job from the other PC brings its results back itself
    Copy-Item $result $dropbox -Force
    Write-Host "Done. The results are in your Dropbox folder too: $dropbox" -ForegroundColor Green
}
Write-Host "Send this file: $result" -ForegroundColor Green
if ($NoAsk -and $Problems) { exit 1 }    # nobody reads the message: say it to what started this
