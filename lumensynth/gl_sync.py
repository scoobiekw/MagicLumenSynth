"""Fences on the host's GL context: whether the GPU has done the work queued before a point, asked
without waiting (scoobiekw/MagicLumenSynth#704).

A readback copies pixels into a pixel buffer without waiting, and a later frame maps the buffer.
Mapping waits if the GPU hasn't reached the copy yet, and some drivers finish everything queued
before they hand the buffer over. So a readback puts a fence after its copy (fence()), and the
frame that would map it asks done() first: a zero-timeout glClientWaitSync, which never blocks
(ARB_sync). Not done: the readback is passed over this frame and its picture is the last one, one
frame more. A readback passed over MAX_SKIPS frames is mapped anyway (overdue), so a fence that
never answers can only cost what mapping cost before.

moderngl has no fences (5.x, nor the 6 betas), so their GL functions come through ctypes from
the context current on the frame thread (functions(), which pixel_upload.py uses too):
wglGetProcAddress on Windows, eglGetProcAddress or glXGetProcAddressARB on Linux, the OpenGL
framework on macOS. They are called without letting go of the interpreter, as moderngl's own are: a
call takes microseconds, and getting the interpreter back from a busy thread up to 5 ms. Where none can be found, fence() gives None and done(None) is True: every
readback maps when due, as it did before fences.
"""
import ctypes
import ctypes.util
import logging
import sys

log = logging.getLogger(__name__)

GL_SYNC_GPU_COMMANDS_COMPLETE = 0x9117
GL_SYNC_FLUSH_COMMANDS_BIT = 0x0001
GL_ALREADY_SIGNALED = 0x911A
GL_CONDITION_SATISFIED = 0x911C

MAX_SKIPS = 1       # frames a readback may be passed over, not done, before it is mapped anyway:
                    # a Measurement lags a frame more at most


def overdue(asked, frame):
    """Whether a readback asked for on frame `asked` is mapped at `frame` even if its fence isn't
    done: it is due a frame after it was asked, and has been passed over MAX_SKIPS frames since."""
    return frame - asked > MAX_SKIPS


class Fences:
    """glFenceSync, a zero-timeout glClientWaitSync and glDeleteSync on the context current when
    made (the frame thread's), or none (`ok` False) where the driver's can't be found."""

    def __init__(self, functions=None):
        self._fence = self._wait = self._delete = None
        try:
            found = _functions() if functions is None else functions
        except (OSError, AttributeError, ValueError) as e:
            log.info("no GL fences (%s): readbacks map when due", e)
            found = None
        if found is not None:
            self._fence, self._wait, self._delete = found
        self.ok = found is not None

    def fence(self):
        """A fence after what is queued so far, or None (no fences here)."""
        if not self.ok:
            return None
        return self._fence(GL_SYNC_GPU_COMMANDS_COMPLETE, 0) or None

    def done(self, sync):
        """Whether the GPU has passed `sync` (deleting it if so), without waiting. None: True."""
        if sync is None:
            return True
        if self._wait(sync, GL_SYNC_FLUSH_COMMANDS_BIT, 0) in (GL_ALREADY_SIGNALED, GL_CONDITION_SATISFIED):
            self._delete(sync)
            return True
        return False

    def delete(self, sync):
        """Forget `sync` without asking (its readback was mapped anyway, or dropped)."""
        if sync is not None:
            self._delete(sync)


_PROTOS = {
    "glFenceSync": (ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint),
    "glClientWaitSync": (ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint64),
    "glDeleteSync": (None, ctypes.c_void_p),
}


def _functions():
    """(glFenceSync, glClientWaitSync, glDeleteSync) of the current context, or None."""
    return functions(_PROTOS)


def functions(protos):
    """The GL functions named in `protos` ({name: (result, *arguments)}, ctypes types) of the context
    current on this thread, as a tuple in that order, or None if one can't be found. For functions
    of OpenGL 1.2 and later: Windows finds no older ones this way."""
    if sys.platform == "win32":
        gl = ctypes.WinDLL("opengl32")
        gl.wglGetCurrentContext.restype = ctypes.c_void_p
        if not gl.wglGetCurrentContext():
            return None
        gl.wglGetProcAddress.argtypes = (ctypes.c_char_p,)
        gl.wglGetProcAddress.restype = ctypes.c_void_p
        return _resolve(gl.wglGetProcAddress, protos)
    if sys.platform == "darwin":
        gl = ctypes.PyDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")
        return tuple(_typed(getattr(gl, name), *types) for name, types in protos.items())
    egl_name = ctypes.util.find_library("EGL")
    if egl_name:
        egl = ctypes.CDLL(egl_name)
        egl.eglGetCurrentContext.restype = ctypes.c_void_p
        if egl.eglGetCurrentContext():
            egl.eglGetProcAddress.argtypes = (ctypes.c_char_p,)
            egl.eglGetProcAddress.restype = ctypes.c_void_p
            return _resolve(egl.eglGetProcAddress, protos)
    gl_name = ctypes.util.find_library("GL")
    if not gl_name:
        return None
    gl = ctypes.CDLL(gl_name)
    gl.glXGetCurrentContext.restype = ctypes.c_void_p
    if not gl.glXGetCurrentContext():
        return None
    gl.glXGetProcAddressARB.argtypes = (ctypes.c_char_p,)
    gl.glXGetProcAddressARB.restype = ctypes.c_void_p
    return _resolve(gl.glXGetProcAddressARB, protos)


def _resolve(get_proc, protos):
    out = []
    for name, types in protos.items():
        addr = get_proc(name.encode())
        if not addr:
            return None
        out.append(ctypes.PYFUNCTYPE(*types)(addr))
    return tuple(out)


def _typed(f, res, *args):
    f.restype, f.argtypes = res, args
    return f


_shared = None


def fences():
    """The process's Fences, made on first use with a context current (the frame thread's)."""
    global _shared
    if _shared is not None:
        return _shared
    found = Fences()
    if found.ok:                # none found (no context current here, say): asked again next time
        _shared = found
    return found
