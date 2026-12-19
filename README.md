# cssig

A Solana wallet page with no JavaScript. The Ed25519 signature is computed by
the browser's style engine: SHA-512, curve arithmetic over 2^255 - 19, base58,
all of it is CSS.

Live demo: https://0xdorerl202-dot.github.io/cssig/ (devnet, public test key)

![demo](docs/demo.gif)

The page has a Content Security Policy of `default-src 'none'` plus its own
stylesheets. It cannot run a script, open a connection, load an image or a
font, or submit a form. You punch a key into a grid of radio buttons, press
Sign, and the stylesheet derives your address, decodes the transaction it is
about to sign, and prints the signature.

Every signature is checked against the `cryptography` library and the RFC 8032
test vectors. First transaction signed by the stylesheet, finalized on devnet:
[33rb6N4o...ksymfH1W](https://solscan.io/tx/33rb6N4o394ZiXnwhScLCzBgSGCxs6DGZp2YLzc8TKoab1RWGBoBuPL2EcjK1xx4C18wcuUmghx3JpoMksymfH1W?cluster=devnet).

## Why

Most wallet attacks go through code running next to your key: a poisoned
dependency, an injected script, a malicious extension talking to the page.
cssig is an experiment in removing the code entirely. What runs is a fixed
stylesheet; what it can do with your key is bounded by what CSS can do, and
under this CSP that does not include talking to anyone.

It is also a fun answer to the question "is CSS a programming language".

## How it works

`cssig/` is a small compiler. The signing algorithm is written in Python
against a `Val` type; every operation is traced twice, once as CSS text and
once as an exact integer, and the compiler tracks the range of every value.

Three facts about Chrome shape the design, all measured in headless Chrome 161:

1. Inside one `calc()` Chrome computes in doubles, so any integer up to 2^53 is
   exact. The compiler proves every inline expression stays below that.
2. A value stored in a registered custom property keeps only six significant
   digits. Stored values are therefore limited to +-999,999, and big products
   are split into 16-bit pieces before they are stored.
3. An unregistered custom property is substituted as text, so it works as a
   macro: an expression is written once in the file and expanded inside each
   reader's `calc()`. This halved the stylesheet.

Long dependency chains overflow the engine's stack, so the program is cut into
24 nested elements; each level inherits the values it needs from its parent
through registered `@property` declarations.

The arithmetic:

| part | representation |
| --- | --- |
| field mod 2^255 - 19 | 16 signed 16-bit limbs, loosely reduced, 2^256 = 38 |
| scalars mod L | 16-bit limbs, three folds by 2^252 = -c, then two conditional subtractions |
| SHA-512 | each word kept both as 64 bits (rotations are free, XOR is `mod(a+b+c, 2)`) and as four 16-bit limbs (additions) |
| k * B | radix-16 comb over a precomputed table, 64 mixed additions per scalar, no doublings |
| inversion | one shared Fermat inversion for both points (Montgomery's trick) |
| display | base58 and decimal by long division; `@counter-style` turns numbers into glyphs |

The key enters through 1024 radio buttons: `:root:has(#k5a:checked) { --key_5: 10 }`.
The engine rules only match while the Sign checkbox is ticked, so editing the
key does not recompute anything.

## Numbers

| | |
| --- | --- |
| stylesheet | 30.4 MB (4.1 MB gzipped), 20k registered properties |
| nesting depth | 24 elements |
| signing time | about 3 s in headless Chrome on 2 vCPUs |
| source | about 1,600 lines of Python |

## Try it

```
pip install playwright cryptography
python3 -m playwright install chromium
python3 build.py --key "$(cat docs/devnet-demo-key.txt)"
python3 -m http.server -d web
```

Open http://localhost:8000. `docs/devnet-demo-key.txt` is a public devnet key; pass your own throwaway key to use another. The key you pass to `build.py` is only the grid's
default position, and it is written into the page, so treat it as public.

To sign a real devnet transfer:

```
python3 tools/make_msg.py <your address> <recipient> 0.01     # writes web/msg.css with a fresh blockhash
python3 tools/relay.py --simulate                             # sign in headless Chrome, ask devnet to verify
python3 tools/relay.py                                        # sign and send
```

The address shown on the page is the one to fund. A blockhash expires after
about a minute, so sign soon after `make_msg.py`.

## Tests

```
python3 -m unittest discover tests
```

`test_trace.py` runs in seconds without a browser: field, scalar, SHA-512,
base58 and full signatures (RFC 8032 vector 1, random transfers) against
reference implementations, plus the compiler's range checks.
`test_browser.py` runs RFC 8032 vector 2 inside headless Chrome.

## Limits, honestly

- Tested in Chromium only. The design depends on `@property`, `:has()`,
  `mod()` and `round()` in `calc()`, and Chrome's precision behavior.
- One message shape: a plain SOL transfer of exactly 150 bytes. The page tells
  you when the message in `msg.css` is anything else, but it signs whatever it
  is given.
- No JavaScript does not mean no attack surface. A browser extension can read
  the DOM, the host serving the page can swap it, and nobody has studied
  timing side channels in a style engine. Build it yourself and read the CSS.
- The signature is drawn with CSS counters, which cannot be selected or copied.
  `tools/relay.py` reads it from computed style; that script never sees the key.
- Not audited. Devnet and throwaway keys only.

## License

MIT
