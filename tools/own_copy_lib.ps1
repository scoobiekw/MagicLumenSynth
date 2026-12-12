# What tools\own_copy.ps1 uses to pick its ports and settings folder (scoobiekw/MagicLumenSynth#250),
# kept apart so tests\test_own_copy_script.py can call it without starting the app.
#
# Ports come in slots: slot n is page 8900+n, OSC 9200+2n, feedback 9201+2n and RTP-MIDI 5200+2n
# (with 5201+2n, the RTP-MIDI data port). None of them is a default of the user's copy (8775, 9010,
# 9011, 5004) or the fixed ports older copies of own_copy.ps1 used (8796, 9097, 9098, 5097).
# Each run's settings folder is %TEMP%\lumensynth-own-copy-run-<pid>-<random>, with a file beside it,
# <folder>.owner, naming the process that uses it. Older own_copy.ps1 deleted
# lumensynth-own-copy-<port>, a name these never take.

$OwnCopySlots = 50
$OwnCopyPrefix = "lumensynth-own-copy-run-"
$OwnCopyKeepDead = [TimeSpan]::FromHours(1)   # a dead copy's folder stays this long: its self-test.json

function Get-OwnCopySlotPorts([int]$Slot) {
    @{ Port = 8900 + $Slot; OscPort = 9200 + 2 * $Slot; FeedbackPort = 9201 + 2 * $Slot; RtpMidiPort = 5200 + 2 * $Slot }
}

function Test-OwnCopyPortFree([int]$Port, [string]$Kind) {
    # Bind it on every interface, alone, as the app does (app.port_free): Windows lets a socket bind
    # 127.0.0.1:port while another holds it on 0.0.0.0, so the wildcard is what is tried.
    if ($Kind -eq "tcp") {
        $s = New-Object Net.Sockets.Socket ([Net.Sockets.AddressFamily]::InterNetwork), ([Net.Sockets.SocketType]::Stream), ([Net.Sockets.ProtocolType]::Tcp)
    } else {
        $s = New-Object Net.Sockets.Socket ([Net.Sockets.AddressFamily]::InterNetwork), ([Net.Sockets.SocketType]::Dgram), ([Net.Sockets.ProtocolType]::Udp)
    }
    try {
        $s.ExclusiveAddressUse = $true
        $s.Bind((New-Object Net.IPEndPoint ([Net.IPAddress]::Any), $Port))
        return $true
    } catch {
        return $false
    } finally {
        $s.Close()
    }
}

function Find-OwnCopyPorts([hashtable]$Fixed = @{}) {
    # The first slot whose ports are all free, with any port in $Fixed (given on the command line)
    # in place of the slot's; $Fixed's ports are used as given, free or not.
    for ($slot = 0; $slot -lt $OwnCopySlots; $slot++) {
        $ports = Get-OwnCopySlotPorts $slot
        $picked = @{}
        foreach ($k in @($ports.Keys)) { if (-not $Fixed.ContainsKey($k)) { $picked[$k] = $ports[$k] } }
        $free = $true
        $mine = @($picked.Values) + @($picked.Values | ForEach-Object { $_ + 1 })   # RTP-MIDI's data port too
        $given = @($Fixed.Values) + @(if ($Fixed.ContainsKey("RtpMidiPort")) { $Fixed.RtpMidiPort + 1 })
        foreach ($v in $given) { if ($mine -contains $v) { $free = $false } }      # never two of its own alike
        if ($free -and $picked.ContainsKey("Port")) { $free = Test-OwnCopyPortFree $picked.Port "tcp" }
        foreach ($k in "OscPort", "FeedbackPort") {
            if ($free -and $picked.ContainsKey($k)) { $free = Test-OwnCopyPortFree $picked[$k] "udp" }
        }
        if ($free -and $picked.ContainsKey("RtpMidiPort")) {
            $free = (Test-OwnCopyPortFree $picked.RtpMidiPort "udp") -and (Test-OwnCopyPortFree ($picked.RtpMidiPort + 1) "udp")
        }
        if ($free) {
            foreach ($k in $Fixed.Keys) { $ports[$k] = $Fixed[$k] }
            return $ports
        }
    }
    throw "No free ports for an own copy (tried $OwnCopySlots slots from page 8900); stop a copy you started, or give -Port and the others."
}

function New-OwnCopyFolder([string]$TempRoot = $env:TEMP) {
    $suffix = -join ((1..6) | ForEach-Object { "{0:x}" -f (Get-Random -Maximum 16) })
    $path = Join-Path $TempRoot "$OwnCopyPrefix$PID-$suffix"
    New-Item -ItemType Directory -Path $path -ErrorAction Stop | Out-Null   # fails if it is there already
    return $path
}

function Set-OwnCopyOwner([string]$Folder, [int]$ProcessId) {
    # The pid and its start time, so a later pid of the same number isn't taken for it.
    $p = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    $ticks = if ($p) { $p.StartTime.ToUniversalTime().Ticks } else { 0 }   # 0: it has exited already
    Set-Content -Path "$Folder.owner" -Value "$ProcessId $ticks" -Encoding ascii
}

function Test-OwnCopyHeld([string]$Folder) {
    # Whether a running copy may be using the folder: its owner is running, or it has no owner file
    # yet and is newer than $OwnCopyKeepDead (a copy starting). A dead copy's folder counts as held
    # for $OwnCopyKeepDead after the folder or its owner file was last written (a file made in the
    # folder, such as self-test.json at the end of a run, counts), so that file can still be read.
    $owner = "$Folder.owner"
    $written = (Get-Item -LiteralPath $Folder).LastWriteTime
    if (Test-Path -LiteralPath $owner) {
        $ownerWritten = (Get-Item -LiteralPath $owner).LastWriteTime
        if ($ownerWritten -gt $written) { $written = $ownerWritten }
        $id, $ticks = 0, [long]0
        $fields = "$(Get-Content -LiteralPath $owner -TotalCount 1)" -split " "
        if ($fields.Count -eq 2 -and [int]::TryParse($fields[0], [ref]$id) -and [long]::TryParse($fields[1], [ref]$ticks) -and $id -gt 0) {
            $p = Get-Process -Id $id -ErrorAction SilentlyContinue
            if ($p) {
                try { if ($p.StartTime.ToUniversalTime().Ticks -eq $ticks) { return $true } }
                catch { return $true }               # can't read its start time: leave it be
            }
        }                                            # an owner file it can't read: judged by age alone
    }
    return ((Get-Date) - $written) -lt $OwnCopyKeepDead
}

function Remove-StaleOwnCopyFolders([string]$TempRoot = $env:TEMP) {
    # Only this script's own run folders, and only those no running copy holds.
    Get-ChildItem -LiteralPath $TempRoot -Directory -Filter "$OwnCopyPrefix*" -ErrorAction SilentlyContinue | ForEach-Object {
        if (-not (Test-OwnCopyHeld $_.FullName)) {
            Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath "$($_.FullName).owner" -Force -ErrorAction SilentlyContinue
        }
    }
}

function Enter-OwnCopyLock([int]$TimeoutSeconds = 120) {
    # One own_copy.ps1 at a time picks ports and starts its copy, so two started at once never pick
    # the same free ports before either copy has bound them.
    $m = New-Object Threading.Mutex $false, "Local\lumensynth-own-copy"
    try { $got = $m.WaitOne($TimeoutSeconds * 1000) } catch [Threading.AbandonedMutexException] { $got = $true }
    if (-not $got) { $m.Dispose(); throw "Another own_copy.ps1 held its lock for $TimeoutSeconds s." }
    return $m
}

function Exit-OwnCopyLock($Lock) {
    if ($Lock) { $Lock.ReleaseMutex(); $Lock.Dispose() }
}
