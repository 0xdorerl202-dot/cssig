"""SHA-512 (FIPS 180-4) over bytes that are Vals.

A 64-bit word is carried two ways at once: as 64 single bits, where rotations
are free and XOR is mod(a + b + c, 2), and as four 16-bit limbs, where
additions are cheap. Each new word is converted once from limbs to bits.
"""
from __future__ import annotations

from .compiler import Program, Val, lift, mod, total

K = [
    0x428a2f98d728ae22, 0x7137449123ef65cd, 0xb5c0fbcfec4d3b2f, 0xe9b5dba58189dbbc, 0x3956c25bf348b538,
    0x59f111f1b605d019, 0x923f82a4af194f9b, 0xab1c5ed5da6d8118, 0xd807aa98a3030242, 0x12835b0145706fbe,
    0x243185be4ee4b28c, 0x550c7dc3d5ffb4e2, 0x72be5d74f27b896f, 0x80deb1fe3b1696b1, 0x9bdc06a725c71235,
    0xc19bf174cf692694, 0xe49b69c19ef14ad2, 0xefbe4786384f25e3, 0x0fc19dc68b8cd5b5, 0x240ca1cc77ac9c65,
    0x2de92c6f592b0275, 0x4a7484aa6ea6e483, 0x5cb0a9dcbd41fbd4, 0x76f988da831153b5, 0x983e5152ee66dfab,
    0xa831c66d2db43210, 0xb00327c898fb213f, 0xbf597fc7beef0ee4, 0xc6e00bf33da88fc2, 0xd5a79147930aa725,
    0x06ca6351e003826f, 0x142929670a0e6e70, 0x27b70a8546d22ffc, 0x2e1b21385c26c926, 0x4d2c6dfc5ac42aed,
    0x53380d139d95b3df, 0x650a73548baf63de, 0x766a0abb3c77b2a8, 0x81c2c92e47edaee6, 0x92722c851482353b,
    0xa2bfe8a14cf10364, 0xa81a664bbc423001, 0xc24b8b70d0f89791, 0xc76c51a30654be30, 0xd192e819d6ef5218,
    0xd69906245565a910, 0xf40e35855771202a, 0x106aa07032bbd1b8, 0x19a4c116b8d2d0c8, 0x1e376c085141ab53,
    0x2748774cdf8eeb99, 0x34b0bcb5e19b48a8, 0x391c0cb3c5c95a63, 0x4ed8aa4ae3418acb, 0x5b9cca4f7763e373,
    0x682e6ff3d6b2b8a3, 0x748f82ee5defb2fc, 0x78a5636f43172f60, 0x84c87814a1f0ab72, 0x8cc702081a6439ec,
    0x90befffa23631e28, 0xa4506cebde82bde9, 0xbef9a3f7b2c67915, 0xc67178f2e372532b, 0xca273eceea26619c,
    0xd186b8c721c0c207, 0xeada7dd6cde0eb1e, 0xf57d4f7fee6ed178, 0x06f067aa72176fba, 0x0a637dc5a2c898a6,
    0x113f9804bef90dae, 0x1b710b35131c471b, 0x28db77f523047d84, 0x32caab7b40c72493, 0x3c9ebe0a15c9bebc,
    0x431d67c49c100d4c, 0x4cc5d4becb3e42b6, 0x597f299cfc657e2a, 0x5fcb6fab3ad6faec, 0x6c44198c4a475817,
]
H0 = [
    0x6a09e667f3bcc908, 0xbb67ae8584caa73b, 0x3c6ef372fe94f82b, 0xa54ff53a5f1d36f1,
    0x510e527fade682d1, 0x9b05688c2b3e6c1f, 0x1f83d9abfb41bd6b, 0x5be0cd19137e2179,
]
MASK = (1 << 64) - 1


class Word:
    """One 64-bit word: `limbs` (4 x 16 bits, low first) and `bits` (64, low first)."""

    __slots__ = ("limbs", "bits")

    def __init__(self, limbs: list[Val], bits: list[Val]):
        self.limbs, self.bits = limbs, bits

    @property
    def val(self) -> int:
        return sum(l.val << (16 * i) for i, l in enumerate(self.limbs))


def const_word(x: int) -> Word:
    return Word([lift((x >> (16 * i)) & 0xFFFF) for i in range(4)], [lift((x >> j) & 1) for j in range(64)])


def _bits_of(prog: Program, limbs: list[Val]) -> list[Val]:
    bits = []
    for l in limbs:
        for j in range(16):
            bits.append(prog.store(mod(l >> j, 2)))
    return bits


def word_from_limbs(prog: Program, limbs: list[Val]) -> Word:
    limbs = [prog.store(l) for l in limbs]
    return Word(limbs, _bits_of(prog, limbs))


def word_from_bytes(prog: Program, bytes8: list[Val]) -> Word:
    """Big-endian: bytes8[0] is the most significant byte."""
    limbs = [bytes8[7 - 2 * i - 1] * 256 + bytes8[7 - 2 * i] for i in range(4)]
    return word_from_limbs(prog, limbs)


def _limbs_of_bits(bits: list[Val]) -> list[Val]:
    return [total(bits[16 * i + j] * (1 << j) for j in range(16)) for i in range(4)]


def _rotr(bits: list[Val], n: int) -> list[Val]:
    return [bits[(j + n) % 64] for j in range(64)]


def _shr(bits: list[Val], n: int) -> list[Val]:
    return [bits[j + n] if j + n < 64 else lift(0) for j in range(64)]


def _xor3_inline(x: list[Val], y: list[Val], z: list[Val]) -> list[Val]:
    return [mod(a + b + c, 2) for a, b, c in zip(x, y, z)]


def _add(prog: Program, operands: list[list[Val]]) -> Word:
    """Sum of words given as limb lists, modulo 2**64."""
    out, carry = [], lift(0)
    for i in range(4):
        v = total(op[i] for op in operands) + carry
        out.append(prog.store(mod(v, 1 << 16)))
        carry = prog.store(v >> 16) if i < 3 else lift(0)
    return Word(out, _bits_of(prog, out))


def compress(prog: Program, state: list[Word], block: list[Val]) -> list[Word]:
    assert len(block) == 128
    w: list[Word] = [word_from_bytes(prog, block[8 * t: 8 * t + 8]) for t in range(16)]
    a, b, c, d, e, f, g, h = state
    for t in range(80):
        if t >= 16:
            s0 = _xor3_inline(_rotr(w[t - 15].bits, 1), _rotr(w[t - 15].bits, 8), _shr(w[t - 15].bits, 7))
            s1 = _xor3_inline(_rotr(w[t - 2].bits, 19), _rotr(w[t - 2].bits, 61), _shr(w[t - 2].bits, 6))
            w.append(_add(prog, [_limbs_of_bits(s1), w[t - 7].limbs, _limbs_of_bits(s0), w[t - 16].limbs]))
        # Sigma, Ch and Maj are each read once, so they stay inline inside the sums.
        big_s1 = _xor3_inline(_rotr(e.bits, 14), _rotr(e.bits, 18), _rotr(e.bits, 41))
        ch = [gg + ee * (ff - gg) for ee, ff, gg in zip(e.bits, f.bits, g.bits)]
        big_s0 = _xor3_inline(_rotr(a.bits, 28), _rotr(a.bits, 34), _rotr(a.bits, 39))
        maj = [(x + y + z) >> 1 for x, y, z in zip(a.bits, b.bits, c.bits)]
        k = const_word(K[t]).limbs
        t1 = [prog.store(total([h.limbs[i], s1, c1, k[i], w[t].limbs[i]]))
              for i, (s1, c1) in enumerate(zip(_limbs_of_bits(big_s1), _limbs_of_bits(ch)))]
        t2 = [s0 + mj for s0, mj in zip(_limbs_of_bits(big_s0), _limbs_of_bits(maj))]
        new_e = _add(prog, [d.limbs, t1])
        new_a = _add(prog, [t1, t2])
        a, b, c, d, e, f, g, h = new_a, a, b, c, new_e, e, f, g
    return [_add(prog, [s.limbs, x.limbs]) for s, x in zip(state, (a, b, c, d, e, f, g, h))]


def pad(message: list[Val]) -> list[Val]:
    n = len(message)
    padded = list(message) + [lift(0x80)]
    while len(padded) % 128 != 112:
        padded.append(lift(0))
    padded += [lift(b) for b in (8 * n).to_bytes(16, "big")]
    return padded


def sha512(prog: Program, message: list[Val]) -> list[Val]:
    """Digest as 64 byte Vals."""
    data = pad(message)
    state = [const_word(x) for x in H0]
    for i in range(0, len(data), 128):
        state = compress(prog, state, data[i: i + 128])
        prog.new_level()
    out = []
    for word in state:
        for i in reversed(range(4)):
            out.append(prog.store(word.limbs[i] >> 8))
            out.append(prog.store(mod(word.limbs[i], 256)))
    return out
