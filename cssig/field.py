"""Arithmetic modulo p = 2**255 - 19 in sixteen 16-bit limbs.

Limbs are signed and only loosely reduced: after a multiplication every limb
is below about 2**17 in magnitude, which leaves room for an addition or a
subtraction before the next multiplication. Exact reduction happens once, when
a point is encoded.
"""
from __future__ import annotations

from .compiler import Program, Val, clamp01, lift, mod, total

P = 2**255 - 19
W = 16
N = 16                       # 16 * 16 = 256 bits
R = 1 << W
FOLD = (2**256) % P          # 2**256 = 38 (mod p)


class Fe:
    __slots__ = ("limbs",)

    def __init__(self, limbs: list[Val]):
        assert len(limbs) == N
        self.limbs = limbs

    @property
    def val(self) -> int:
        return sum(l.val << (W * i) for i, l in enumerate(self.limbs)) % P

    def __add__(self, o: "Fe") -> "Fe":
        return Fe([a + b for a, b in zip(self.limbs, o.limbs)])

    def __sub__(self, o: "Fe") -> "Fe":
        return Fe([a - b for a, b in zip(self.limbs, o.limbs)])


def const(x: int) -> Fe:
    x %= P
    return Fe([lift((x >> (W * i)) & (R - 1)) for i in range(N)])


def store(prog: Program, a: Fe) -> Fe:
    return Fe([prog.store(l) for l in a.limbs])


def mul(prog: Program, a: Fe, b: Fe) -> Fe:
    a, b = store(prog, a), store(prog, b)
    square = a is b or all(x.slot is not None and x.slot is y.slot for x, y in zip(a.limbs, b.limbs))
    cols = []
    for k in range(2 * N - 1):
        terms = []
        for i in range(max(0, k - N + 1), min(k, N - 1) + 1):
            j = k - i
            if square:
                if i > j:
                    continue
                terms.append(a.limbs[i] * a.limbs[j] * (1 if i == j else 2))
            else:
                terms.append(a.limbs[i] * b.limbs[j])
        cols.append(total(terms))
    # 2**256 = FOLD, so column k+16 lands on column k multiplied by FOLD.
    folded = [cols[k] + (cols[k + N] * FOLD if k + N < len(cols) else 0) for k in range(N)]
    return _carry(prog, folded)


def mul_small(prog: Program, a: Fe, c: int) -> Fe:
    return _carry(prog, [l * c for l in a.limbs])


def _carry(prog: Program, cols: list[Val]) -> Fe:
    """Cut each column into 16-bit pieces and add the pieces back into limbs.

    A column can reach 2**46, far more than a stored property keeps exactly
    (see compiler.py), so it is split inline into three pieces that each fit.
    """
    acc: list[Val] = [lift(0)] * (N + 2)
    for k, c in enumerate(cols):
        c = prog.macro(c)
        acc[k] = acc[k] + prog.store(mod(c, R))
        acc[k + 1] = acc[k + 1] + prog.store(mod(c >> W, R))
        acc[k + 2] = acc[k + 2] + prog.store(c >> (2 * W))
    # Positions 16 and 17 are 2**256 times positions 0 and 1.
    for j in range(2):
        acc[j] = acc[j] + acc[N + j] * FOLD
    out, carry = [], lift(0)
    for k in range(N):
        if k < 3:
            v = acc[k] + carry
            out.append(prog.store(mod(v, R) if k < 2 else v))
            carry = prog.store(v >> W) if k < 2 else lift(0)
        else:
            out.append(prog.store(acc[k]))
    return Fe(out)


def sqr(prog: Program, a: Fe) -> Fe:
    a = store(prog, a)
    return mul(prog, a, a)


def pow2k(prog: Program, a: Fe, k: int) -> Fe:
    for _ in range(k):
        a = sqr(prog, a)
    return a


def invert(prog: Program, z: Fe) -> Fe:
    """z**(p-2) with the usual 254-squaring addition chain."""
    z2 = sqr(prog, z)
    z8 = pow2k(prog, z2, 2)
    z9 = mul(prog, z, z8)
    z11 = mul(prog, z2, z9)
    z22 = sqr(prog, z11)
    z_5_0 = mul(prog, z9, z22)
    z_10_5 = pow2k(prog, z_5_0, 5)
    z_10_0 = mul(prog, z_10_5, z_5_0)
    z_20_10 = pow2k(prog, z_10_0, 10)
    z_20_0 = mul(prog, z_20_10, z_10_0)
    z_40_20 = pow2k(prog, z_20_0, 20)
    z_40_0 = mul(prog, z_40_20, z_20_0)
    z_50_10 = pow2k(prog, z_40_0, 10)
    z_50_0 = mul(prog, z_50_10, z_10_0)
    z_100_50 = pow2k(prog, z_50_0, 50)
    z_100_0 = mul(prog, z_100_50, z_50_0)
    z_200_100 = pow2k(prog, z_100_0, 100)
    z_200_0 = mul(prog, z_200_100, z_100_0)
    z_250_50 = pow2k(prog, z_200_0, 50)
    z_250_0 = mul(prog, z_250_50, z_50_0)
    z_255_5 = pow2k(prog, z_250_0, 5)
    return mul(prog, z_255_5, z11)


def canonical(prog: Program, a: Fe) -> list[Val]:
    """Fully reduce to the unique representative in [0, p) as exact 13-bit limbs.

    The top limb ends up holding bits 240..254, so bit 255 is free for the sign
    bit of an encoded point.
    """
    limbs = _ripple(prog, a.limbs)
    # 2**255 = 19 (mod p): fold everything above bit 255 back into limb 0.
    q = prog.store(limbs[N - 1] >> 15)
    limbs = [limbs[0] + q * 19] + limbs[1:N - 1] + [mod(limbs[N - 1], 1 << 15)]
    # The value is now in (-2**20, 2**255 + 2**20). Adding p makes it positive
    # and below 3p, so at most two conditional subtractions remain.
    limbs = _ripple(prog, [l + pl for l, pl in zip(limbs, _P_LIMBS)])
    for _ in range(2):
        plus = _ripple(prog, [limbs[0] + 19] + limbs[1:])      # x + 19 >= 2**255  <=>  x >= p
        ge = prog.store(clamp01(plus[N - 1] >> 15))
        minus_p = plus[:N - 1] + [plus[N - 1] - (1 << 15)]    # (x + 19) - 2**255 = x - p
        limbs = [prog.store(x + (y - x) * ge) for x, y in zip(limbs, minus_p)]
    return limbs


_P_LIMBS = [(P >> (W * i)) & (R - 1) for i in range(N)]


def _ripple(prog: Program, limbs: list[Val]) -> list[Val]:
    """Exact carry propagation; the top limb keeps whatever is left over."""
    out, carry = [], lift(0)
    for i, l in enumerate(limbs):
        v = l + carry
        if i < N - 1:
            out.append(prog.store(mod(v, R)))
            carry = prog.store(v >> W)
        else:
            out.append(prog.store(v))
    return out
