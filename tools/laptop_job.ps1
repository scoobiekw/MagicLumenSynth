# What the show laptop does with a job from GitHub (.github/workflows/laptop.yml): it waits until nobody is using
# the laptop, puts the new exe in place and checks that it starts, lets the app play itself (laptop_test.ps1, step 7),
# and packs the results so that only tools/laptop.py on the other PC can open them.
#
# Whatever this prints is public, with the job's log: fixed sentences only, never a path, a name or a program's output.
# Exit codes: 0 all well, 1 something in the results failed, 3 the laptop stayed in use.
param(
    [string]$Exe = "",           # the new exe, if there is one
    [string]$Commit = "",
    [switch]$Play,               # let the app play itself
    [switch]$Script,             # run the branch's tools/on_laptop.py
    [string]$Results = "results.bin",
    [double]$Idle = 5,           # minutes nobody has touched it
    [double]$Wait = 20,          # minutes to wait for that
    [string]$Builds = (Join-Path $env:USERPROFILE "LumenSynth builds"),
    [string]$Cert = (Join-Path $PSScriptRoot "laptop_results.pem"),
    [string]$Pack = ""           # only pack this folder (the tests)
)
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot

Add-Type -Namespace Lumen -Name Input -MemberDefinition @'
[System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential)]
public struct Last { public uint size; public uint tick; }
[System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool GetLastInputInfo(ref Last l);
[System.Runtime.InteropServices.DllImport("kernel32.dll")] static extern uint GetTickCount();
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern void mouse_event(uint what, int x, int y, uint data, System.UIntPtr extra);
public static double Seconds() { Last l = new Last(); l.size = 8; GetLastInputInfo(ref l); return unchecked(GetTickCount() - l.tick) / 1000.0; }
'@

function Get-Reason {
    # Why the laptop can't be used now, or nothing.
    $mine = (Get-Process -Id $PID).SessionId
    if (Get-Process | Where-Object { $_.ProcessName -match "^(MagicLumenSynth|tonight|laptop test|Arena|Avenue)" }) { return "LumenSynth or Resolume is open" }
    if (Get-Process LogonUI -ErrorAction SilentlyContinue | Where-Object { $_.SessionId -eq $mine }) { return "it is locked" }
    $battery = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($battery -and $battery.BatteryStatus -eq 1) { return "it is on battery" }
    if ([Lumen.Input]::Seconds() -lt $Idle * 60) { return "someone is using it" }
}

function Protect-Results($folder, $to) {
    # A zip of the folder, encrypted for the key that goes with laptop_results.pem.
    Add-Type -AssemblyName System.Security
    $zip = [IO.Path]::GetTempFileName() + ".zip"
    Compress-Archive -Path (Join-Path $folder "*") -DestinationPath $zip -Force
    $content = New-Object Security.Cryptography.Pkcs.ContentInfo (, [IO.File]::ReadAllBytes($zip))
    Remove-Item $zip
    $aes256 = New-Object Security.Cryptography.Pkcs.AlgorithmIdentifier (New-Object Security.Cryptography.Oid "2.16.840.1.101.3.4.1.42")
    $sealed = New-Object Security.Cryptography.Pkcs.EnvelopedCms $content, $aes256
    $reader = New-Object Security.Cryptography.X509Certificates.X509Certificate2 (Resolve-Path $Cert).Path
    $sealed.Encrypt((New-Object Security.Cryptography.Pkcs.CmsRecipient $reader))
    [IO.File]::WriteAllBytes($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($to), $sealed.Encode())
}

if ($Pack) { Protect-Results $Pack $Results; exit 0 }

$until = (Get-Date).AddMinutes($Wait)
while ($why = Get-Reason) {
    if ((Get-Date) -gt $until) { Write-Host "Not tried: $why."; exit 3 }
    Start-Sleep -Seconds 15
}
[Lumen.Input]::mouse_event(1, 1, 0, 0, [UIntPtr]::Zero)          # a display that went dark comes back on
Start-Sleep -Seconds 5

$out = Join-Path ([IO.Path]::GetTempPath()) ("lumen-laptop-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $out | Out-Null
$failed = $false
"commit $Commit, $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Encoding utf8 (Join-Path $out "commit.txt")
try {
    if ($Exe) {
        # Always the same name: Windows' firewall asks once for a path, not for every build.
        New-Item -ItemType Directory -Force $Builds | Out-Null
        $new = Join-Path $Builds "MagicLumenSynth.exe"
        if (Test-Path $new) { Move-Item $new (Join-Path $Builds "MagicLumenSynth before.exe") -Force }
        Copy-Item $Exe $new
        Copy-Item (Join-Path $out "commit.txt") (Join-Path $Builds "which build.txt")
        $settings = Join-Path $out "self-test"
        New-Item -ItemType Directory $settings | Out-Null
        $env:LUMENSYNTH_CONFIG_DIR = $settings
        $app = Start-Process $new -ArgumentList "--self-test" -PassThru
        $null = $app.Handle                                       # without this Windows PowerShell forgets the exit code
        if (-not $app.WaitForExit(300000)) {
            & taskkill /PID $app.Id /T /F *> $null
            Write-Host "The new exe is on the laptop, but its self-test didn't finish in 5 minutes."
            $failed = $true
        } elseif ($app.ExitCode) {
            Write-Host "The new exe is on the laptop, but its self-test failed."
            $failed = $true
        } else { Write-Host "The new exe is on the laptop and starts." }
        Remove-Item Env:LUMENSYNTH_CONFIG_DIR
    }
    if ($Script) {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "laptop_test.ps1") -Only 8 -NoAsk -Root $Root -Out (Join-Path $out "test") *> (Join-Path $out "test's messages.txt")
        if ($LASTEXITCODE) { Write-Host "The script failed."; $failed = $true } else { Write-Host "The script ran to the end." }
        Remove-Item (Join-Path $out "test.zip") -ErrorAction SilentlyContinue
    }
    if ($Play) {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "laptop_test.ps1") -Only 7 -NoAsk -Root $Root -Out (Join-Path $out "test") *> (Join-Path $out "test's messages.txt")
        if ($LASTEXITCODE) { Write-Host "The app didn't play to the end."; $failed = $true } else { Write-Host "The app played itself to the end." }
        Remove-Item (Join-Path $out "test.zip") -ErrorAction SilentlyContinue     # laptop_test.ps1's own, of the same files
    }
} catch {
    $_ | Out-String | Out-File -Encoding utf8 (Join-Path $out "error.txt")
    Write-Host "It stopped with an error, which is in the results."
    $failed = $true
}
Protect-Results $out $Results
Remove-Item -Recurse -Force $out
exit [int]$failed
