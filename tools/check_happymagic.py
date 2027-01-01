"""Check a built HappyMagic.exe as it is used: drop a folder on its window from outside, as Explorer does, and
watch it convert. The window stays off the screen. The folder's clips are only read; its HAP folder is made.

    python tools/check_happymagic.py dist/HappyMagic.exe "D:\\a copy of some clips" --pictures build/check

Prints how long it took to open, its copies, and what it says at the end (from the pictures). Windows only."""
import argparse
import ctypes
import os
import struct
import subprocess
import sys
import time
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLACE = "720x620-6000+0"


def window_of(pids):
    """The HappyMagic window of one of these processes, or None."""
    user, found = ctypes.WinDLL("user32"), []

    def each(h, _):
        name, owner = ctypes.create_unicode_buffer(99), wintypes.DWORD()
        user.GetWindowTextW(ctypes.c_void_p(h), name, 99)
        user.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(owner))
        if name.value == "HappyMagic" and owner.value in pids:
            found.append(h)
        return True
    user.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(each), None)
    return found[0] if found else None


def family(pid):
    """A one-file exe is two processes."""
    said = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-CimInstance Win32_Process -Filter 'ParentProcessId={pid}').ProcessId"],
                          capture_output=True, text=True).stdout
    return {pid, *map(int, said.split())}


def drop(window, path):
    kernel, user = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
    kernel.GlobalAlloc.restype = kernel.GlobalLock.restype = ctypes.c_void_p
    kernel.GlobalAlloc.argtypes = ctypes.c_uint, ctypes.c_size_t
    kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = (ctypes.c_void_p,)
    user.PostMessageW.argtypes = ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p
    data = struct.pack("<IiiII", 20, 0, 0, 0, 1) + (path + "\0\0").encode("utf-16-le")
    memory = kernel.GlobalAlloc(0x42, len(data))
    ctypes.memmove(kernel.GlobalLock(memory), data, len(data))
    kernel.GlobalUnlock(memory)
    return bool(user.PostMessageW(window, 0x0233, memory, None))


def copies(folder):
    return sorted((os.path.relpath(os.path.join(d, f), folder), os.path.getsize(os.path.join(d, f)))
                  for d, _, files in os.walk(os.path.join(folder, "HAP")) for f in files)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("exe")
    parser.add_argument("folder")
    parser.add_argument("--pictures", default="", help="start of the names of the window's pictures")
    parser.add_argument("--wait", type=float, default=60.0, help="most seconds to wait for the copies")
    args = parser.parse_args()
    folder = os.path.abspath(args.folder)
    command = [os.path.abspath(args.exe)] if args.exe.endswith(".exe") else [sys.executable, "-m", args.exe]
    start = time.monotonic()
    p = subprocess.Popen([*command, "--check", PLACE], cwd=ROOT)

    def picture(name):
        if args.pictures:
            done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(ROOT, "tools", "window_shot.ps1"),
                                   "-Title", "HappyMagic", "-ProcessId", str(p.pid), "-Out", f"{args.pictures}_{name}.png"], capture_output=True, text=True)
            print((done.stdout or done.stderr).strip()[:200])
    try:
        window = None
        while window is None:
            if time.monotonic() - start > 60 or p.poll() is not None:
                sys.exit("no window")
            time.sleep(0.2)
            window = window_of(family(p.pid))
        print(f"its window after {time.monotonic() - start:.1f} s")
        time.sleep(1)
        picture("empty")
        if not drop(window, folder):
            sys.exit("the drop wasn't taken")
        end, before = time.monotonic() + args.wait, None
        while time.monotonic() < end:
            now = copies(folder)
            if now and now == before and not any(f.endswith(".part") for f, _ in now):
                break
            if before is None and now:
                picture("converting")
            before = now
            if not now and time.monotonic() > end - args.wait + 12:
                sys.exit("nothing was converted")
            time.sleep(1)
        time.sleep(1)
        picture("finished")
        for name, size in copies(folder):
            print(f"  {name}  {size / 1e6:.1f} MB")
        ctypes.WinDLL("user32").PostMessageW(ctypes.c_void_p(window), 0x0010, None, None)       # its close button
        print("closed, exit", p.wait(15))
    finally:
        if p.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)


if __name__ == "__main__":
    main()
