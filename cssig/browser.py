"""Run a compiled page in headless Chrome and read values back (testing only)."""
from __future__ import annotations

import time

from playwright.sync_api import sync_playwright


def read(html: str, names: list[str], element: str = "out", timeout_ms: int = 600_000) -> tuple[list[int], float]:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        started = time.time()
        page.set_content(html, timeout=timeout_ms)
        raw = page.evaluate(
            "([id, names]) => { const s = getComputedStyle(document.getElementById(id));"
            " return names.map(n => s.getPropertyValue('--' + n)); }",
            [element, names],
        )
        elapsed = time.time() - started
        browser.close()
    return [int(float(v)) for v in raw], elapsed
