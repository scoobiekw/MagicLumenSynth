"""Each FFGL plugin instance's own GL context (scoobiekw/MagicLumenSynth#175), on Windows (WGL).

A PluginContext shares textures with the host's context (moderngl's, current when it is made)
and is made current around each call into the plugin, the host's put back after. So nothing a
plugin does to GL state (blend, viewport, bound framebuffer, program) reaches moderngl, and the
host keeps no list of state to save and restore. Textures are shared; framebuffers aren't, so
the plugin's output framebuffer is made here, in its context, around the host's texture.

Fences order the work across the two contexts: the host fences after writing the plugin's
inputs and the plugin's context waits on it; the plugin's context fences after drawing and the
host waits on that before reading the output.

The context asks for a core profile at least as new as the host's 3.3; drivers give their newest
(FFGL 2 plugins ask for 4.1 in their shaders).
"""
import ctypes
import sys
from contextlib import contextmanager

GL_FRAMEBUFFER = 0x8D40
GL_COLOR_ATTACHMENT0 = 0x8CE0
GL_TEXTURE_2D = 0x0DE1
GL_COLOR_BUFFER_BIT = 0x4000
GL_SYNC_GPU_COMMANDS_COMPLETE = 0x9117
GL_TIMEOUT_IGNORED = 0xFFFFFFFFFFFFFFFF
GL_FRAMEBUFFER_COMPLETE = 0x8CD5

WGL_CONTEXT_MAJOR_VERSION_ARB = 0x2091
WGL_CONTEXT_MINOR_VERSION_ARB = 0x2092
WGL_CONTEXT_PROFILE_MASK_ARB = 0x9126
WGL_CONTEXT_CORE_PROFILE_BIT_ARB = 0x0001


class GLError(RuntimeError):
    """The plugin's GL context couldn't be made or used."""


def supported():
    """Whether plugin contexts can be made here (Windows: WGL)."""
    return sys.platform == "win32"


class _Functions:
    """The GL functions the host calls itself, from the context current when made."""
    _PROTOS = {
        "glGenFramebuffers": (None, ctypes.c_int, ctypes.POINTER(ctypes.c_uint)),
        "glDeleteFramebuffers": (None, ctypes.c_int, ctypes.POINTER(ctypes.c_uint)),
        "glBindFramebuffer": (None, ctypes.c_uint, ctypes.c_uint),
        "glFramebufferTexture2D": (None, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_int),
        "glCheckFramebufferStatus": (ctypes.c_uint, ctypes.c_uint),
        "glFenceSync": (ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint),
        "glWaitSync": (None, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint64),
        "glDeleteSync": (None, ctypes.c_void_p),
    }
    _GL11 = {
        "glViewport": (None, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int),
        "glClearColor": (None, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float),
        "glClear": (None, ctypes.c_uint),
        "glFlush": (None,),
        "glGetError": (ctypes.c_uint,),
    }

    def __init__(self, gl, wgl_get_proc):
        for name, (res, *args) in self._PROTOS.items():
            addr = wgl_get_proc(name.encode())
            if not addr:
                raise GLError(f"the GL driver has no {name}")
            setattr(self, name, ctypes.WINFUNCTYPE(res, *args)(addr))
        for name, (res, *args) in self._GL11.items():
            f = getattr(gl, name)
            f.restype, f.argtypes = res, args
            setattr(self, name, f)


class _Wgl:
    """opengl32's WGL entry points (one per process)."""
    _it = None

    def __init__(self):
        gl = self.gl = ctypes.WinDLL("opengl32")
        gl.wglGetCurrentContext.restype = ctypes.c_void_p
        gl.wglGetCurrentDC.restype = ctypes.c_void_p
        gl.wglMakeCurrent.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        gl.wglMakeCurrent.restype = ctypes.c_int
        gl.wglDeleteContext.argtypes = (ctypes.c_void_p,)
        gl.wglDeleteContext.restype = ctypes.c_int
        gl.wglGetProcAddress.argtypes = (ctypes.c_char_p,)
        gl.wglGetProcAddress.restype = ctypes.c_void_p

    @classmethod
    def get(cls):
        if cls._it is None:
            cls._it = cls()
        return cls._it


class HostContext:
    """The host's context (current when made): its handles, and the GL functions to fence with."""

    def __init__(self):
        if not supported():
            raise GLError("FFGL plugin contexts are made on Windows for now")
        w = _Wgl.get()
        self.rc, self.dc = w.gl.wglGetCurrentContext(), w.gl.wglGetCurrentDC()
        if not self.rc or not self.dc:
            raise GLError("no GL context is current to share with")
        self.f = _Functions(w.gl, w.gl.wglGetProcAddress)

    def make_current(self):
        if not _Wgl.get().gl.wglMakeCurrent(self.dc, self.rc):
            raise GLError("couldn't make the host's GL context current again")

    def fence(self):
        """A fence after what the host has queued so far (flushed, so another context sees it)."""
        sync = self.f.glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0)
        self.f.glFlush()
        return sync

    def wait(self, sync):
        """Make this context's later commands wait for `sync`, then delete it."""
        if sync:
            self.f.glWaitSync(sync, 0, GL_TIMEOUT_IGNORED)
            self.f.glDeleteSync(sync)


class PluginContext:
    """A plugin instance's own GL context, sharing textures with `host` (a HostContext)."""

    def __init__(self, host):
        self.host = host
        w = _Wgl.get()
        create = w.gl.wglGetProcAddress(b"wglCreateContextAttribsARB")
        if not create:
            raise GLError("the GL driver can't make a core context (no wglCreateContextAttribsARB)")
        create = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                    ctypes.POINTER(ctypes.c_int))(create)
        attribs = (ctypes.c_int * 7)(WGL_CONTEXT_MAJOR_VERSION_ARB, 3, WGL_CONTEXT_MINOR_VERSION_ARB, 3,
                                     WGL_CONTEXT_PROFILE_MASK_ARB, WGL_CONTEXT_CORE_PROFILE_BIT_ARB, 0)
        self.rc = create(host.dc, host.rc, attribs)
        if not self.rc:
            raise GLError("the GL driver wouldn't make a shared core context for the plugin")
        self.f = None
        self.fbo = None             # (framebuffer name, texture name it draws into)
        try:
            with self.current():
                self.f = _Functions(w.gl, w.gl.wglGetProcAddress)
        except Exception:
            w.gl.wglDeleteContext(self.rc)
            self.rc = None
            raise

    @contextmanager
    def current(self):
        """This context current for the block; the host's current again after, whatever happens."""
        gl = _Wgl.get().gl
        if not gl.wglMakeCurrent(self.host.dc, self.rc):
            raise GLError("couldn't make the plugin's GL context current")
        try:
            yield self
        finally:
            self.host.make_current()

    def target(self, texture, size):
        """Bind a framebuffer drawing into `texture` (a GL name shared from the host), cleared to
        transparent black, with the viewport on all of it; returns its name. Inside current()."""
        f = self.f
        if self.fbo is None or self.fbo[1] != texture:
            if self.fbo is not None:
                f.glDeleteFramebuffers(1, ctypes.byref(ctypes.c_uint(self.fbo[0])))
            name = ctypes.c_uint(0)
            f.glGenFramebuffers(1, ctypes.byref(name))
            f.glBindFramebuffer(GL_FRAMEBUFFER, name.value)
            f.glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0)
            if f.glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
                raise GLError("the plugin's output framebuffer isn't complete")
            self.fbo = (name.value, texture)
        f.glBindFramebuffer(GL_FRAMEBUFFER, self.fbo[0])
        f.glViewport(0, 0, int(size[0]), int(size[1]))
        f.glClearColor(0.0, 0.0, 0.0, 0.0)
        f.glClear(GL_COLOR_BUFFER_BIT)
        return self.fbo[0]

    def fence(self):
        sync = self.f.glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0)
        self.f.glFlush()
        return sync

    def wait(self, sync):
        if sync:
            self.f.glWaitSync(sync, 0, GL_TIMEOUT_IGNORED)
            self.f.glDeleteSync(sync)

    def release(self, tidy=True):
        """Delete the context. tidy: delete its framebuffer first (not after the plugin failed:
        nothing more is done in it)."""
        if self.rc is None:
            return
        if tidy and self.fbo is not None:
            try:
                with self.current():
                    self.f.glDeleteFramebuffers(1, ctypes.byref(ctypes.c_uint(self.fbo[0])))
            except Exception:
                pass
        _Wgl.get().gl.wglDeleteContext(self.rc)
        self.rc, self.fbo = None, None
