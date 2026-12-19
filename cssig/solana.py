"""The one Solana message shape the page understands: a plain SOL transfer.

Legacy message, 150 bytes:
    header        3   (1 signer, 0 read-only signers, 1 read-only account)
    key count     1   (3)
    keys         96   from, to, system program
    blockhash    32
    ix count      1   (1)
    instruction  17   program 2, accounts [0, 1], data = u32 2 (Transfer) + u64 lamports
"""
from __future__ import annotations

import struct

ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
SYSTEM_PROGRAM = bytes(32)
MESSAGE_LEN = 150

OFF_FROM, OFF_TO, OFF_SYSTEM, OFF_BLOCKHASH = 4, 36, 68, 100
OFF_LAMPORTS = 142
TEMPLATE = {0: 1, 1: 0, 2: 1, 3: 3, 132: 1, 133: 2, 134: 2, 135: 0, 136: 1, 137: 12,
            138: 2, 139: 0, 140: 0, 141: 0, **{OFF_SYSTEM + i: 0 for i in range(32)}}


def b58encode(data: bytes) -> str:
    n = int.from_bytes(data, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = ALPHABET[r] + out
    return "1" * (len(data) - len(data.lstrip(b"\0"))) + out


def b58decode(text: str, length: int) -> bytes:
    n = 0
    for ch in text:
        n = n * 58 + ALPHABET.index(ch)
    body = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    zeros = len(text) - len(text.lstrip("1"))
    out = b"\0" * zeros + body
    if len(out) != length:
        raise ValueError(f"expected {length} bytes, got {len(out)}")
    return out


def transfer_message(sender: bytes, recipient: bytes, lamports: int, blockhash: bytes) -> bytes:
    for name, key in (("sender", sender), ("recipient", recipient), ("blockhash", blockhash)):
        if len(key) != 32:
            raise ValueError(f"{name} must be 32 bytes")
    msg = (bytes([1, 0, 1, 3]) + sender + recipient + SYSTEM_PROGRAM + blockhash
           + bytes([1, 2, 2, 0, 1, 12]) + struct.pack("<IQ", 2, lamports))
    assert len(msg) == MESSAGE_LEN
    return msg


def transaction(signature: bytes, message: bytes) -> bytes:
    if len(signature) != 64:
        raise ValueError("signature must be 64 bytes")
    return bytes([1]) + signature + message


def message_css(message: bytes) -> str:
    """The stylesheet that hands a message to the page."""
    if len(message) != MESSAGE_LEN:
        raise ValueError(f"message must be {MESSAGE_LEN} bytes")
    return ":root{" + ";".join(f"--msg_{i}:{b}" for i, b in enumerate(message)) + "}\n"
