"""The whole page as one program: key and message in, everything shown out."""
from __future__ import annotations

from dataclasses import dataclass

from . import encode, solana
from .compiler import Program, Val, clamp01, eq_const, lift
from .ed25519 import sign


@dataclass
class Wallet:
    prog: Program
    shown: dict[str, list[Val]]          # display name -> digits/flags read by the page


def build(key: bytes, message: bytes) -> Wallet:
    """`key` and `message` are only sample values used to check the trace."""
    prog = Program()
    nib = [n for b in key for n in (b >> 4, b & 15)]
    nibbles = prog.input("key_", nib, 0, 15)
    msg = prog.input("msg_", list(message), 0, 255)
    seed = [prog.store(nibbles[2 * i] * 16 + nibbles[2 * i + 1]) for i in range(32)]

    out = sign(prog, seed, msg)
    pub, sig = out["public"], out["signature"]

    sender = msg[solana.OFF_FROM: solana.OFF_FROM + 32]
    recipient = msg[solana.OFF_TO: solana.OFF_TO + 32]
    lamports = msg[solana.OFF_LAMPORTS: solana.OFF_LAMPORTS + 8]

    same = lift(1)
    for a, b in zip(sender, pub):
        same = prog.store(same * eq_const(a - b, 0))
    plain = lift(1)
    for off, want in solana.TEMPLATE.items():
        plain = prog.store(plain * eq_const(msg[off], want))

    digits = encode.decimal(prog, lamports, 20)
    whole, frac = digits[:11], digits[11:]
    whole = _strip_leading(prog, whole)
    frac, any_frac = _strip_trailing(prog, frac)

    shown = {
        "address": encode.base58(prog, pub),
        "txid": encode.base58(prog, sig),
        "to": encode.base58(prog, recipient),
        "whole": whole,
        "dot": [prog.store(encode.BLANK - encode.BLANK * any_frac)],
        "frac": frac,
        "signer_ok": [same],
        "plain_ok": [plain],
        "sig": sig,
    }
    for name, vals in shown.items():
        prog.output(name, vals)
    return Wallet(prog, {k: prog.outputs[k] for k in shown})


def _strip_leading(prog: Program, digits: list[Val]) -> list[Val]:
    """Hide leading zeros, but always keep the last digit."""
    out, seen = [], lift(0)
    for i, d in enumerate(digits):
        seen = prog.store(clamp01(seen + d)) if i < len(digits) - 1 else lift(1)
        out.append(prog.store(encode.BLANK + (d - encode.BLANK) * seen))
    return out


def _strip_trailing(prog: Program, digits: list[Val]) -> tuple[list[Val], Val]:
    out, seen = [], lift(0)
    for d in reversed(digits):
        seen = prog.store(clamp01(seen + d))
        out.append(prog.store(encode.BLANK + (d - encode.BLANK) * seen))
    return out[::-1], seen
