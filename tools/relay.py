"""Open the page in headless Chrome, press Sign, and broadcast what the CSS produced.

    python3 tools/relay.py [--web web] [--rpc URL] [--dry-run]

This script is the only moving part outside the page. It never sees the key:
it reads the finished signature from the page's computed style, checks it
against the address in msg.css, and sends the transaction.
"""
from __future__ import annotations

import argparse
import base64
import functools
import http.server
import json
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cssig import solana  # noqa: E402
from tools.make_msg import DEVNET, rpc  # noqa: E402


def read_message(css: str) -> bytes:
    values = dict((int(i), int(v)) for i, v in re.findall(r"--msg_(\d+):(\d+)", css))
    return bytes(values[i] for i in range(solana.MESSAGE_LEN))


def sign_in_browser(web: Path, names: list[str]) -> tuple[bytes, float]:
    from playwright.sync_api import sync_playwright

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(web))
    handler.log_message = lambda *a: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{server.server_port}/index.html", timeout=600_000)
            started = time.time()
            page.click("label[for=go]")
            raw = page.evaluate(
                "names => { const s = getComputedStyle(document.getElementById('out'));"
                " return names.map(n => s.getPropertyValue('--' + n)); }", names)
            elapsed = time.time() - started
            browser.close()
    finally:
        server.shutdown()
    return bytes(int(v) for v in raw), elapsed


def verify(public: bytes, signature: bytes, message: bytes) -> bool:
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        print("cryptography not installed; skipping local verification")
        return True
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(signature, message)
        return True
    except InvalidSignature:
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--web", default="web")
    ap.add_argument("--rpc", default=DEVNET)
    ap.add_argument("--dry-run", action="store_true", help="sign and verify locally, send nothing")
    ap.add_argument("--simulate", action="store_true", help="ask the cluster to check the signature, send nothing")
    args = ap.parse_args()
    web = Path(args.web)
    message = read_message((web / "msg.css").read_text())
    names = json.loads((web / "manifest.json").read_text())["sig"]
    signature, elapsed = sign_in_browser(web, names)
    sender = message[solana.OFF_FROM: solana.OFF_FROM + 32]
    print(f"signed by the stylesheet in {elapsed:.1f}s")
    print("signature", solana.b58encode(signature))
    if not verify(sender, signature, message):
        sys.exit("signature does not verify for the sender in msg.css (wrong key in the grid?)")
    if args.dry_run:
        return
    tx = base64.b64encode(solana.transaction(signature, message)).decode()
    if args.simulate:
        result = rpc(args.rpc, "simulateTransaction", [tx, {"encoding": "base64", "sigVerify": True}])
        err = result["value"]["err"]
        if err == "BlockhashNotFound":
            sys.exit("blockhash expired before the check; run make_msg.py again")
        verdict = "SignatureFailure" if err == "SignatureFailure" else "signature valid"
        print(f"cluster says: {verdict} (simulation result: {err or 'ok'})")
        return
    txid = rpc(args.rpc, "sendTransaction", [tx, {"encoding": "base64"}])
    cluster = "?cluster=devnet" if args.rpc == DEVNET else ""
    print(f"sent: https://solscan.io/tx/{txid}{cluster}")


if __name__ == "__main__":
    main()
