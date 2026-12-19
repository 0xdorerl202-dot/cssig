"""Compile the signer and write the static site into web/.

    python3 build.py [--key HEX64] [--out web]

The key given here only fills the default position of the key grid. It ends up
in the page source, so use a throwaway devnet key.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from cssig import emit, solana, wallet

HEX = "0123456789abcdef"
B58 = solana.ALPHABET

CSP = ("default-src 'none'; style-src 'self'; img-src 'none'; font-src 'none'; "
       "connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")

COUNTER_STYLES = """
@counter-style cs-blank { system: cyclic; symbols: "\\200B"; }
@counter-style cs-b58 { system: fixed 0; symbols: %s; fallback: cs-blank; }
@counter-style cs-hex { system: fixed 0; symbols: %s; fallback: cs-blank; }
@counter-style cs-dec { system: fixed 0; symbols: "0" "1" "2" "3" "4" "5" "6" "7" "8" "9"; fallback: cs-blank; }
@counter-style cs-dot { system: fixed 0; symbols: "."; fallback: cs-blank; }
@counter-style cs-signer { system: fixed 0; symbols: "does not match this key" "matches this key"; }
@counter-style cs-plain { system: fixed 0; symbols: "unknown shape, do not send" "plain SOL transfer"; }
""" % (" ".join(f'"{c}"' for c in B58), " ".join(f'"{c}"' for c in HEX))

STYLE = Path(__file__).with_name("ui.css")


def counters(prefix: str, names: list[str], style: str) -> str:
    reset = " ".join(f"{prefix}{i} var(--{n})" for i, n in enumerate(names))
    content = " ".join(f"counter({prefix}{i},{style})" for i in range(len(names)))
    return f"counter-reset:{reset};", f"content:{content};"


def display_rules(w: wallet.Wallet) -> str:
    rules = []
    spec = [
        ("address", "a", "cs-b58"), ("txid", "t", "cs-b58"), ("to", "r", "cs-b58"),
        ("whole", "w", "cs-dec"), ("dot", "d", "cs-dot"), ("frac", "f", "cs-dec"),
        ("signer_ok", "s", "cs-signer"), ("plain_ok", "p", "cs-plain"),
    ]
    for key, prefix, style in spec:
        names = [v.slot.name for v in w.shown[key]]
        reset, content = counters(prefix, names, style)
        rules.append(f"#out .v-{key}{{{reset}}}#out .v-{key}::after{{{content}}}")
    sig = [v.slot.name for v in w.shown["sig"]]
    hi = " ".join(f"x{i} var(--{n})" for i, n in enumerate(sig))
    rules.append(f"#out .v-sig{{counter-reset:{hi};}}")
    parts = []
    for i in range(64):
        parts.append(f"counter(x{i},cs-hexbyte)")
    rules.append("@counter-style cs-hexbyte { system: numeric; symbols: %s; pad: 2 \"0\"; }"
                 % " ".join(f'"{c}"' for c in HEX))
    rules.append(f"#out .v-sig::after{{content:{' '.join(parts)};}}")
    return "\n".join(rules)


def key_rules() -> str:
    return "\n".join(f":root:has(#k{c}{HEX[h]}:checked){{--key_{c}:{h}}}" for c in range(64) for h in range(16))


def key_grid(default: bytes) -> str:
    nibbles = [n for b in default for n in (b >> 4, b & 15)]
    cols = []
    for c in range(64):
        cells = []
        for h in range(16):
            checked = " checked" if nibbles[c] == h else ""
            cells.append(f'<input type="radio" name="k{c}" id="k{c}{HEX[h]}"{checked}>'
                         f'<label for="k{c}{HEX[h]}">{HEX[h]}</label>')
        cols.append(f'<div class="col">{"".join(cells)}</div>')
    return f'<div class="grid" role="group" aria-label="private key, one hex digit per column">{"".join(cols)}</div>'


def page(w: wallet.Wallet, default_key: bytes) -> str:
    leaf = """
<section class="panel">
  <div class="row"><span class="k">Your address</span><span class="v mono v-address"></span></div>
  <div class="row"><span class="k">This page will sign</span><span class="v">Send <b class="mono"><span class="v-whole"></span><span class="v-dot"></span><span class="v-frac"></span></b> SOL to <span class="mono v-to"></span></span></div>
  <div class="row"><span class="k">Message</span><span class="v v-plain_ok"></span></div>
  <div class="row"><span class="k">Sender</span><span class="v v-signer_ok"></span></div>
  <div class="row"><span class="k">Transaction id</span><span class="v mono v-txid"></span></div>
  <div class="row"><span class="k">Signature (hex)</span><span class="v mono small v-sig"></span></div>
</section>"""
    nest = emit.nest(w.prog, inner=leaf, leaf_id="out")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>cssig: a Solana wallet with no JavaScript</title>
<link rel="stylesheet" href="ui.css">
<link rel="stylesheet" href="engine.css">
<link rel="stylesheet" href="msg.css">
</head>
<body>
<input type="checkbox" id="go">
<header>
  <h1>cssig</h1>
  <p>An Ed25519 signer for Solana written in CSS. This page has no JavaScript, and its
  Content Security Policy forbids every request except its own stylesheets, so the key
  you punch in below has no way to leave this tab.</p>
</header>
<section class="key">
  <h2>1. Punch in your private key <small>32 bytes, one hex digit per column</small></h2>
  {key_grid(default_key)}
  <p class="note">The default key is a public test key for Solana devnet. Never put a key that holds real funds into a page you did not build yourself.</p>
</section>
<section class="act">
  <h2>2. Sign <small>the stylesheet engine does the math; it takes a few seconds</small></h2>
  <label for="go" class="button"><span class="off">Sign with this key</span><span class="on">Edit the key</span></label>
</section>
<main id="nest">{nest}</main>
<footer>The transaction to sign comes from <code>msg.css</code>. Read the source: there is nothing else.</footer>
</body>
</html>
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", help="default key, 64 hex digits (devnet throwaway)")
    ap.add_argument("--out", default="web")
    args = ap.parse_args()
    key = bytes.fromhex(args.key) if args.key else os.urandom(32)
    sample_msg = solana.transfer_message(bytes(range(32)), bytes(range(32, 64)), 10_000_000, bytes(32))
    w = wallet.build(key, sample_msg)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    engine = emit.stylesheet(w.prog, scope="#go:checked ~ #nest ")
    (out / "engine.css").write_text(engine)
    ui = STYLE.read_text() + COUNTER_STYLES + display_rules(w) + "\n" + key_rules() + "\n"
    (out / "ui.css").write_text(ui)
    (out / "index.html").write_text(page(w, key))
    manifest = {k: [v.slot.name for v in w.shown[k]] for k in ("sig",)}
    (out / "manifest.json").write_text(json.dumps(manifest))
    if not (out / "msg.css").exists():
        (out / "msg.css").write_text(solana.message_css(sample_msg))
    print(f"levels {len(w.prog.levels)}  engine.css {len(engine) / 1e6:.1f} MB  -> {out}/")


if __name__ == "__main__":
    main()
