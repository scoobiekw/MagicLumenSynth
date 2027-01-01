"""Files dropped on a Tk window from Explorer, with nothing but Windows itself (WM_DROPFILES)."""
import ctypes
import os
import queue

WM_DROPFILES = 0x0233
GWLP_WNDPROC = -4
GA_ROOT = 2


class Drops:
    """Takes the files and folders dropped on `root`'s window, and hands them over as paths: take()."""

    def __init__(self, root):
        self.waiting = queue.SimpleQueue()
        if os.name != "nt":
            return
        user, shell = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32")
        handle, number = ctypes.c_void_p, ctypes.c_ssize_t
        procedure = ctypes.WINFUNCTYPE(number, handle, ctypes.c_uint, ctypes.c_size_t, number)
        user.GetAncestor.argtypes, user.GetAncestor.restype = (handle, ctypes.c_uint), handle
        user.SetWindowLongPtrW.argtypes, user.SetWindowLongPtrW.restype = (handle, ctypes.c_int, handle), handle
        user.CallWindowProcW.argtypes, user.CallWindowProcW.restype = (handle, handle, ctypes.c_uint, ctypes.c_size_t, number), number
        shell.DragQueryFileW.argtypes, shell.DragQueryFileW.restype = (handle, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_uint), ctypes.c_uint
        shell.DragFinish.argtypes = shell.DragAcceptFiles.argtypes = None
        root.update_idletasks()
        window = user.GetAncestor(root.winfo_id(), GA_ROOT)

        def received(hwnd, message, word, long):
            if message != WM_DROPFILES:
                return user.CallWindowProcW(self._before, hwnd, message, word, long)
            # Nothing of Tk's here: this runs inside its message loop. take() is called from the window's own timer
            paths = []
            for n in range(shell.DragQueryFileW(word, 0xFFFFFFFF, None, 0)):
                text = ctypes.create_unicode_buffer(shell.DragQueryFileW(word, n, None, 0) + 1)
                shell.DragQueryFileW(word, n, text, len(text))
                paths.append(text.value)
            shell.DragFinish(handle(word))
            self.waiting.put(paths)
            return 0

        self._received = procedure(received)        # kept: Windows calls it as long as the window lives
        self._before = user.SetWindowLongPtrW(window, GWLP_WNDPROC, ctypes.cast(self._received, handle))
        shell.DragAcceptFiles(handle(window), True)

    def take(self):
        """The paths dropped since the last call."""
        paths = []
        while not self.waiting.empty():
            paths += self.waiting.get()
        return paths
