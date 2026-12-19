"""Base58 and decimal digits, computed by the stylesheet for display."""
from __future__ import annotations

import math

from .compiler import Program, Val, clamp01, floordiv, lift, mod

BLANK = 58   # digit value that renders as nothing (outside the counter style's range)


def _divmod_limbs(prog: Program, limbs: list[Val], d: int) -> tuple[list[Val], Val]:
    """Big-endian 16-bit limbs divided by a small constant: (quotient limbs, remainder)."""
    out, r = [], lift(0)
    for limb in limbs:
        cur = r * 65536 + limb
        q = prog.store(floordiv(cur, d))
        r = prog.store(mod(cur, d))
        out.append(q)
    return out, r


def base58(prog: Program, data: list[Val]) -> list[Val]:
    """Base58 (Bitcoin alphabet) of big-endian bytes, most significant digit first.

    The result has a fixed number of slots; slots that are not part of the
    number hold BLANK so they render as nothing.
    """
    n = len(data)
    width = math.ceil(n * 8 / math.log2(58)) + 1
    limbs = [prog.store(data[i] * 256 + data[i + 1]) for i in range(0, n, 2)]
    digits = []
    for _ in range(width):
        limbs, r = _divmod_limbs(prog, limbs, 58)
        digits.append(r)
    digits.reverse()
    # A digit is shown once any digit at or before it is non-zero.
    shown, seen = [], lift(0)
    for dgt in digits:
        seen = prog.store(clamp01(seen + dgt))
        shown.append(seen)
    # Each leading zero byte becomes a literal "1" (digit 0) in front.
    zeros, still = [], lift(1)
    for b in data:
        still = prog.store(still * (1 - clamp01(b)))
        zeros.append(still)
    leading = [prog.store(BLANK - BLANK * z) for z in zeros]   # 0 shows "1", BLANK shows nothing
    body = [prog.store(BLANK + (dgt - BLANK) * s) for dgt, s in zip(digits, shown)]
    return leading + body


def decimal(prog: Program, data_le: list[Val], digits: int) -> list[Val]:
    """Little-endian bytes as `digits` decimal digits, most significant first."""
    limbs = [prog.store(data_le[i] + data_le[i + 1] * 256) for i in range(0, len(data_le), 2)][::-1]
    out = []
    for _ in range(digits):
        limbs, r = _divmod_limbs(prog, limbs, 10)
        out.append(r)
    return out[::-1]


def as_int(digits: list[Val]) -> int:
    return int("".join(str(d.val) for d in digits))


def base58_text(digits: list[Val]) -> str:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    return "".join(alphabet[d.val] for d in digits if d.val != BLANK)


def b58encode(data: bytes) -> str:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    n = int.from_bytes(data, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = alphabet[r] + out
    return "1" * (len(data) - len(data.lstrip(b"\0"))) + out
