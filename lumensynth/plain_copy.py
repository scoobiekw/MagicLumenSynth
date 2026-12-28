"""A deep copy of a patch's data."""
import copy

_ATOMS = (str, int, float, bool, type(None))


def plain_copy(v):
    """A deep copy of `v`, a patch's JSON-like data: several times quicker than copy.deepcopy, which
    a live edit paid on the frame it landed on (#735, #893). Anything but dicts, lists, tuples and
    plain values is copied by copy.deepcopy."""
    t = type(v)
    if t is dict:
        return {k: plain_copy(x) for k, x in v.items()}
    if t is list:
        return [plain_copy(x) for x in v]
    if t in _ATOMS:
        return v
    if t is tuple:
        return tuple(plain_copy(x) for x in v)
    return copy.deepcopy(v)
