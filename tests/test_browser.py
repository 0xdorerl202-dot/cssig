"""End to end in headless Chrome: the stylesheet itself must produce the signature."""
import unittest

from cssig.compiler import Program
from cssig.ed25519 import sign
from cssig.emit import test_page

try:
    from cssig.browser import read
except ImportError:  # pragma: no cover
    read = None

SEED = bytes.fromhex("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb")
MESSAGE = bytes.fromhex("72")
SIGNATURE = bytes.fromhex(
    "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
    "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00")


@unittest.skipIf(read is None, "playwright not installed")
class BrowserTest(unittest.TestCase):
    def test_rfc8032_vector_2(self):
        prog = Program()
        out = sign(prog, prog.input("k_", list(SEED), 0, 255), prog.input("m_", list(MESSAGE), 0, 255))
        prog.output("sig", out["signature"])
        values, _ = read(test_page(prog), [v.slot.name for v in prog.outputs["sig"]])
        self.assertEqual(bytes(values), SIGNATURE)


if __name__ == "__main__":
    unittest.main()
