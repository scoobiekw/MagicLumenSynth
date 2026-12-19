# Start your own copy of MagicLumenSynth beside the user's: fresh throwaway settings (so their settings
# and current patch are never touched) and ports of its own (their copy holds the defaults: page 8775,
# OSC 9010, feedback 9011, RTP-MIDI 5004, OSCQuery 9012, web controller 9013). Several sessions can each start one at once: each picks free
# ports (from page 8900 up; tools\own_copy_lib.ps1) and a settings folder of its own, and never deletes
# a folder another running copy holds. Prints the id of the process serving its page, the page URL and
# settings folder, then its ports, then how to stop it.
#   powershell -File tools\own_copy.ps1                      # serves the page, no window
#   powershell -File tools\own_copy.ps1 -Window              # its window too (for tools\window_shot.ps1)
#   powershell -File tools\own_copy.ps1 -Exe dist\MagicLumenSynth.exe -Extra "--self-test" -Wait
#   powershell -File tools\own_copy.ps1 -Port 8811           # a fixed page port (the others still picked)
#   powershell -File tools\own_copy.ps1 -Stop <its id>         # stop it and every process it started
# -Stop takes the printed id (or the launcher's) and refuses any process that isn't one of this script's
# copies (scoobiekw/MagicLumenSynth#255): Stop-Process on the id Start-Process gives left a one-file
# exe's child running with the copy's ports. Never stop a copy you didn't start: the user's shares the title.
param(
    [switch]$Window,                     # open its window (default: --no-window, the page over HTTP only)
    [string]$Exe = "",                   # a built exe instead of python -m lumensynth from this checkout
    [string]$Extra = "",                  # more arguments, e.g. "--patch my.json"
    [int]$Port = 0, [int]$OscPort = 0, [int]$FeedbackPort = 0, [int]$RtpMidiPort = 0, [int]$OscQueryPort = 0, [int]$ControllerPort = 0,   # 0: a free one
    [switch]$Wait,                       # wait for it to exit and print its exit code (with --self-test)
    [string]$Python = "",                # default: this checkout's .venv, else python on the PATH
    [int]$Stop = 0                       # stop this copy (the id it printed) and its child processes
)
$root = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot "own_copy_lib.ps1")

if ($PSBoundParameters.ContainsKey("Stop")) {
    try { $ids = Stop-OwnCopy $Stop } catch { Write-Error $_.Exception.Message -ErrorAction Continue; exit 1 }
    "stopped $($ids -join ', ')"
    exit 0
}

$fixed = @{}
foreach ($k in "Port", "OscPort", "FeedbackPort", "RtpMidiPort", "OscQueryPort", "ControllerPort") {
    $v = Get-Variable -Name $k -ValueOnly
    if ($v -gt 0) { $fixed[$k] = $v }
}

$lock = Enter-OwnCopyLock
try {
    Remove-StaleOwnCopyFolders
    $ports = Find-OwnCopyPorts $fixed
    if ($fixed.ContainsKey("Port") -and -not (Test-OwnCopyPortFree $fixed.Port "tcp")) {
        Write-Warning "Page port $($fixed.Port) is taken: the copy will serve on the next free one, and this script would wait on the wrong page. Leave -Port out to have one picked."
    }
    $config = New-OwnCopyFolder
    $env:LUMENSYNTH_CONFIG_DIR = $config

    $argv = @("--port", $ports.Port, "--osc-port", $ports.OscPort, "--feedback-port", $ports.FeedbackPort,
              "--rtpmidi-port", $ports.RtpMidiPort, "--oscquery-port", $ports.OscQueryPort,
              "--controller-port", $ports.ControllerPort,
              "--artnet-port", 0, "--sacn-port", 0)     # DMX in on free ports: never the user's copy's
    if (-not $Window -and $Extra -notmatch "--self-test|--headless|--out") { $argv += "--no-window" }
    if ($Extra) { $argv += $Extra -split " " }
    if ($Exe) {
        $file = (Resolve-Path $(if ([IO.Path]::IsPathRooted($Exe)) { $Exe } else { Join-Path $root $Exe })).Path
    } else {
        $venv = Join-Path $root ".venv\Scripts\python.exe"
        $file = if ($Python) { $Python } elseif (Test-Path $venv) { $venv } else { "python" }
        $argv = @("-m", "lumensynth") + $argv
    }
    $p = Start-Process -PassThru -WindowStyle Hidden -FilePath $file -ArgumentList $argv -WorkingDirectory $root
    Set-OwnCopyOwner $config $p.Id

    # Hold the lock until its page answers (it binds OSC and RTP-MIDI before that), so the next run
    # sees these ports taken: up to $OwnCopyStartSeconds, for a slow start on a busy PC. Timed, not
    # counted: a try that fails can itself take seconds (a refused connect on Windows retries).
    $url = "http://127.0.0.1:$($ports.Port)"
    $up = $false
    $deadline = (Get-Date).AddSeconds($OwnCopyStartSeconds)
    while (-not $p.HasExited -and (Get-Date) -lt $deadline) {
        try { Invoke-RestMethod "$url/api/config" -TimeoutSec 2 | Out-Null; $up = $true; break } catch { Start-Sleep -Milliseconds 500 }
    }
    # The process that serves it: the venv's python.exe and a one-file exe each run the app in a
    # child process (#255). Recorded in the owner file too, so -Stop knows it.
    $server = $p.Id
    if ($up) {
        $server = Find-OwnCopyServer $p.Id $ports.Port
        Set-OwnCopyOwner $config $p.Id $server
    }
} finally {
    Exit-OwnCopyLock $lock
}
$portLine = "ports  page $($ports.Port)  osc $($ports.OscPort)  feedback $($ports.FeedbackPort)  rtpmidi $($ports.RtpMidiPort)  oscquery $($ports.OscQueryPort)  controller $($ports.ControllerPort)"
if ($Wait) {
    $portLine
    $p.WaitForExit()
    "exit $($p.ExitCode); settings $config"
    exit $p.ExitCode
}
if (-not $up -and $p.HasExited) { "It exited ($($p.ExitCode)) before its page started; settings $config"; exit 1 }
"pid $server  page $url  settings $config"
$portLine
"stop   powershell -File tools\own_copy.ps1 -Stop $server" + $(if ($server -ne $p.Id) { "   (launcher $($p.Id))" } else { "" })
