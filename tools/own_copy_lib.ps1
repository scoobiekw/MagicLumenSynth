# What tools\own_copy.ps1 uses to pick its ports and settings folder (scoobiekw/MagicLumenSynth#250),
# kept apart so tests\test_own_copy_script.py can call it without starting the app.
#
# Ports come in slots: slot n is page 8900+n, OSC 9200+2n, feedback 9201+2n, RTP-MIDI 5200+2n
# (with 5201+2n, the RTP-MIDI data port), OSCQuery 9400+n (TCP) and the web controller 9600+n (TCP).
# None of them is a default of the user's copy (8775, 9010, 9011, 5004, 9109, 9110) or the fixed ports older copies of own_copy.ps1 used (8796, 9097, 9098, 5097).
# Each run's settings folder is %TEMP%\lumensynth-own-copy-run-<pid>-<random>, with a file beside it,
# <folder>.owner, naming the process that uses it. Older own_copy.ps1 deleted
# lumensynth-own-copy-<port>, a name these never take.

$OwnCopySlots = 50
$OwnCopyPrefix = "lumensynth-own-copy-run-"
$OwnCopyKeepDead = [TimeSpan]::FromHours(1)   # a dead copy's folder stays this long: its self-test.json
$OwnCopyLockSeconds = 120     # how long a run waits for another to finish starting its copy
$OwnCopyStartSeconds = 120    # how long a run waits for its copy's page, give or take its last try (10 s idle; over 80 s on a busy PC)

function Get-OwnCopySlotPorts([int]$Slot) {
    @{ Port = 8900 + $Slot; OscPort = 9200 + 2 * $Slot; FeedbackPort = 9201 + 2 * $Slot; RtpMidiPort = 5200 + 2 * $Slot; OscQueryPort = 9400 + $Slot; ControllerPort = 9600 + $Slot }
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
        foreach ($k in "Port", "OscQueryPort", "ControllerPort") {
            if ($free -and $picked.ContainsKey($k)) { $free = Test-OwnCopyPortFree $picked[$k] "tcp" }
        }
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

function Get-OwnCopyStartTicks([int]$ProcessId) {
    # Its start time in UTC ticks, or 0 if it isn't running.
    $p = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if ($p) { try { return $p.StartTime.ToUniversalTime().Ticks } catch { return -1 } }   # -1: can't read it
    return 0
}

function Set-OwnCopyOwner([string]$Folder, [int]$ProcessId, [int]$ServerId = 0) {
    # A line for each process, "<pid> <start time>", so a later pid of the same number isn't taken
    # for it: the one Start-Process started, then (scoobiekw/MagicLumenSynth#255) the one serving the
    # page if that is another (the venv launcher's python, a one-file exe's child).
    $lines = @("$ProcessId $([Math]::Max([long]0, (Get-OwnCopyStartTicks $ProcessId)))")   # 0: it has exited already
    if ($ServerId -gt 0 -and $ServerId -ne $ProcessId) {
        $lines += "$ServerId $([Math]::Max([long]0, (Get-OwnCopyStartTicks $ServerId)))"
    }
    Set-Content -Path "$Folder.owner" -Value $lines -Encoding ascii
}

function Get-OwnCopyOwnerIds([string]$OwnerFile, [switch]$Exact) {
    # The processes the owner file names that are still running as the same process (same start time),
    # or, without -Exact, that it can't read the start time of.
    foreach ($line in @(Get-Content -LiteralPath $OwnerFile -ErrorAction SilentlyContinue)) {
        $id, $ticks = 0, [long]0
        $fields = "$line" -split " "
        if ($fields.Count -eq 2 -and [int]::TryParse($fields[0], [ref]$id) -and [long]::TryParse($fields[1], [ref]$ticks) -and $id -gt 0) {
            $now = Get-OwnCopyStartTicks $id
            if (($now -eq -1 -and -not $Exact) -or ($now -gt 0 -and $now -eq $ticks)) { $id }
        }
    }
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
        if (@(Get-OwnCopyOwnerIds $owner).Count -gt 0) { return $true }   # can't read a start time: held too
    }                                                # an owner file it can't read: judged by age alone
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

function Enter-OwnCopyLock([int]$TimeoutSeconds = $OwnCopyLockSeconds) {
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

function Get-OwnCopyTree([int]$RootId) {
    # The process and all its descendants, parents before children. A child counts only if it started
    # after its parent, so a process whose parent id has since been reused by another isn't taken in.
    $all = @(Get-CimInstance Win32_Process -Property ProcessId, ParentProcessId, CreationDate)
    $root = $all | Where-Object { $_.ProcessId -eq $RootId } | Select-Object -First 1
    if (-not $root) { return @() }
    $tree = New-Object Collections.Generic.List[object]
    $tree.Add($root)
    $seen = New-Object Collections.Generic.HashSet[int]
    [void]$seen.Add([int]$root.ProcessId)
    for ($i = 0; $i -lt $tree.Count; $i++) {
        $parent = $tree[$i]
        foreach ($c in $all) {
            if ($c.ParentProcessId -eq $parent.ProcessId -and $c.ProcessId -ne $parent.ProcessId -and
                $c.CreationDate -ge $parent.CreationDate -and $seen.Add([int]$c.ProcessId)) {
                $tree.Add($c)
            }
        }
    }
    return @($tree | ForEach-Object { [int]$_.ProcessId })
}

function Find-OwnCopyServer([int]$RootId, [int]$Port) {
    # The process in $RootId's tree listening on the page port: the one that serves the copy (#255).
    # $RootId if none is (it has exited, or Get-NetTCPConnection can't say).
    $tree = @(Get-OwnCopyTree $RootId)
    $listening = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
                   ForEach-Object { [int]$_.OwningProcess } | Sort-Object -Unique)
    foreach ($id in $listening) { if ($tree -contains $id) { return $id } }
    return $RootId
}

function Find-OwnCopyOwnerFile([int]$ProcessId, [string]$TempRoot = $env:TEMP) {
    # The owner file of the run whose copy is $ProcessId (the pid own_copy.ps1 printed, or its
    # launcher's), or nothing: then it isn't one of this script's copies.
    Get-ChildItem -LiteralPath $TempRoot -File -Filter "$OwnCopyPrefix*.owner" -ErrorAction SilentlyContinue |
        Where-Object { @(Get-OwnCopyOwnerIds $_.FullName -Exact) -contains $ProcessId } |
        Select-Object -First 1 -ExpandProperty FullName
}

function Stop-OwnCopy([int]$ProcessId, [string]$TempRoot = $env:TEMP, [int]$TimeoutSeconds = 15) {
    # Stop one of own_copy.ps1's copies and every process it started (#255): stopping only the pid
    # Start-Process gave left a one-file exe's child running with the copy's ports. Refuses a pid
    # no owner file names, so it never stops the user's copy or anything else. Returns the ids stopped.
    $owner = Find-OwnCopyOwnerFile $ProcessId $TempRoot
    if (-not $owner) {
        throw "Process $ProcessId is not a running copy started by tools\own_copy.ps1 (no $OwnCopyPrefix*.owner in $TempRoot names it; a copy started from a shell with another TEMP isn't seen); left it alone."
    }
    $ids = New-Object Collections.Generic.List[int]
    foreach ($top in @(Get-OwnCopyOwnerIds $owner -Exact)) {
        foreach ($id in @(Get-OwnCopyTree $top)) { if (-not $ids.Contains($id)) { $ids.Add($id) } }
    }
    for ($i = $ids.Count - 1; $i -ge 0; $i--) {          # children first, so none is left without its parent
        Stop-Process -Id $ids[$i] -Force -ErrorAction SilentlyContinue
    }
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        $left = @($ids | Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue })
        if ($left.Count -eq 0) { return @($ids) }
        Start-Sleep -Milliseconds 200
    } while ((Get-Date) -lt $deadline)
    throw "Processes $($left -join ', ') of the copy were still running $TimeoutSeconds s after being stopped."
}
