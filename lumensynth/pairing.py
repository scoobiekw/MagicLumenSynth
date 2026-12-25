"""The code a served page's link carries (?k=CODE), checked for each server on its own: the web
controller's (web_controller.py) and the Now playing page's (now_playing_page.py). A wrong code
counts against the address it came from, and an address that keeps guessing is refused outright for
a while. The code New code replaced is refused too, but never counted: it is a page left open."""
import hmac
import threading
import time

FAILS, FAIL_WINDOW = 10, 60.0   # wrong codes from one address before it is refused for a while (s)
KEPT = 100                      # addresses kept once a sweep of them has passed 1000


class Pairing:
    def __init__(self, code):
        self.code, self.old = code, None
        self._fails = {}                # ip -> [times of wrong codes]
        self._lock = threading.Lock()

    def renew(self, code):
        """Pair with `code` from now on."""
        if code != self.code:
            self.old = self.code
        self.code = code

    def paired(self, ip, code):
        """Whether `code` is the code; a wrong one counts against `ip`, and an `ip` with FAILS wrong
        ones in the last FAIL_WINDOW s is refused whatever it sends."""
        now = time.monotonic()
        with self._lock:
            fails = [t for t in self._fails.get(ip, ()) if now - t < FAIL_WINDOW]
            if len(fails) >= FAILS:
                self._fails[ip] = fails
                return False
            ok = _same(code, self.code)
            if not ok and self.is_old(code):
                return False
            if not ok:
                fails.append(now)
            if fails:
                self._fails[ip] = fails
            else:
                self._fails.pop(ip, None)
            if len(self._fails) > 1000:             # a sweep of addresses: keep the latest
                self._fails = dict(list(self._fails.items())[-KEPT:])
        return ok

    def is_old(self, code):
        """Whether `code` is the one New code replaced."""
        return bool(self.old) and _same(code, self.old)

    def forget(self):
        """Hold nothing against any address."""
        with self._lock:
            self._fails = {}


def _same(code, kept):
    return isinstance(code, str) and hmac.compare_digest(code.upper().encode(), kept.encode())
