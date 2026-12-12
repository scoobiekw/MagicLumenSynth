"""tools/own_copy.ps1's ports and settings folder (scoobiekw/MagicLumenSynth#250).

Several sessions each start their own copy of the app at once, so each run picks ports nobody holds
and a settings folder of its own, and deletes only its own run folders that no running copy holds.
These call tools/own_copy_lib.ps1's functions directly; none starts the app. Other copies may be
running on this PC while the tests run, so none assumes a slot is free: each holds ports itself.
"""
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
USER_DEFAULTS = {8775, 9010, 9011, 5004, 5005}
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
    return {ports["Port"], ports["OscPort"], ports["FeedbackPort"], ports["RtpMidiPort"], ports["RtpMidiPort"] + 1}


def test_picks_ports_that_are_none_of_the_users_or_the_old_fixed_ones():
    ports = _find()

    assert len(_all(ports)) == 5
    assert not _all(ports) & (USER_DEFAULTS | OLD_FIXED)


def test_skips_a_slot_whose_page_port_someone_holds():
    first = _find()
    with socket.socket() as held:
        held.bind(("127.0.0.1", first["Port"]))     # as a running copy's page is bound
        held.listen()
        ports = _find()

    assert ports["Port"] != first["Port"]
    assert first["Port"] not in _all(ports)


@pytest.mark.parametrize("key,offset", [("OscPort", 0), ("RtpMidiPort", 1)])
def test_skips_a_slot_whose_udp_port_someone_holds(key, offset):
    first = _find()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as held:
        held.bind(("0.0.0.0", first[key] + offset))
        ports = _find()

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
    assert len(_all(ports)) == 5
