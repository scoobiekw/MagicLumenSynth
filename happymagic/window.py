"""HappyMagic's window: drop videos or folders on it, press Convert, and each clip's row says how it went."""
import ctypes
import os
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog
from tkinter import messagebox
from tkinter import ttk

from . import convert
from .drop import Drops

TITLE = "HappyMagic"
BACK, PANEL, LINE, TEXT, QUIET, ACCENT, INK = "#15131c", "#1f1c2a", "#4a4363", "#f2eefc", "#a79fc2", "#ffc83d", "#1a1405"
COLORS = {convert.DONE: "#7fdc9b", convert.CHECK: "#ffc83d", convert.SKIPPED: QUIET, convert.FAILED: "#ff8a80", "now": ACCENT}
BESIDE = "a HAP folder beside the originals"
EVERY = 80                      # ms between looks at what was dropped and what the threads say


class Row:
    def __init__(self, clip):
        self.clip, self.state, self.result = clip, convert.WAITING, None


class Window:
    def __init__(self, root, tool=None):
        self.root, self.tool = root, tool or convert.ffmpeg()
        self.rows = {}                          # the list's row id: Row, in its order
        self.dropped = []                       # what was dropped or added, to look in again when `nested` changes
        self.left = set()                       # clips taken off the list: not listed again until dropped again
        self.others, self.unread = 0, []
        self.out = None                         # the folder chosen for the copies; None: beside the originals
        self.converter = None                   # while converting
        self.now, self.share = None, 0.0        # the row under way, and how far
        self.asked = 0                          # counts the looks: an older one's answer is dropped
        self.looking = False
        self.stopping = False
        self.said = queue.SimpleQueue()         # what the threads have for the window: functions to call
        self.nested = tk.BooleanVar(root, True)
        self.drops = None                       # listen()
        self._build()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._tell()
        self._tick()

    # ------------------------------------------------------------ the window
    def _build(self):
        root, s = self.root, self.root.winfo_fpixels("1i") / 96
        self.px = px = lambda n: round(n * s)
        root.title(TITLE)
        root.configure(bg=BACK)
        root.minsize(px(560), px(460))
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, borderwidth=0, rowheight=px(26), font=("Segoe UI", 10))
        style.configure("Treeview.Heading", background=BACK, foreground=QUIET, borderwidth=0, relief="flat", font=("Segoe UI", 9))
        style.map("Treeview", background=[("selected", "#3a3357")], foreground=[])
        style.map("Treeview.Heading", background=[("active", BACK)])
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure("Vertical.TScrollbar", background=LINE, troughcolor=PANEL, borderwidth=0, arrowcolor=TEXT, relief="flat", gripcount=0,
                        bordercolor=PANEL, lightcolor=LINE, darkcolor=LINE)
        style.map("Vertical.TScrollbar", background=[("disabled", PANEL)])
        style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=PANEL, borderwidth=0, thickness=px(6),
                        bordercolor=PANEL, lightcolor=ACCENT, darkcolor=ACCENT)

        foot = tk.Frame(root, bg=BACK)          # packed first: a small window keeps it
        foot.pack(side="bottom", fill="x", padx=px(18), pady=(px(6), px(16)))
        self.go = self._button(foot, "Convert", self.press, strong=True)
        self.go.pack(side="right")
        self.show = self._button(foot, "Open copies", self.open_copies)
        self.show.pack(side="right", padx=px(8))
        self.clear = self._button(foot, "Clear", self.empty)
        self.clear.pack(side="right")
        self.summary = tk.Label(foot, bg=BACK, fg=QUIET, font=("Segoe UI", 10), anchor="w", justify="left", wraplength=px(330))
        self.summary.pack(side="left", fill="x", expand=True)
        foot.bind("<Configure>", lambda e: self.summary.configure(
            wraplength=max(px(120), e.width - sum(b.winfo_reqwidth() for b in (self.go, self.show, self.clear)) - px(24))))
        self.bar = ttk.Progressbar(root, maximum=1.0)
        self.bar.pack(side="bottom", fill="x", padx=px(18), pady=px(8))

        self.zone = tk.Canvas(root, bg=BACK, height=px(118), highlightthickness=0, cursor="hand2")
        self.zone.pack(fill="x", padx=px(18), pady=(px(18), px(10)))
        self.zone.bind("<Configure>", self._draw_zone)
        self.zone.bind("<Button-1>", lambda e: self.pick_files())

        options = tk.Frame(root, bg=BACK)
        options.pack(fill="x", padx=px(18))
        self._button(options, "Add files…", self.pick_files).pack(side="left")
        self._button(options, "Add folder…", self.pick_folder).pack(side="left", padx=px(8))
        self.deep = tk.Checkbutton(options, text="Include folders inside folders", variable=self.nested, command=self.look_again, bg=BACK, fg=TEXT,
                                   selectcolor=PANEL, activebackground=BACK, activeforeground=TEXT, disabledforeground=QUIET,
                                   font=("Segoe UI", 10), bd=0, highlightthickness=0)
        self.deep.pack(side="right")
        save = tk.Frame(root, bg=BACK)
        save.pack(fill="x", padx=px(18), pady=px(8))
        self.change = self._button(save, "Change…", self.pick_out)
        self.change.pack(side="right")
        self.beside = self._button(save, "Beside originals", lambda: self.save_to(None))
        self.where = tk.Label(save, text=f"Copies go in {BESIDE}", bg=BACK, fg=QUIET, font=("Segoe UI", 10), anchor="w")
        self.where.pack(side="left", fill="x", expand=True)

        box = tk.Frame(root, bg=PANEL)
        box.pack(fill="both", expand=True, padx=px(18), pady=(px(4), 0))
        self.list = ttk.Treeview(box, columns=("state",), show="tree headings", selectmode="browse")
        self.list.heading("#0", text="Clip", anchor="w")
        self.list.heading("state", text="", anchor="w")
        self.list.column("#0", width=px(270), stretch=True)
        self.list.column("state", width=px(330), stretch=True)
        bar = ttk.Scrollbar(box, command=self.list.yview)
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.list.pack(side="left", fill="both", expand=True)
        for state, color in COLORS.items():
            self.list.tag_configure(state, foreground=color)
        self.list.bind("<Double-1>", lambda e: self.explain())
        self.list.bind("<Return>", lambda e: self.explain())
        self.list.bind("<Delete>", lambda e: self.leave_out())

    def _button(self, parent, text, command, strong=False):
        return tk.Button(parent, text=text, command=command, font=("Segoe UI Semibold" if strong else "Segoe UI", 10), relief="flat", bd=0,
                         bg=ACCENT if strong else "#332d49", fg=INK if strong else TEXT, activebackground="#ffdb80" if strong else LINE,
                         activeforeground=INK if strong else TEXT, disabledforeground="#8a8699" if not strong else "#7d6a34",
                         padx=self.px(14), pady=self.px(5), cursor="hand2")

    def _draw_zone(self, event):
        c, px, w, h = self.zone, self.px, event.width, event.height
        c.delete("all")
        c.create_rectangle(2, 2, w - 3, h - 3, outline=ACCENT, dash=(6, 4), fill=PANEL)
        c.create_text(w / 2, h / 2 - px(12), text="Drop videos or folders here", fill=TEXT, font=("Segoe UI Semibold", 15))
        c.create_text(w / 2, h / 2 + px(18), text="They become HAP. Your originals stay as they are.", fill=QUIET, font=("Segoe UI", 10))

    def listen(self):
        """Take what is dropped on the window from now on. Once it is shown: until then Tk has no frame for it."""
        self.root.update()
        self.drops = Drops(self.root)

    # ------------------------------------------------------------ what to convert
    def add(self, paths):
        """Look in `paths` for clips, and list them. Dropped again, a clip that was finished waits again: it
        may have changed (one that hasn't is skipped then)."""
        paths = [os.path.abspath(p) for p in paths]
        if not paths:
            return
        for iid, row in list(self.rows.items()):
            here = convert.key(row.clip.path)
            if iid != self.now and any(here == convert.key(p) or here.startswith(os.path.join(convert.key(p), "")) for p in paths):
                self._drop(iid)
        self.left = {k for k in self.left if not any(k == convert.key(p) or k.startswith(os.path.join(convert.key(p), "")) for p in paths)}
        known = set(map(convert.key, self.dropped))
        self.dropped += [p for p in paths if convert.key(p) not in known]
        self.look_again()

    def look_again(self):
        """List what the things dropped hold now: the clips not yet converted, by what is ticked."""
        self.asked += 1
        self.looking = True
        asked, dropped, nested, out = self.asked, list(self.dropped), self.nested.get(), self.out

        def look():
            found = convert.find(dropped, nested, out, stop=lambda: asked != self.asked)
            self.said.put(lambda: asked == self.asked and self._found(*found))
        threading.Thread(target=look, daemon=True).start()
        self._tell()

    def _found(self, clips, others, unread):
        self.looking, self.others, self.unread = False, others, unread
        here = {convert.key(c.path) for c in clips}
        for iid, row in list(self.rows.items()):
            if row.state == convert.WAITING and iid != self.now and convert.key(row.clip.path) not in here:
                self._drop(iid)
        listed = {convert.key(r.clip.path) for r in self.rows.values()} | self.left
        for clip in clips:
            if convert.key(clip.path) not in listed:
                self.rows[self.list.insert("", "end", text=clip.shown, values=("Waiting",))] = Row(clip)
        self._tell()

    def _drop(self, iid):
        del self.rows[iid]
        self.list.delete(iid)

    def leave_out(self):
        """Take the chosen row off the list."""
        for iid in self.list.selection():
            if iid != self.now:
                self.left.add(convert.key(self.rows[iid].clip.path))
                self._drop(iid)
        self._tell()

    def empty(self):
        for iid in [i for i in self.rows if i != self.now]:
            self._drop(iid)
        self.asked += 1
        self.looking, self.dropped, self.left, self.others, self.unread = False, [], set(), 0, []
        self._tell()

    def pick_files(self):
        kinds = " ".join(f"*{k}" for k in sorted(convert.VIDEOS))
        self.add(filedialog.askopenfilenames(parent=self.root, title="Videos to convert", filetypes=[("Videos", kinds), ("All files", "*.*")]))

    def pick_folder(self):
        folder = filedialog.askdirectory(parent=self.root, title="A folder of videos", mustexist=True)
        if folder:
            self.add([folder])

    def pick_out(self):
        folder = filedialog.askdirectory(parent=self.root, title="Where the HAP copies go", initialdir=self.out)
        if folder:
            self.save_to(os.path.abspath(folder))

    def save_to(self, folder):
        self.out = folder
        self.where.configure(text=f"Copies go in {folder or BESIDE}")
        if folder:
            self.beside.pack(side="right", padx=self.px(8))
        else:
            self.beside.pack_forget()
        if self.dropped:
            self.look_again()

    # ------------------------------------------------------------ converting
    def press(self):
        """The big button: Convert, or Stop while it converts."""
        if self.converter is not None:
            self.stopping = True
            self.converter.stop()
            self._tell()
            return
        why = convert.refusal(self.tool)
        if why:
            messagebox.showerror(TITLE, why, parent=self.root)
            return
        for iid, row in self.rows.items():
            if row.state == convert.FAILED:             # pressed again: try those again
                self._set(iid, convert.WAITING, "Waiting")
        self.converter, self.stopping = convert.Converter(self.tool), False
        self._next()

    def _next(self):
        """Start on the next clip that waits, or end."""
        self.now = None if self.stopping else next((i for i, r in self.rows.items() if r.state == convert.WAITING), None)
        self.share = 0.0
        if self.now is None:
            self.converter = None
            self._tell()
            return
        iid, converter, clip, out = self.now, self.converter, self.rows[self.now].clip, self.out
        self._set(iid, convert.WAITING, "Starting…", "now")
        self.list.see(iid)

        def work():
            if os.name == "nt":                         # the computer stays awake as long as this thread lives
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
            result = converter.convert(clip, out, lambda share: self.said.put(lambda: self._along(iid, share)))
            self.said.put(lambda: self._ended(iid, result))
        threading.Thread(target=work, daemon=True).start()
        self._tell()

    def _along(self, iid, share):
        if iid == self.now:
            self.share = share
            self.list.set(iid, "state", f"Converting… {share:.0%}")
            self._tell()

    def _ended(self, iid, result):
        if result.state == convert.STOPPED:
            self._set(iid, convert.WAITING, "Waiting")
        else:
            self._set(iid, result.state, result.text, result.state)
            self.rows[iid].result = result
        self._next()

    def _set(self, iid, state, text, tag=""):
        self.rows[iid].state = state
        self.list.item(iid, values=(text,), tags=(tag,) if tag else ())

    # ------------------------------------------------------------ what it says
    def counts(self):
        states = [r.state for r in self.rows.values()]
        return {s: states.count(s) for s in (convert.WAITING, convert.DONE, convert.CHECK, convert.SKIPPED, convert.FAILED)}

    def _tell(self):
        """The line at the bottom, the bar and the buttons, as things are."""
        n, total = self.counts(), len(self.rows)
        ended = total - n[convert.WAITING]
        busy = self.converter is not None
        left = [f"{self.others} other file{'s' * (self.others != 1)} skipped"] if self.others else []
        left += [f"{len(self.unread)} couldn't be read"] if self.unread else []
        if busy:
            text = "Stopping…" if self.stopping else f"Converting {ended + 1} of {total}"
        elif self.looking:
            text = "Looking for videos…"
        elif not total:
            text = "No videos in there. " + ". ".join(left) if self.dropped else ""
        elif n[convert.WAITING]:
            text = ". ".join([f"{n[convert.WAITING]} clip{'s' * (n[convert.WAITING] != 1)} to convert", *left])
        else:
            size = sum(r.result.size for r in self.rows.values() if r.result)
            made = n[convert.DONE] + n[convert.CHECK]
            parts = [f"{made} converted" + (f" ({convert.megabytes(size)})" if made else "")]
            parts += [f"{n[convert.SKIPPED]} skipped"] if n[convert.SKIPPED] else []
            parts += [f"{n[convert.FAILED]} failed: double-click it to see why"] if n[convert.FAILED] else []
            text = "Finished. " + ", ".join(parts)
        self.summary.configure(text=text)
        self.bar.configure(value=(ended + self.share) / total if total else 0)
        self.go.configure(text="Stop" if busy else "Try again" if n[convert.FAILED] and not n[convert.WAITING] else "Convert",
                          state="normal" if busy and not self.stopping or not busy and not self.looking and (n[convert.WAITING] or n[convert.FAILED]) else "disabled")
        self.show.configure(state="normal" if self._copy() else "disabled")
        self.clear.configure(state="normal" if self.rows or self.dropped else "disabled")
        for b in (self.deep, self.change, self.beside):
            b.configure(state="disabled" if busy else "normal")

    def _copy(self):
        """The newest copy there is, or None."""
        return next((r.result.path for r in reversed(self.rows.values()) if r.result and r.result.path), None)

    def explain(self):
        """The chosen row: what went wrong, or its copy in Explorer."""
        row = self.rows.get(next(iter(self.list.selection()), None))
        if row is None or row.result is None:
            return
        if row.result.more:
            messagebox.showinfo(TITLE, f"{row.clip.path}\n\n{row.result.text}\n\n{row.result.more[:1500]}", parent=self.root)
        elif row.result.path:
            reveal(row.result.path)

    def open_copies(self):
        path = self._copy()
        if path:
            reveal(path)

    # ------------------------------------------------------------ running
    def _tick(self):
        paths = self.drops.take() if self.drops else []
        if paths:
            self.add(paths)
        while not self.said.empty():
            self.said.get()()
        self.timer = self.root.after(EVERY, self._tick)

    def close(self):
        if self.converter is not None:
            if not messagebox.askokcancel(TITLE, "Stop converting and close? The clip under way is dropped; finished copies stay.", parent=self.root):
                return
        if self.converter is not None:                  # (it may have ended while that was asked)
            self.stopping = True
            self.converter.stop()
            self._wait_to_close()
        else:
            self._gone()

    def _wait_to_close(self):
        if self.converter is None:
            self._gone()
        else:
            self.root.after(EVERY, self._wait_to_close)

    def _gone(self):
        self.asked += 1                                 # a look under way ends
        self.root.after_cancel(self.timer)
        self.root.destroy()


def reveal(path):
    """Show the file at `path` in Explorer."""
    if os.path.exists(path):
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')


def run(paths=(), check=None):
    """The window, with `paths` in it. `check`, a place off the screen as Tk writes it: it goes there, and
    presses Convert itself once clips are listed (tools/check_happymagic.py)."""
    if os.name == "nt":
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MagicLumenSynth.HappyMagic")
    root = tk.Tk()
    root.attributes("-alpha", 0.0)                      # unseen until it is whole
    window = Window(root)
    icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "happymagic.ico")
    w, h = window.px(720), window.px(620)
    root.geometry(check or f"{w}x{h}+{(root.winfo_screenwidth() - w) // 2}+{max(0, (root.winfo_screenheight() - h) // 2 - window.px(30))}")
    if os.name == "nt":
        root.iconbitmap(default=icon)
        root.update()
        dark = ctypes.c_int(1)                          # a dark title bar
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(int(root.frame(), 16)), 20, ctypes.byref(dark), 4)
    root.attributes("-alpha", 1.0)
    window.listen()
    window.add(paths)

    def press():
        if window.rows and not window.looking:
            window.go.invoke()
        else:
            root.after(500, press)
    if check:
        root.after(1500, press)
    root.mainloop()
