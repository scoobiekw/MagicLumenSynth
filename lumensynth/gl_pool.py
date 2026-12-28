"""Textures and framebuffers kept across live edits (scoobiekw/MagicLumenSynth#735), as programs.py
keeps compiled programs: a live edit builds a whole new Graph beside the running one, every wire
and pass target at canvas size, and making those (a framebuffer is where the driver gives a
texture its memory: about half a millisecond each at 1080p) took a third of the frame a warm Swap
landed on. A graph takes them here and gives them back as it is released, so the next edit's graph
takes the ones the graph before it drew into.

    pool = Pool(ctx)                            # the Host's: one for its context
    texture = pool.texture((1920, 1080), "f2")  # a spare of that size and type, or a new one
    fbo = pool.framebuffer([texture])           # one texture's framebuffer is kept with it
    pool.release_framebuffer(fbo)
    pool.give_back(texture)                     # a spare for the next graph
    a, b = pool.textures([(size, "f2"), (size, "f4")])  # a pass's outputs (MRT): ones drawn together before


A texture taken has moderngl's default filter (linear) and repeat; what was drawn into it before
is still in it, so a user that reads it before drawing it clears it first (Graph._target). A
framebuffer over the pool's textures is kept with them, so the next user of the same textures gets
it too: release it with release_framebuffer, never .release() (one over a texture that isn't the
pool's is released there at once). So that a pass drawing several outputs at once finds its
framebuffer again, it takes its textures together (textures): spares that were drawn together
before, if there are such.

Lifetime: a spare is kept for KEEP edits (the Host says when one is done: age()), then released,
and the spares never take more than `limit` bytes (the oldest go first), so what a swap needs at
once (both graphs' wires) is kept after it only up to that. The limit is LIMIT, or what the Host sets
it to with keep(): more while the graphics card has room (edit_room.spares), since a big patch's
pictures freed and made again held each edit up 30 ms (#893). Past LIMIT only pictures of the shapes
the running graph draws into are kept: edit_room.needed counts on an edit taking them. Set lower,
trim() releases what is over it, one spare a call, so that no frame pays for all of them; make_room()
at once, before a ring of frames or a patch takes the memory. release() releases every spare (the
Host's, as it ends; a Graph's own Pool, with the graph)."""
import moderngl

KEEP = 4                # edits a spare is kept for
LIMIT = 1 << 30         # bytes of spares kept at most, unless the Host lets the pool keep more
_BYTES = {"f1": 1, "f2": 2, "f4": 4, "u1": 1, "u2": 2, "u4": 4, "i1": 1, "i2": 2, "i4": 4}


def texture_bytes(size, dtype):
    return size[0] * size[1] * 4 * _BYTES.get(dtype, 4)


class _Spare:
    def __init__(self, texture, key):
        self.texture, self.key = texture, key
        self.age = 0
        self.bytes = texture_bytes(*key)


class Pool:
    def __init__(self, ctx):
        self.ctx = ctx
        self.limit = LIMIT
        self._wanted = frozenset()      # (size, dtype) of the pictures kept past LIMIT
        self.made = 0           # textures and framebuffers made, ever (tests)
        self._ours = {}         # the GL name of each texture made here, out or spare -> (size, dtype)
        self._fbo_of = {}       # the GL names of the textures a framebuffer draws into -> it (framebuffer)
        self._kept_fbos = set()     # those framebuffers' GL names
        self._spares = []       # [_Spare], oldest first

    def __len__(self):
        """The spare textures kept now."""
        return len(self._spares)

    def __bool__(self):
        return True             # (an empty one is still the pool)

    @property
    def spare_bytes(self):
        """What the spare textures kept now take."""
        return sum(s.bytes for s in self._spares)

    def texture(self, size, dtype):
        """A 4-component texture of `size` and `dtype`: a spare, else made now."""
        key = (tuple(int(n) for n in size), dtype)
        grouped = {g for glos in self._fbo_of if len(glos) > 1 for g in glos}
        fits = [n for n in range(len(self._spares) - 1, -1, -1) if self._spares[n].key == key]
        at = next((n for n in fits if self._spares[n].texture.glo not in grouped), fits[0] if fits else None)
        if at is not None:          # (one a pass drew into with others last: kept for such a pass)
            return self._fresh(self._spares.pop(at).texture)
        tex = self.ctx.texture(key[0], 4, dtype=dtype)
        self.made += 1
        self._ours[tex.glo] = key
        return tex

    def textures(self, wanted):
        """Textures of `wanted` [(size, dtype)], in its order, for one framebuffer: spares a
        framebuffer drew into together, if there are, else as texture() gives them."""
        keys = [(tuple(int(n) for n in size), dtype) for size, dtype in wanted]
        if len(keys) > 1:
            spare = {s.texture.glo: s for s in self._spares}
            for glos in self._fbo_of:
                if len(glos) == len(keys) and all(g in spare and spare[g].key == k for g, k in zip(glos, keys)):
                    taken = [spare[g] for g in glos]
                    for s in taken:
                        self._spares.remove(s)
                    return [self._fresh(s.texture) for s in taken]
        return [self.texture(size, dtype) for size, dtype in keys]

    @staticmethod
    def _fresh(tex):
        tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        tex.repeat_x = tex.repeat_y = True
        return tex

    def framebuffer(self, textures):
        """A framebuffer drawing into `textures`: the pool's have one, kept with them."""
        textures = list(textures)
        if textures and all(t.glo in self._ours for t in textures):
            glos = tuple(t.glo for t in textures)
            fbo = self._fbo_of.get(glos)
            if fbo is None:
                fbo = self._fbo_of[glos] = self.ctx.framebuffer(color_attachments=textures)
                self._kept_fbos.add(fbo.glo)
                self.made += 1
            return fbo
        self.made += 1
        return self.ctx.framebuffer(color_attachments=textures)

    def release_framebuffer(self, fbo):
        """Done with `fbo` (from framebuffer): one kept with its texture stays."""
        if fbo.glo not in self._kept_fbos:
            fbo.release()

    def reserve(self, shapes):
        """Make a spare, with its framebuffer, for each (size, dtype) in `shapes`, so the next
        graph's needs are made already (Host.precompile: the first edit after launch)."""
        spares = [self.texture(size, dtype) for size, dtype in shapes]
        for spare in spares:
            self.framebuffer([spare])
            self.give_back(spare)

    def give_back(self, texture):
        """Done with `texture`: the pool's becomes a spare, another is released."""
        key = self._ours.get(texture.glo)
        if key is None:
            texture.release()
            return
        self._spares.append(_Spare(texture, key))
        while self.trim():
            pass

    def keep(self, limit, shapes):
        """Keep up to `limit` bytes of spares; past LIMIT, only of `shapes` [(size, dtype)]."""
        self.limit, self._wanted = limit, frozenset(shapes)

    def trim(self):
        """Release one spare if they take more than they may, the oldest that goes first: whether one was."""
        held = self.spare_bytes
        if held <= min(LIMIT, self.limit):
            return False
        at = next((n for n, s in enumerate(self._spares) if s.key not in self._wanted), None)
        if at is None:
            if held <= self.limit:
                return False
            at = 0
        self._release(self._spares.pop(at))
        return True

    def make_room(self, needs=None):
        """Something else is about to take `needs` bytes of the card (None: nobody knows how many):
        the limit comes down by as many, not below LIMIT, and what is over it is released now."""
        self.limit = LIMIT if needs is None else max(LIMIT, self.limit - needs)
        while self.trim():
            pass

    def age(self):
        """An edit (or a patch load) is done: release the spares no one took in the last KEEP."""
        for spare in list(self._spares):
            spare.age += 1
            if spare.age >= KEEP:
                self._spares.remove(spare)
                self._release(spare)

    def release(self):
        """Release every spare now."""
        spares, self._spares = self._spares, []
        for spare in spares:
            self._release(spare)

    def _release(self, spare):
        glo = spare.texture.glo
        for glos in [g for g in self._fbo_of if glo in g]:     # every framebuffer drawing into it
            fbo = self._fbo_of.pop(glos)
            self._kept_fbos.discard(fbo.glo)
            fbo.release()
        del self._ours[glo]
        spare.texture.release()
