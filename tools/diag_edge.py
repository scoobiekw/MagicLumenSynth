"""Diagnostic only (not for merging): why headless Edge quits at once under the self-hosted runner."""
import ctypes
import ctypes.wintypes as w
import os
import subprocess
import tempfile
import time

k = ctypes.WinDLL("kernel32", use_last_error=True)


class BASIC(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", w.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", w.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD)]


class EXT(ctypes.Structure):
    _fields_ = [("Basic", BASIC), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


k.GetCurrentProcess.restype = w.HANDLE
k.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, ctypes.c_void_p]
k.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
injob = w.BOOL()
k.IsProcessInJob(k.GetCurrentProcess(), None, ctypes.byref(injob))
print("in a job:", bool(injob.value))
ext = EXT()
ok = k.QueryInformationJobObject(None, 9, ctypes.byref(ext), ctypes.sizeof(ext), None)
print("extended limits:", ok, hex(ext.Basic.LimitFlags), "active process limit", ext.Basic.ActiveProcessLimit)
ui = w.DWORD()
ok = k.QueryInformationJobObject(None, 4, ctypes.byref(ui), 4, None)
print("UI restrictions:", ok, hex(ui.value))
print("session:", os.environ.get("SESSIONNAME"), "user:", os.environ.get("USERNAME"))
print("env names:", sorted(os.environ))
print(subprocess.run(["whoami", "/groups", "/priv"], capture_output=True, text=True, errors="replace").stdout)
for n in ("TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "SESSIONNAME", "UPDATEFILE", "VERBOSE_ARG", "PATHEXT", "ComSpec"):
    print(n, "=", os.environ.get(n))

edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
def edges():
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | ForEach-Object { \"$($_.ProcessId) <- $($_.ParentProcessId): $($_.CommandLine)\" }"], capture_output=True, text=True, errors="replace").stdout
    return [l[:300] for l in out.splitlines() if l.strip()]


for extra in ([], ["--do-not-de-elevate"], ["--no-sandbox", "--disable-gpu"]):
    prof = tempfile.mkdtemp(prefix="diag-edge-")
    log = os.path.join(prof, "..", os.path.basename(prof) + ".log")
    with open(log, "w+b") as f:
        p = subprocess.Popen([edge, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={prof}",
                              "--no-first-run", "--enable-logging", f"--log-file={log}.chrome", "--v=1", *extra, "about:blank"],
                             stdout=f, stderr=subprocess.STDOUT)
        time.sleep(1.5)
        print("edge processes 1.5 s in:", edges())
        end = time.time() + 20
        while time.time() < end and not os.path.exists(os.path.join(prof, "DevToolsActivePort")):
            time.sleep(0.2)
        print("==", extra or "plain", "port:", os.path.exists(os.path.join(prof, "DevToolsActivePort")),
              "exit code:", p.poll(), hex(p.poll() & 0xFFFFFFFF) if p.poll() is not None else "")
        if p.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        f.seek(0)
        print(f.read().decode(errors="replace")[-3000:])
    print("profile files:", os.listdir(prof))
    if os.path.exists(log + ".chrome"):
        print("chrome log:", open(log + ".chrome", errors="replace").read()[-4000:])
    else:
        print("no chrome log file")
