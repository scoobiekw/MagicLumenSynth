# Start your own copy of MagicLumenSynth beside the user's: fresh throwaway settings (so their settings
# and current patch are never touched) and ports of its own (their copy holds the defaults: page 8775,
# OSC 9010, feedback 9011, RTP-MIDI 5004). Prints its process id, page URL and settings folder.
#   powershell -File tools\own_copy.ps1                      # serves the page, no window
#   powershell -File tools\own_copy.ps1 -Window              # its window too (for tools\window_shot.ps1)
#   powershell -File tools\own_copy.ps1 -Exe dist\MagicLumenSynth.exe -Extra "--self-test" -Wait
# Stop it with Stop-Process -Id <its id>. Never stop a copy you didn't start: the user's shares the title.
param(
    [switch]$Window,                     # open its window (default: --no-window, the page over HTTP only)
    [string]$Exe = "",                   # a built exe instead of python -m lumensynth from this checkout
    [string]$Extra = "",                  # more arguments, e.g. "--patch my.json"
    [int]$Port = 8796, [int]$OscPort = 9097, [int]$FeedbackPort = 9098, [int]$RtpMidiPort = 5097,
    [switch]$Wait,                       # wait for it to exit and print its exit code (with --self-test)
    [string]$Python = ""                 # default: this checkout's .venv, else python on the PATH
)
$root = Split-Path $PSScriptRoot -Parent
$config = Join-Path $env:TEMP "lumensynth-own-copy-$Port"
Remove-Item -Recurse -Force $config -ErrorAction SilentlyContinue
$env:LUMENSYNTH_CONFIG_DIR = $config

$argv = @("--port", $Port, "--osc-port", $OscPort, "--feedback-port", $FeedbackPort, "--rtpmidi-port", $RtpMidiPort,
          "--artnet-port", 0, "--sacn-port", 0)     # DMX in on free ports: never the user's copy's
if (-not $Window -and $Extra -notmatch "--self-test|--headless|--out") { $argv += "--no-window" }
if ($Extra) { $argv += $Extra -split " " }
if ($Exe) {
    $file = (Resolve-Path (Join-Path $root $Exe)).Path
} else {
    $venv = Join-Path $root ".venv\Scripts\python.exe"
    $file = if ($Python) { $Python } elseif (Test-Path $venv) { $venv } else { "python" }
    $argv = @("-m", "lumensynth") + $argv
}
$p = Start-Process -PassThru -WindowStyle Hidden -FilePath $file -ArgumentList $argv -WorkingDirectory $root
if ($Wait) {
    $p.WaitForExit()
    "exit $($p.ExitCode); settings $config"
    exit $p.ExitCode
}
$url = "http://127.0.0.1:$Port"
for ($i = 0; $i -lt 60; $i++) {
    if ($p.HasExited) { "It exited ($($p.ExitCode)) before its page started; settings $config"; exit 1 }
    try { Invoke-RestMethod "$url/api/config" -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep -Milliseconds 500 }
}
"pid $($p.Id)  page $url  settings $config"
