"""Fast checks of the traced programs against reference implementations.

Every Val carries the exact integer it would have for the sample input, and
the compiler proves each value stays inside the range the browser computes
exactly, so these tests run without a browser.
"""
import hashlib
import os
import random
import unittest

from cssig import encode, field as F, scalar as S, solana
from cssig.compiler import Program, RangeError, lift
from cssig.ed25519 import sign
from cssig.sha512 import sha512

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:  # pragma: no cover
    Ed25519PrivateKey = None


def fe_input(prog, x):
    return F.Fe(prog.input(f"x{random.random():.9f}_".replace(".", ""), [(x >> (16 * i)) & 0xFFFF for i in range(16)], 0, 0xFFFF))


class FieldTest(unittest.TestCase):
    def test_mul_invert_canonical(self):
        rng = random.Random(7)
        for _ in range(3):
            prog = Program()
            x, y = rng.randrange(F.P), rng.randrange(F.P)
            X, Y = fe_input(prog, x), fe_input(prog, y)
            m = F.mul(prog, X - Y, X + Y)
            self.assertEqual(m.val, (x - y) * (x + y) % F.P)
            inv = F.invert(prog, m)
            limbs = F.canonical(prog, inv)
            self.assertEqual(sum(l.val << (16 * i) for i, l in enumerate(limbs)), pow(m.val, F.P - 2, F.P))

    def test_canonical_edges(self):
        for x in (0, 1, F.P - 1, 18, 2**255 - 20):
            prog = Program()
            limbs = F.canonical(prog, F.mul(prog, fe_input(prog, x), F.const(1)))
            self.assertEqual(sum(l.val << (16 * i) for i, l in enumerate(limbs)), x % F.P)


class ScalarTest(unittest.TestCase):
    def test_reduce(self):
        rng = random.Random(3)
        cases = [0, S.L - 1, S.L, S.L + 1, 2**512 - 1, 2**252, 7 * S.L] + [rng.randrange(2**512) for _ in range(20)]
        for x in cases:
            prog = Program()
            limbs = prog.input("x_", [(x >> (16 * i)) & 0xFFFF for i in range(32)], 0, 0xFFFF)
            self.assertEqual(S.value(S.reduce(prog, limbs)), x % S.L)


class Sha512Test(unittest.TestCase):
    def test_lengths(self):
        for n in (0, 1, 111, 112, 128, 150, 214):
            data = os.urandom(n)
            prog = Program()
            digest = sha512(prog, prog.input("m_", list(data), 0, 255))
            self.assertEqual(bytes(v.val for v in digest), hashlib.sha512(data).digest())


class Base58Test(unittest.TestCase):
    def test_against_python(self):
        for data in (bytes(32), b"\0\0" + os.urandom(30), os.urandom(32), os.urandom(64)):
            prog = Program()
            digits = encode.base58(prog, prog.input("b_", list(data), 0, 255))
            self.assertEqual(encode.base58_text(digits), solana.b58encode(data))


@unittest.skipIf(Ed25519PrivateKey is None, "cryptography not installed")
class SignTest(unittest.TestCase):
    def test_rfc8032_vector_1(self):
        seed = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        expected = bytes.fromhex(
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
            "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
        prog = Program()
        out = sign(prog, prog.input("k_", list(seed), 0, 255), [])
        self.assertEqual(bytes(v.val for v in out["signature"]), expected)

    def test_random_transfer(self):
        seed = os.urandom(32)
        key = Ed25519PrivateKey.from_private_bytes(seed)
        pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        msg = solana.transfer_message(pub, os.urandom(32), 123_456_789, os.urandom(32))
        prog = Program()
        out = sign(prog, prog.input("k_", list(seed), 0, 255), prog.input("m_", list(msg), 0, 255))
        self.assertEqual(bytes(v.val for v in out["public"]), pub)
        self.assertEqual(bytes(v.val for v in out["signature"]), key.sign(msg))


class CompilerTest(unittest.TestCase):
    def test_store_rejects_imprecise_values(self):
        prog = Program()
        (x,) = prog.input("x_", [5], 0, 2000)
        with self.assertRaises(RangeError):
            prog.store(x * x)

    def test_inline_rejects_double_overflow(self):
        prog = Program()
        (x,) = prog.input("x_", [5], 0, 2**30)
        with self.assertRaises(RangeError):
            x * x * x * lift(2**40)


if __name__ == "__main__":
    unittest.main()
