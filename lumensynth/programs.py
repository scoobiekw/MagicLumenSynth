"""Compiled shader programs, kept for the life of a GL context (scoobiekw/MagicLumenSynth#509;
docs/adr/0013): a node-graph edit builds a new Graph beside the running one, and the new one takes
the running one's programs here in place of compiling them again, so an edit compiles only what
is new.

    programs = Programs(ctx)                    # the Host's: one for its context
    program = programs.take(holder, vertex_shader=..., fragment_shader=...)
    programs.give_back(holder, program)

A program is kept under its whole source: every argument Context.program was given (vertex,
fragment and geometry text with their includes already in them, varyings), so anything that
changes the compile is another program.

Who shares one. A holder (a Graph) never gets the same program object twice: two instances of one
module in a graph draw with a program object each, so neither ever sees the other's uniforms and a
frame sends only the uniforms that changed (Graph._set). Two holders get the same objects: the
graph an edit builds draws with the running graph's. Their uniforms then go by claim(): whoever
draws with a program claims it first, and when another user's values are in it, sets every
uniform itself (reset() to the program's defaults, then its own). Graph._claim does this for the
instances' passes. A holder that doesn't (an Output's encode pass) sets every uniform before
each draw.

Lifetime: a program no holder has is a spare, kept for KEEP edits (the Host says when one is done:
age()), so taking an edit back, or wiring an output up again, compiles nothing; then it is
released. An edit's new graph takes its programs before the old one gives them back, so only what
the old graph alone used becomes spare: the last instance of a module removed, the pass of an
output no longer drawn. release() releases every spare at once (the Host's, as it ends; a Graph's
own Programs, with the graph).

A shader that doesn't compile is never kept: take() raises the compiler's moderngl.Error every
time it is asked."""
import moderngl

KEEP = 4        # edits a program no holder has is kept for


class _Kept:
    def __init__(self, key, program):
        self.key, self.program = key, program
        self.holders = []       # who took it and hasn't given it back
        self.spare = 0          # edits it has had no holder for (Programs.age)
        self.user = None        # who last claimed it (claim): its uniforms are as that user left them
        self.defaults = {name: program[name].read() for name in program
                         if isinstance(program[name], moderngl.Uniform)}     # as compiled


class Programs:
    def __init__(self, ctx):
        self.ctx = ctx
        self.compiled = 0       # programs compiled, ever
        self._by_source = {}    # source key -> [_Kept]: the program objects of that source
        self._by_name = {}      # a program's GL name -> its _Kept

    def __len__(self):
        """The program objects kept now, spares included."""
        return len(self._by_name)

    def take(self, holder, **source):
        """A program of `source` (Context.program's arguments) for `holder`: one another holder
        has and `holder` hasn't, or a spare, else compiled now (raises moderngl.Error; nothing is kept)."""
        key = tuple(sorted((name, _hashable(value)) for name, value in source.items()))
        same = self._by_source.setdefault(key, [])
        kept = next((k for k in same if not any(h is holder for h in k.holders)), None)
        if kept is None:
            try:
                program = self.ctx.program(**source)
            except BaseException:
                if not same:
                    del self._by_source[key]
                raise
            self.compiled += 1
            try:
                kept = _Kept(key, program)
            except BaseException:
                program.release()
                raise
            same.append(kept)
            self._by_name[program.glo] = kept
        kept.holders.append(holder)
        kept.spare = 0
        return kept.program

    def give_back(self, holder, program):
        """`holder` is done with `program` (from take): a spare if no other holder has it."""
        kept = self._by_name[program.glo]
        kept.holders.remove(next(h for h in kept.holders if h is holder))

    def drop(self, holder):
        """`holder` is done with every program it still has (a Graph, as it is released)."""
        for kept in self._by_name.values():
            kept.holders = [h for h in kept.holders if h is not holder]

    def age(self):
        """An edit (or a patch load) is done: release the spares no holder took in the last KEEP."""
        for kept in [k for k in self._by_name.values() if not k.holders]:
            kept.spare += 1
            if kept.spare >= KEEP:
                self._release(kept)

    def release(self):
        """Release every spare now."""
        for kept in [k for k in self._by_name.values() if not k.holders]:
            self._release(kept)

    def _release(self, kept):
        del self._by_name[kept.program.glo]
        same = self._by_source[kept.key]
        same.remove(kept)
        if not same:
            del self._by_source[kept.key]
        kept.program.release()

    def claim(self, program, user):
        """`user` (any object of its own) is about to set `program`'s uniforms and draw: whether
        they are still as it left them, or as compiled if nothing has claimed it yet. False: another
        user's values are in it, and `user` must set every uniform (reset, then its own)."""
        kept = self._by_name[program.glo]
        was, kept.user = kept.user, user
        return was is None or was is user

    def reset(self, program, but=()):
        """Set `program`'s uniforms back to their values as compiled, except those named in `but`."""
        for name, data in self._by_name[program.glo].defaults.items():
            if name not in but:
                program[name].write(data)


def _hashable(value):
    return tuple(value) if isinstance(value, (list, tuple)) else value
