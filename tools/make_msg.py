"""Write web/msg.css: a SOL transfer from your address, with a fresh blockhash.

    python3 tools/make_msg.py FROM_ADDRESS TO_ADDRESS SOL [--rpc URL] [--out web/msg.css]

A blockhash expires after roughly a minute, so sign soon after running this.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cssig import solana  # noqa: E402

DEVNET = "https://api.devnet.solana.com"


def rpc(url: str, method: str, params: list | None = None) -> dict:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        reply = json.load(resp)
    if "error" in reply:
        raise RuntimeError(reply["error"])
    return reply["result"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("sender")
    ap.add_argument("recipient")
    ap.add_argument("sol", type=Decimal)
    ap.add_argument("--rpc", default=DEVNET)
    ap.add_argument("--out", default="web/msg.css")
    args = ap.parse_args()
    lamports = int(args.sol * 1_000_000_000)
    blockhash = rpc(args.rpc, "getLatestBlockhash", [{"commitment": "finalized"}])["value"]["blockhash"]
    msg = solana.transfer_message(solana.b58decode(args.sender, 32), solana.b58decode(args.recipient, 32),
                                  lamports, solana.b58decode(blockhash, 32))
    Path(args.out).write_text(solana.message_css(msg))
    print(f"{args.out}: send {lamports} lamports, blockhash {blockhash}")


if __name__ == "__main__":
    main()
