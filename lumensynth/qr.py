"""A small QR code encoder (ISO/IEC 18004), for File > Settings' web controller link
(scoobiekw/MagicLumenSynth#684): byte mode, error correction level M, versions 1 to 10 (up to 213
bytes; a controller URL is about 40). Written here, as Project Nayuki's reference encoder does it,
so the app bundles no QR package.

    matrix(text)  -> [[bool]]  rows of modules, True dark, without the quiet zone
    svg(text)     -> str       an SVG of it with a 4-module quiet zone, dark on white
"""

# Level M, versions 1-10: (error correction codewords per block, [(blocks, data codewords each)]).
BLOCKS = {
    1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
    6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
         9: [6, 26, 46], 10: [6, 28, 50]}
LEVEL_M = 0                         # the format information's two bits for level M
QUIET = 4                           # modules of light margin round the code


def _capacity(version):
    """Data codewords a version holds at level M."""
    return sum(n * k for n, k in BLOCKS[version][1])


def _gf_mul(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_divisor(degree):
    out, root = [0] * (degree - 1) + [1], 1
    for _ in range(degree):
        for j in range(degree):
            out[j] = _gf_mul(out[j], root)
            if j + 1 < degree:
                out[j] ^= out[j + 1]
        root = _gf_mul(root, 0x02)
    return out


def _rs_remainder(data, divisor):
    out = [0] * len(divisor)
    for b in data:
        factor = b ^ out.pop(0)
        out.append(0)
        for i, coef in enumerate(divisor):
            out[i] ^= _gf_mul(coef, factor)
    return out


def _codewords(data):
    """(version, the final interleaved codewords) for `data` (bytes) in byte mode."""
    for version in BLOCKS:
        count_bits = 8 if version < 10 else 16
        if 4 + count_bits + 8 * len(data) <= 8 * _capacity(version):
            break
    else:
        raise ValueError(f"too long for a QR code here: {len(data)} bytes (at most {_capacity(10) - 3})")
    bits = [0, 1, 0, 0] + [(len(data) >> i) & 1 for i in range(count_bits - 1, -1, -1)]
    for b in data:
        bits += [(b >> i) & 1 for i in range(7, -1, -1)]
    room = 8 * _capacity(version)
    bits += [0] * min(4, room - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(words) < _capacity(version):
        words.append(pad)
        pad ^= 0xEC ^ 0x11
    ec_len, groups = BLOCKS[version]
    divisor = _rs_divisor(ec_len)
    blocks, at = [], 0
    for n, k in groups:
        for _ in range(n):
            blocks.append(words[at:at + k])
            at += k
    ecs = [_rs_remainder(b, divisor) for b in blocks]
    out = [b[i] for i in range(max(map(len, blocks))) for b in blocks if i < len(b)]
    out += [e[i] for i in range(ec_len) for e in ecs]
    return version, out


MASKS = [
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
]


class _Grid:
    def __init__(self, version):
        self.version = version
        self.size = n = 17 + 4 * version
        self.dark = [[False] * n for _ in range(n)]
        self.fixed = [[False] * n for _ in range(n)]       # function modules: no data, no mask

    def put(self, x, y, dark):
        self.dark[y][x] = bool(dark)
        self.fixed[y][x] = True

    def function_patterns(self):
        n = self.size
        for i in range(n):                                  # timing
            self.put(6, i, i % 2 == 0)
            self.put(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):     # finders and their separators
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < n and 0 <= y < n:
                        d = max(abs(dx), abs(dy))
                        self.put(x, y, d not in (2, 4))
        pos = ALIGN[self.version]
        last = len(pos) - 1
        for i, ay in enumerate(pos):
            for j, ax in enumerate(pos):
                if (i, j) in ((0, 0), (0, last), (last, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.put(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)
        self.format_bits(0)                                 # reserved now, written with the mask
        if self.version >= 7:
            rem = self.version
            for _ in range(12):
                rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
            bits = self.version << 12 | rem
            for i in range(18):
                a, b = n - 11 + i % 3, i // 3
                self.put(a, b, (bits >> i) & 1)
                self.put(b, a, (bits >> i) & 1)

    def format_bits(self, mask):
        n = self.size
        data = LEVEL_M << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = (data << 10 | rem) ^ 0x5412
        bit = [(bits >> i) & 1 for i in range(15)]
        for i in range(6):
            self.put(8, i, bit[i])
        self.put(8, 7, bit[6])
        self.put(8, 8, bit[7])
        self.put(7, 8, bit[8])
        for i in range(9, 15):
            self.put(14 - i, 8, bit[i])
        for i in range(8):
            self.put(n - 1 - i, 8, bit[i])
        for i in range(8, 15):
            self.put(8, n - 15 + i, bit[i])
        self.put(8, n - 8, True)

    def place(self, words):
        n, i, total = self.size, 0, len(words) * 8
        right = n - 1
        while right >= 1:
            if right == 6:
                right = 5
            upward = ((right + 1) & 2) == 0
            for vert in range(n):
                y = n - 1 - vert if upward else vert
                for x in (right, right - 1):
                    if not self.fixed[y][x] and i < total:
                        self.dark[y][x] = bool((words[i >> 3] >> (7 - (i & 7))) & 1)
                        i += 1
            right -= 2

    def masked(self, mask):
        test = MASKS[mask]
        return [[d != (not f and test(x, y)) for x, (d, f) in enumerate(zip(row, fixed))]
                for y, (row, fixed) in enumerate(zip(self.dark, self.fixed))]


def _penalty(m):
    n, score = len(m), 0
    lines = m + [list(col) for col in zip(*m)]
    finder = [True, False, True, True, True, False, True]
    for line in lines:
        run, prev = 0, None
        for v in line:
            run = run + 1 if v == prev else 1
            prev = v
            if run == 5:
                score += 3
            elif run > 5:
                score += 1
        padded = [False] * 4 + line + [False] * 4
        for i in range(len(padded) - 6):
            if padded[i:i + 7] == finder and (not any(padded[max(0, i - 4):i]) or not any(padded[i + 7:i + 11])):
                score += 40
    for y in range(n - 1):
        for x in range(n - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                score += 3
    dark = sum(map(sum, m))
    score += 10 * (abs(dark * 20 - n * n * 10) // (n * n))
    return score


def matrix(text):
    """The QR code of `text` (UTF-8): rows of modules, True dark, no quiet zone. Raises
    ValueError for text too long for version 10."""
    version, words = _codewords(text.encode("utf-8"))
    grid = _Grid(version)
    grid.function_patterns()
    grid.place(words)
    best = None
    for mask in range(8):
        grid.format_bits(mask)
        m = grid.masked(mask)
        score = _penalty(m)
        if best is None or score < best[0]:
            best = (score, m)
    return best[1]


def svg(text, module=4):
    """An SVG of `text`'s QR code, `module` px a module, with a quiet zone of QUIET modules."""
    m = matrix(text)
    side = len(m) + 2 * QUIET
    path = "".join(f"M{x + QUIET} {y + QUIET}h1v1h-1z" for y, row in enumerate(m) for x, v in enumerate(row) if v)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {side} {side}" width="{side * module}" '
            f'height="{side * module}" shape-rendering="crispEdges"><rect width="{side}" height="{side}" '
            f'fill="#fff"/><path d="{path}" fill="#000"/></svg>')
