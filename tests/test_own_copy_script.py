"""tools/own_copy.ps1's ports and settings folder (scoobiekw/MagicLumenSynth#250).

Several sessions each start their own copy of the app at once, so each run picks ports nobody holds
and a settings folder of its own, and deletes only its own run folders that no running copy holds.
These call tools/own_copy_lib.ps1's functions directly; none starts the app. Other copies may be
running on this PC while the tests run, so none assumes a slot is free: each holds ports itself.
"""
import errno
import json
import os
import shutil
import socket
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "tools", "own_copy_lib.ps1")
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")
USER_DEFAULTS = {8775, 9010, 9011, 5004, 5005, 9109, 9110}
OLD_FIXED = {8796, 9097, 9098, 5097, 5098}

pytestmark = pytest.mark.skipif(sys.platform != "win32" or not POWERSHELL, reason="own_copy.ps1 runs on Windows")


def _ps(code):
    done = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                           f"$ErrorActionPreference = 'Stop'; . '{LIB}'; {code}"],
                          cwd=ROOT, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout.strip()


def _find(fixed="@{}"):
    return json.loads(_ps(f"Find-OwnCopyPorts {fixed} | ConvertTo-Json -Compress"))


def _all(ports):
    return {ports["Port"], ports["OscPort"], ports["FeedbackPort"], ports["RtpMidiPort"], ports["RtpMidiPort"] + 1,
            ports["OscQueryPort"], ports["ControllerPort"]}


def test_picks_ports_that_are_none_of_the_users_or_the_old_fixed_ones():
    ports = _find()

    assert len(_all(ports)) == 7
    assert not _all(ports) & (USER_DEFAULTS | OLD_FIXED)


BIND_TRIES = 5      # picks to try when another process takes the picked port before this binds it


def _pick_while_holding(key, offset, kind):
    """Picks a slot, holds its `key` port (plus `offset`) as a running copy would, and picks again.

    The slot it picks is free only when it picks it: under -n 8 another worker or copy can take
    its port before this binds it (#386, #389), so it picks again then. Returns the first pick
    and the pick made while this held the port."""
    for _ in range(BIND_TRIES):
        first = _find()
        with socket.socket(socket.AF_INET, kind) as held:
            # On every interface and alone, as the picker and the app bind: then whoever took the port
            # first, and however, this bind fails with "address in use" rather than succeeding beside it
            # (Windows lets 127.0.0.1 bind beside a shared 0.0.0.0) or failing with "access denied".
            held.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                held.bind(("0.0.0.0", first[key] + offset))
            except OSError as e:
                if e.errno != errno.EADDRINUSE and getattr(e, "winerror", None) != 10048:
                    raise
                continue                        # taken in between: a fresh pick
            if kind == socket.SOCK_STREAM:
                held.listen()
            return first, _find()
    pytest.fail(f"another process took the picked {key} first, {BIND_TRIES} times")


def test_skips_a_slot_whose_page_port_someone_holds():
    first, ports = _pick_while_holding("Port", 0, socket.SOCK_STREAM)     # as a running copy's page is bound

    assert ports["Port"] != first["Port"]
    assert first["Port"] not in _all(ports)


@pytest.mark.parametrize("key,offset", [("OscPort", 0), ("RtpMidiPort", 1)])
def test_skips_a_slot_whose_udp_port_someone_holds(key, offset):
    first, ports = _pick_while_holding(key, offset, socket.SOCK_DGRAM)

    assert first[key] + offset not in _all(ports)


def test_ports_given_are_kept_and_the_rest_picked():
    ports = _find("@{Port = 8811}")

    assert ports["Port"] == 8811
    assert not {ports["OscPort"], ports["RtpMidiPort"]} & (USER_DEFAULTS | OLD_FIXED)


def test_each_run_gets_a_new_folder_of_its_own(tmp_path):
    a, b = _ps(f"New-OwnCopyFolder '{tmp_path}'; New-OwnCopyFolder '{tmp_path}'").splitlines()

    assert a != b
    for path in (a, b):
        assert os.path.isdir(path)
        assert os.path.dirname(path) == str(tmp_path)
        assert os.path.basename(path).startswith("lumensynth-own-copy-run-")


def _age(path, hours):
    t = time.time() - hours * 3600
    os.utime(path, (t, t))


def test_sweeps_only_its_own_folders_that_no_running_copy_holds(tmp_path):
    exited = subprocess.Popen([sys.executable, "-c", "pass"])
    exited.wait()
    running = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        names = {"running_old": running.pid, "exited_old": exited.pid, "exited_new": exited.pid}
        for name, pid in names.items():
            folder = tmp_path / f"lumensynth-own-copy-run-{name}"
            folder.mkdir()
            (folder / "settings.json").write_text("{}", encoding="utf-8")
            _ps(f"Set-OwnCopyOwner '{folder}' {pid}")
            if name.endswith("_old"):
                _age(f"{folder}.owner", 2)
                _age(folder, 2)
        unowned_old = tmp_path / "lumensynth-own-copy-run-unowned_old"
        unowned_new = tmp_path / "lumensynth-own-copy-run-unowned_new"
        old_style = tmp_path / "lumensynth-own-copy-8796"     # an older own_copy.ps1's: never ours
        for folder in (unowned_old, unowned_new, old_style):
            folder.mkdir()
        _age(unowned_old, 2)
        _age(old_style, 2)

        _ps(f"Remove-StaleOwnCopyFolders '{tmp_path}'")

        left = sorted(p.name for p in tmp_path.iterdir())
    finally:
        running.kill()
        running.wait()
    assert left == sorted([
        "lumensynth-own-copy-8796",
        "lumensynth-own-copy-run-exited_new", "lumensynth-own-copy-run-exited_new.owner",
        "lumensynth-own-copy-run-running_old", "lumensynth-own-copy-run-running_old.owner",
        "lumensynth-own-copy-run-unowned_new",
    ])


def test_a_later_process_with_the_owners_pid_does_not_hold_the_folder(tmp_path):
    running = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        folder = tmp_path / "lumensynth-own-copy-run-reused"
        folder.mkdir()
        (tmp_path / "lumensynth-own-copy-run-reused.owner").write_text(f"{running.pid} 12345", encoding="ascii")
        _age(f"{folder}.owner", 2)
        _age(folder, 2)

        held = _ps(f"Test-OwnCopyHeld '{folder}'")
    finally:
        running.kill()
        running.wait()
    assert held == "False"


def test_an_owner_file_it_cannot_read_is_judged_by_age_and_never_stops_the_sweep(tmp_path):
    for name, text in (("garbled", "abc"), ("empty", "")):
        folder = tmp_path / f"lumensynth-own-copy-run-{name}"
        folder.mkdir()
        owner = tmp_path / f"lumensynth-own-copy-run-{name}.owner"
        owner.write_text(text, encoding="ascii")
        _age(owner, 2)
        _age(folder, 2)

    _ps(f"Remove-StaleOwnCopyFolders '{tmp_path}'")

    assert list(tmp_path.iterdir()) == []


def test_a_dead_copys_folder_written_lately_is_kept(tmp_path):
    exited = subprocess.Popen([sys.executable, "-c", "pass"])
    exited.wait()
    folder = tmp_path / "lumensynth-own-copy-run-ran-long"
    folder.mkdir()
    _ps(f"Set-OwnCopyOwner '{folder}' {exited.pid}")
    _age(f"{folder}.owner", 3)             # started three hours ago...
    (folder / "self-test.json").write_text("{}", encoding="utf-8")   # ...and wrote this as it ended

    assert _ps(f"Test-OwnCopyHeld '{folder}'") == "True"


def test_picked_ports_never_repeat_one_given():
    slot0 = json.loads(_ps("Get-OwnCopySlotPorts 0 | ConvertTo-Json -Compress"))
    ports = _find(f"@{{OscPort = {slot0['FeedbackPort']}}}")

    assert ports["OscPort"] == slot0["FeedbackPort"]
    assert len(_all(ports)) == 7


# Stopping a copy (scoobiekw/MagicLumenSynth#255): the venv's python.exe and a one-file exe each run the
# app in a child process, so stopping only the process Start-Process started could leave the app
# running with the copy's ports. These stand in a parent that starts a child serving a port and
# doesn't take it down when it is stopped, as a one-file exe's bootloader does.

_CHILD = ("import socket, sys, time; s = socket.socket(); s.bind(('127.0.0.1', int(sys.argv[1]))); s.listen(); "
          "time.sleep(120)")
_PARENT = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2]]); time.sleep(120)"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serving(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _running(pid):
    return _ps(f"[bool](Get-Process -Id {pid} -ErrorAction SilentlyContinue)") == "True"


def _wait_until(test, seconds=30):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if test():
            return True
        time.sleep(0.2)
    return False


@pytest.fixture
def one_file_copy(tmp_path):
    """A parent and the child it starts serving a port, with the owner file own_copy.ps1 writes."""
    port = _free_port()
    parent = subprocess.Popen([sys.executable, "-c", _PARENT, _CHILD, str(port)])
    try:
        assert _wait_until(lambda: _serving(port))
        folder = tmp_path / "lumensynth-own-copy-run-stand-in"
        folder.mkdir()
        server = int(_ps(f"Find-OwnCopyServer {parent.pid} {port}"))
        _ps(f"Set-OwnCopyOwner '{folder}' {parent.pid} {server}")
        yield parent, server, port
    finally:
        _ps(f"Get-OwnCopyTree {parent.pid} | ForEach-Object {{ Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }}")
        parent.kill()
        parent.wait()


def test_finds_the_child_that_serves_the_page(one_file_copy):
    parent, server, port = one_file_copy

    assert server != parent.pid
    assert int(_ps(f"Get-OwnCopyTree {parent.pid} | Select-Object -Last 1")) == server


@pytest.mark.parametrize("by", ["server", "launcher"])
def test_stopping_a_copy_stops_its_children_and_frees_its_ports(one_file_copy, tmp_path, by):
    parent, server, port = one_file_copy

    stopped = _ps(f"Stop-OwnCopy {server if by == 'server' else parent.pid} '{tmp_path}'").split()

    assert {parent.pid, server} <= {int(s) for s in stopped}
    assert not _running(server) and parent.wait(10) is not None
    # by who listens there: another test may have been given the port as soon as it was free
    listening = _ps(f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue).OwningProcess")
    assert not {int(s) for s in listening.split()} & {int(s) for s in stopped}


def test_refuses_a_process_that_is_not_one_of_its_copies(tmp_path):
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        folder = tmp_path / "lumensynth-own-copy-run-reused"      # its pid, but another process's start time
        folder.mkdir()
        (tmp_path / "lumensynth-own-copy-run-reused.owner").write_text(f"{other.pid} 12345", encoding="ascii")

        for root in (tmp_path, tmp_path / "nothing-here"):
            done = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                                   f". '{LIB}'; Stop-OwnCopy {other.pid} '{root}'"],
                                  capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
            assert "is not a running copy" in done.stderr
            assert other.poll() is None
    finally:
        other.kill()
        other.wait()


def _listening(ports, owners):
    """How many of `ports` the processes `owners` still listen on (TCP) or hold (UDP). Only the
    copy's own: another program may hold the same number in the other protocol (Roon's
    RAATServer listens on TCP 9200, the copy's first OSC port, which is UDP)."""
    return _ps("@(" + ", ".join(map(str, ports)) + " | ForEach-Object { "
               "Get-NetTCPConnection -LocalPort $_ -State Listen -ErrorAction SilentlyContinue; "
               "Get-NetUDPEndpoint -LocalPort $_ -ErrorAction SilentlyContinue } | "
               "Where-Object { @(" + ", ".join(map(str, owners)) + ") -contains $_.OwningProcess }).Count")


STOP_TIMEOUT = 120     # s for -Stop: its own 15 s wait for the processes to go, and PowerShell and CIM on a busy PC
SCRIPT_SLACK = 60      # s beyond the script's own waits: PowerShell's start, the port pick, the sweep, on a busy PC


def _start_copy(run):
    """Runs own_copy.ps1 to start a copy, allowed as long as the script itself may wait: for another
    run to finish starting its copy (the lock), then for its own copy's page. On this PC, the Windows
    runner, other sessions' copies start and run beside the tests (#585). If even that runs out, it
    stops what the script had started before failing, so no copy is left running to load the next run."""
    waits = sum(int(s) for s in _ps("\"$OwnCopyLockSeconds $OwnCopyStartSeconds\"").split())
    script = subprocess.Popen(run + ["-Python", sys.executable, "-Extra", "--size 320x180"], cwd=ROOT,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, stdin=subprocess.DEVNULL)
    try:
        out, err = script.communicate(timeout=waits + SCRIPT_SLACK)
    except subprocess.TimeoutExpired:
        try:
            _ps(f"$t = @(Get-OwnCopyTree {script.pid}); [array]::Reverse($t); "      # children first, as -Stop does
                "$t | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }")
        finally:
            script.kill()
            script.communicate()
        raise
    return subprocess.CompletedProcess(script.args, script.returncode, out, err)


def test_the_script_stops_a_real_copy_the_way_it_says():
    script = os.path.join(ROOT, "tools", "own_copy.ps1")
    run = [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script]
    started = _start_copy(run)
    lines = started.stdout.splitlines()
    pid = int(lines[0].split()[1]) if lines and lines[0].startswith("pid ") else 0
    try:
        assert pid, started.stdout + started.stderr
        ports = [int(v) for v in lines[1].split()[2::2]]
        ports.append(ports[-1] + 1)                       # RTP-MIDI's data port
        tree = [int(i) for i in _ps(f"Get-OwnCopyTree {pid}").split()]
        stop = lines[2].split()
        assert stop[:4] == ["stop", "powershell", "-File", "tools\\own_copy.ps1"] and stop[4:6] == ["-Stop", str(pid)]

        stopped = subprocess.run(run + ["-Stop", str(pid)], cwd=ROOT, capture_output=True, text=True,
                                 timeout=STOP_TIMEOUT, stdin=subprocess.DEVNULL)

        assert stopped.returncode == 0, stopped.stdout + stopped.stderr
        assert not [i for i in tree if _running(i)]
        assert _wait_until(lambda: _listening(ports, tree) == "0", 30)     # each look starts a PowerShell
    finally:
        if pid:
            subprocess.run(run + ["-Stop", str(pid)], cwd=ROOT, capture_output=True, timeout=STOP_TIMEOUT,
                           stdin=subprocess.DEVNULL)
