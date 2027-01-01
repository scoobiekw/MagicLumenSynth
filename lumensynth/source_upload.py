"""A source's pictures handed from its own threads to the frame thread in buffers the graphics card
reads (Camera In's and OMT In's: receives.ThreadReceiver and PyavCameraReceiver).

pixel_upload.PixelUpload copies each picture into a pixel buffer on the frame thread. Here the
source's thread does that copy: the frame thread maps a pixel buffer (its memory, for the program to
write), the source's thread fills it, and the frame thread, as it takes the picture, unmaps the
buffer and has the card copy it into a texture. So the frame thread copies nothing and never waits
for the thread that does.

A picture is offered at once in the memory it came in, and again in the buffer once it is copied
there. The frame thread takes whichever it finds, copying the first kind itself as PixelUpload does,
so a picture is never later for having been handed over, and one that has no buffer to go in (the
first, a new size's, an OpenGL that maps none) shows all the same.

A buffer (Slot) is in one place at a time, so a picture is never torn: free (mapped, for a source's
thread), in the hands of the thread that fills it, with the picture waiting to be taken, or the card's
(unmapped), which is mapped again only once a fence says the card has read it (gl_sync.py), asked
without waiting. Only the frame thread makes, maps, unmaps and deletes buffers.
"""
import ctypes
import logging
import threading

import numpy as np

from . import gl_sync

log = logging.getLogger(__name__)

GL_PIXEL_UNPACK_BUFFER = 0x88EC
GL_MAP_WRITE_BIT = 0x0002
GL_MAP_INVALIDATE_BUFFER_BIT = 0x0008       # what the buffer held may go: the card has read it

MOST = 4        # buffers a source: one waiting, one to fill, and two the card hasn't read yet

_PROTOS = {
    "glBindBuffer": (None, ctypes.c_uint, ctypes.c_uint),
    "glMapBufferRange": (ctypes.c_void_p, ctypes.c_uint, ctypes.c_ssize_t, ctypes.c_ssize_t, ctypes.c_uint),
    "glUnmapBuffer": (ctypes.c_ubyte, ctypes.c_uint),
}


class Mapping:
    """Maps and unmaps moderngl buffers on the context current when made (the frame thread's); `ok`
    False where that can't be done. OpenGL is called without letting go of the interpreter: a call
    takes microseconds, and getting the interpreter back from a busy thread up to 5 ms."""

    def __init__(self, functions=None):
        try:
            found = gl_sync.functions(_PROTOS) if functions is None else functions
        except (OSError, AttributeError, ValueError) as e:
            log.info("no mapped buffers: %s", e)
            found = None
        self.ok = found is not None
        if self.ok:
            self._bind, self._map, self._unmap = (
                ctypes.PYFUNCTYPE(*types)(ctypes.cast(f, ctypes.c_void_p).value)
                for f, types in zip(found, _PROTOS.values()))

    def map(self, buffer):
        """The memory of `buffer`, to write only, as a flat uint8 array; None where the driver gives none."""
        self._bind(GL_PIXEL_UNPACK_BUFFER, buffer.glo)
        at = self._map(GL_PIXEL_UNPACK_BUFFER, 0, buffer.size, GL_MAP_WRITE_BIT | GL_MAP_INVALIDATE_BUFFER_BIT)
        self._bind(GL_PIXEL_UNPACK_BUFFER, 0)
        return np.ctypeslib.as_array((ctypes.c_uint8 * buffer.size).from_address(at)) if at else None

    def unmap(self, buffer):
        """Hand `buffer` to the card. False where what was written is lost (OpenGL may say so after
        the display's mode changed)."""
        self._bind(GL_PIXEL_UNPACK_BUFFER, buffer.glo)
        whole = self._unmap(GL_PIXEL_UNPACK_BUFFER)
        self._bind(GL_PIXEL_UNPACK_BUFFER, 0)
        return bool(whole)


class Picture:
    """A picture given: its `arrays` (an RGBA frame; a YUV one's planes) as they came, `about` what
    its source says of it, and the `slot` its copy for the card is in, once that is whole."""

    def __init__(self, arrays, about):
        self.arrays, self.about, self.slot = arrays, about, None

    @property
    def sizes(self):
        return [a.nbytes for a in self.arrays]


class Slot:
    """A pixel buffer for each of a picture's arrays; `memory`: theirs, while they are mapped."""

    def __init__(self, ctx, sizes):
        self.sizes = sizes
        self.buffers = [ctx.buffer(reserve=n, dynamic=True) for n in sizes]
        self.memory = self.fence = None


class HandOver:
    """The newest of a source's pictures, from its threads (give) to the frame thread (take).
    `dropped` counts the pictures given that were never taken."""

    def __init__(self):
        self.dropped = 0
        self._lock = threading.Lock()           # held for the bookkeeping, never for a copy
        self._ready = None                      # the newest Picture, until it is taken
        self._taken = None                      # the last one taken, for the source's thread to free: 0.2 ms at 1080p
        self._newest = 0                        # the number of the newest given
        self._free, self._filling = [], 0       # mapped Slots; how many more the source's threads fill
        self._closed = False
        # the frame thread's own, from the first take
        self._mapping = self._fences = self._sizes = None
        self._card, self._made = [], 0          # Slots the card reads or has read, oldest first; how many there are

    # ---- the source's threads
    def give(self, arrays, number=None, about=None):
        """Hand over a picture, as uint8 `arrays` that nothing writes to any more, and copy it into a
        buffer for the card if there is one free. `number`: its place among the pictures several
        threads give; one older than the newest is dropped."""
        picture = Picture(arrays, about)
        with self._lock:
            used, self._taken = self._taken, None
        del used                                # freed here, not while the frame thread waits for the lock
        with self._lock:
            number = self._newest + 1 if number is None else number
            if self._closed or number <= self._newest:
                self.dropped += 1
                return
            self._newest = number
            self.dropped += self._ready is not None
            self._free_slot_of(self._ready)
            self._ready = picture
            slot = next((s for s in self._free if s.sizes == picture.sizes), None)
            if slot is None:
                return
            self._free.remove(slot)
            self._filling += 1
        whole = False
        try:
            for memory, a in zip(slot.memory, arrays):
                np.copyto(memory.reshape(a.shape), a)       # without the interpreter: other threads run
            whole = True
        finally:
            with self._lock:
                self._filling -= 1
                if whole and self._ready is picture:
                    picture.slot = slot
                else:                           # taken meanwhile, or a newer one has come
                    self._free.append(slot)

    def _free_slot_of(self, picture):
        if picture is not None and picture.slot is not None:
            self._free.append(picture.slot)

    def newest(self):
        """The newest picture's arrays, if there is one since the last was taken, else None: taken
        without the card, on any thread."""
        with self._lock:
            picture, self._ready = self._ready, None
            self._free_slot_of(picture)
        return None if picture is None else picture.arrays

    # ---- the frame thread, its GL context current
    def take(self, ctx, upload):
        """If there is a picture since the last was taken, call upload(picture, buffers), which has
        the card read it from `buffers`, one an array. Whether there was one."""
        if self._mapping is None:
            self._mapping, self._fences = Mapping(), gl_sync.fences()
        with self._lock:
            picture, self._ready = self._ready, None
        if picture is not None:
            self._sizes = picture.sizes
            slot = picture.slot
            copied = slot is not None and self._unmap(slot)
            if not copied:
                slot = self._spare(ctx) or self._oldest()
            try:
                if not copied:
                    for buffer, a in zip(slot.buffers, picture.arrays):
                        buffer.write(np.ascontiguousarray(a))       # no copy when it already is
                upload(picture, slot.buffers)
            finally:
                slot.fence = self._fences.fence()
                self._card.append(slot)
                with self._lock:
                    self._taken = picture
        if self._sizes is not None:
            self._keep_one_free(ctx)
        return picture is not None

    def _unmap(self, slot):
        """Unmap `slot`. False where its copy is lost: the card's then, and the picture is copied again."""
        slot.memory = None
        whole = all([self._mapping.unmap(b) for b in slot.buffers])
        if not whole:
            self._card.append(slot)
        return whole

    def _keep_one_free(self, ctx):
        """Let go of free buffers of another size than the last picture's, and map one of its size if
        the source's threads have none."""
        with self._lock:
            stale = [s for s in self._free if s.sizes != self._sizes]
            self._free = [s for s in self._free if s.sizes == self._sizes]
            short = not self._free and not self._filling
        for slot in stale:
            self._delete(slot)
        slot = self._spare(ctx) if short and self._mapping.ok else None
        if slot is None:
            return
        slot.memory = [self._mapping.map(b) for b in slot.buffers]
        if any(m is None for m in slot.memory):
            log.info("no mapped buffers here: sources' pictures are copied on the frame thread")
            self._mapping.ok = False
            self._delete(slot)                  # which unmaps what was mapped
            return
        with self._lock:
            self._free.append(slot)

    def _spare(self, ctx):
        """An unmapped Slot of the last picture's size that the card has read, or a new one; None when
        there are MOST and the card hasn't read the oldest yet."""
        for slot in [s for s in self._card if s.sizes != self._sizes]:
            self._card.remove(slot)
            self._delete(slot)
        if self._card and self._fences.done(self._card[0].fence):
            slot = self._card.pop(0)
            slot.fence = None
            return slot
        if self._made >= MOST:
            return None
        slot = Slot(ctx, self._sizes)           # which may raise: the card is out of memory
        self._made += 1
        return slot

    def _oldest(self):
        """The Slot the card has had longest, though it may not have read it: writing it may wait."""
        slot = self._card.pop(0)
        self._fences.delete(slot.fence)
        slot.fence = None
        return slot

    def _delete(self, slot):
        self._fences.delete(slot.fence)
        for buffer in slot.buffers:
            buffer.release()
        self._made -= 1

    def release(self):
        """Take no more pictures and delete the buffers. False while a source's thread still fills
        one: it goes when this is called again."""
        with self._lock:
            self._closed = True
            self._free_slot_of(self._ready)
            self._ready = self._taken = None
            slots, self._free = self._free + self._card, []
            self._card = []
            filling = self._filling
        for slot in slots:
            self._delete(slot)
        return not filling
