"""Integers modulo the group order L = 2**252 + c, in 16-bit limbs."""
from __future__ import annotations

from .compiler import Program, Val, clamp, clamp01, lift, mod, total

L = 2**252 + 27742317777372353535851937790883648493
C = L - 2**252
W = 16
R = 1 << W
C_LIMBS = [(C >> (W * i)) & (R - 1) for i in range((C.bit_length() + W - 1) // W)]
L_LIMBS = [(L >> (W * i)) & (R - 1) for i in range(16)]


def value(limbs: list[Val]) -> int:
    return sum(l.val << (W * i) for i, l in enumerate(limbs))


def ripple(prog: Program, limbs: list[Val]) -> list[Val]:
    """Exact carries with floor division: every limb but the top lands in [0, 2**16)."""
    out, carry = [], lift(0)
    for i, l in enumerate(limbs):
        v = l + carry
        if i < len(limbs) - 1:
            out.append(prog.store(mod(v, R)))
            carry = prog.store(v >> W)
        else:
            out.append(prog.store(v))
    return out


def mul(prog: Program, a: list[Val], b: list[Val]) -> list[Val]:
    """Schoolbook product; columns are cut into 16-bit pieces before storing."""
    a = [prog.store(x) for x in a]
    b = [prog.store(x) for x in b]
    width = len(a) + len(b) + 2
    acc: list[Val] = [lift(0)] * width
    for k in range(len(a) + len(b) - 1):
        col = prog.macro(total(a[i] * b[k - i] for i in range(max(0, k - len(b) + 1), min(k, len(a) - 1) + 1)))
        acc[k] = acc[k] + prog.store(mod(col, R))
        acc[k + 1] = acc[k + 1] + prog.store(mod(col >> W, R))
        acc[k + 2] = acc[k + 2] + prog.store(col >> (2 * W))
    return [prog.store(x) for x in acc]


def _split252(prog: Program, x: list[Val]) -> tuple[list[Val], list[Val]]:
    """x (exact limbs, signed top, at least 17 limbs) -> (x mod 2**252, floor(x / 2**252))."""
    lo = x[:15] + [prog.store(mod(x[15], 1 << 12))]
    hi = [prog.store(mod(x[16 + k], 1 << 12) * 16 + (x[15 + k] >> 12)) for k in range(len(x) - 16)]
    hi.append(prog.store(x[-1] >> 12))
    return lo, hi


def reduce(prog: Program, x: list[Val]) -> list[Val]:
    """Any integer (as 16-bit limbs, up to 2**513 or so) -> canonical value mod L."""
    x = ripple(prog, list(x) + [lift(0)])
    for _ in range(3):
        lo, hi = _split252(prog, x)
        prod = mul(prog, [lift(c) for c in C_LIMBS], hi)
        width = max(len(lo), len(prod)) + 1
        diff = [(lo[i] if i < len(lo) else lift(0)) - (prod[i] if i < len(prod) else lift(0)) for i in range(width)]
        x = ripple(prog, diff)
        # Drop limbs that are provably zero to keep the next round small.
        while len(x) > 17 and x[-1].lo == x[-1].hi == 0:
            x.pop()
    # Now -2**140 < x < 2**253: limbs above 16 are pure sign extension (all 0 or
    # all 0xffff), so limb 16 alone, read as a small signed number, is the top.
    x = x + [lift(0)] * max(0, 17 - len(x))
    x = x[:16] + [prog.store(clamp(mod(x[16] + 2, R) - 2, -2, 2))]
    # Add L once to be positive, then subtract L up to twice.
    x = ripple(prog, [xi + (L_LIMBS[i] if i < 16 else 0) for i, xi in enumerate(x)])
    for _ in range(2):
        t = ripple(prog, [xi - (L_LIMBS[i] if i < 16 else 0) for i, xi in enumerate(x)])
        ge = prog.store(clamp01(t[-1] + 1))      # top >= 0 means x - L >= 0
        x = [prog.store(a + (b - a) * ge) for a, b in zip(x, t)]
    return x[:16]
