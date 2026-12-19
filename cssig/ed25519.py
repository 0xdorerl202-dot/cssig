"""Ed25519 signing (RFC 8032) expressed for the CSS compiler."""
from __future__ import annotations

from functools import lru_cache

from . import field as F
from . import scalar as S
from .compiler import Program, Val, eq_const, lift, mod, total
from .sha512 import sha512

P = F.P
D = (-121665 * pow(121666, P - 2, P)) % P
D2 = (2 * D) % P
SQRT_M1 = pow(2, (P - 1) // 4, P)
BY = (4 * pow(5, P - 2, P)) % P


def _recover_x(y: int, sign: int) -> int:
    xx = (y * y - 1) * pow(D * y * y + 1, P - 2, P) % P
    x = pow(xx, (P + 3) // 8, P)
    if (x * x - xx) % P:
        x = x * SQRT_M1 % P
    return P - x if x & 1 != sign else x


BX = _recover_x(BY, 0)


def _add_affine(p1: tuple[int, int], p2: tuple[int, int]) -> tuple[int, int]:
    (x1, y1), (x2, y2) = p1, p2
    t = D * x1 * x2 * y1 * y2 % P
    x3 = (x1 * y2 + x2 * y1) * pow(1 + t, P - 2, P) % P
    y3 = (y1 * y2 + x1 * x2) * pow(1 - t, P - 2, P) % P
    return x3, y3


@lru_cache(maxsize=None)
def comb_table() -> list[list[tuple[int, int, int]]]:
    """table[i][d] = d * 16**i * B as (y + x, y - x, 2*d*x*y); d = 0 is the identity."""
    table = []
    base = (BX, BY)
    for _ in range(64):
        row, acc = [(1, 1, 0)], (0, 1)
        for _d in range(1, 16):
            acc = _add_affine(acc, base)
            x, y = acc
            row.append(((y + x) % P, (y - x) % P, D2 * x * y % P))
        table.append(row)
        for _ in range(4):
            base = _add_affine(base, base)
    return table


class Point:
    """Extended coordinates (X : Y : Z : T) with x = X/Z, y = Y/Z, x*y = T/Z."""

    def __init__(self, X: F.Fe, Y: F.Fe, Z: F.Fe, T: F.Fe):
        self.X, self.Y, self.Z, self.T = X, Y, Z, T


def identity() -> Point:
    return Point(F.const(0), F.const(1), F.const(1), F.const(0))


def _select(prog: Program, row: list[tuple[int, int, int]], digit: Val) -> tuple[F.Fe, F.Fe, F.Fe]:
    hits = [prog.store(eq_const(digit, d)) for d in range(16)]
    coords = []
    for c in range(3):
        limbs = []
        for i in range(F.N):
            limbs.append(prog.store(total(hits[d] * ((row[d][c] >> (16 * i)) & 0xFFFF) for d in range(16))))
        coords.append(F.Fe(limbs))
    return coords[0], coords[1], coords[2]


def _madd(prog: Program, p: Point, ypx: F.Fe, ymx: F.Fe, xy2d: F.Fe) -> Point:
    a = F.mul(prog, p.Y - p.X, ymx)
    b = F.mul(prog, p.Y + p.X, ypx)
    c = F.mul(prog, p.T, xy2d)
    d = p.Z + p.Z
    e, f, g, h = b - a, d - c, d + c, b + a
    return Point(F.mul(prog, e, f), F.mul(prog, g, h), F.mul(prog, f, g), F.mul(prog, e, h))


def base_mul(prog: Program, nibbles: list[Val]) -> Point:
    """sum(nibbles[i] * 16**i) * B, one table addition per nibble."""
    table = comb_table()
    acc = identity()
    for i, digit in enumerate(nibbles):
        ypx, ymx, xy2d = _select(prog, table[i], digit)
        acc = _madd(prog, acc, ypx, ymx, xy2d)
        if i % 8 == 7:
            prog.new_level()
    return acc


def nibbles_of_bytes(prog: Program, data: list[Val]) -> list[Val]:
    out = []
    for b in data:
        out.append(prog.store(mod(b, 16)))
        out.append(prog.store(b >> 4))
    return out


def bytes_of_limbs(prog: Program, limbs: list[Val]) -> list[Val]:
    out = []
    for l in limbs:
        out.append(prog.store(mod(l, 256)))
        out.append(prog.store(l >> 8))
    return out


def limbs_of_bytes(data: list[Val]) -> list[Val]:
    return [data[2 * i] + data[2 * i + 1] * 256 for i in range(len(data) // 2)]


def encode(prog: Program, p: Point, zinv: F.Fe) -> list[Val]:
    x = F.canonical(prog, F.mul(prog, p.X, zinv))
    y = F.canonical(prog, F.mul(prog, p.Y, zinv))
    sign = mod(x[0], 2)
    return bytes_of_limbs(prog, y[:15] + [y[15] + sign * 32768])


def sign(prog: Program, seed: list[Val], message: list[Val]) -> dict[str, list[Val]]:
    h = sha512(prog, seed)
    a_bytes = [h[0] - mod(h[0], 8)] + h[1:31] + [mod(h[31], 64) + 64]
    a_bytes = [prog.store(b) for b in a_bytes]
    prefix = h[32:]

    r_hash = sha512(prog, prefix + message)
    r = S.reduce(prog, limbs_of_bytes(r_hash))
    r_point = base_mul(prog, nibbles_of_bytes(prog, bytes_of_limbs(prog, r)))
    a_point = base_mul(prog, nibbles_of_bytes(prog, a_bytes))

    # One inversion for both points: 1/(Za*Zr), then multiply back.
    both = F.invert(prog, F.mul(prog, a_point.Z, r_point.Z))
    a_enc = encode(prog, a_point, F.mul(prog, both, r_point.Z))
    r_enc = encode(prog, r_point, F.mul(prog, both, a_point.Z))
    prog.new_level()

    k_hash = sha512(prog, r_enc + a_enc + message)
    k = S.reduce(prog, limbs_of_bytes(k_hash))
    ka = S.mul(prog, k, limbs_of_bytes(a_bytes))
    s = S.reduce(prog, [v + (r[i] if i < 16 else 0) for i, v in enumerate(ka)])
    return {"public": a_enc, "signature": r_enc + bytes_of_limbs(prog, s)}
