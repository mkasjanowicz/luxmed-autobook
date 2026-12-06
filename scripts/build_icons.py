#!/usr/bin/env python3
"""Rasterize app/static/icons/mark.svg into the PWA and Apple touch icons.

Development helper; the generated PNGs are committed. Requires requirements-ui.txt
(Playwright with Chromium). Run: python scripts/build_icons.py
"""
from __future__ import annotations

import base64
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ICONS = ROOT / "app" / "static" / "icons"
BACKGROUND = "#f3f6fb"

# (file name, canvas size, mark size as a share of the canvas, rounded preview corners)
TARGETS = [
    ("icon-192.png", 192, 0.72),
    ("icon-512.png", 512, 0.72),
    ("icon-maskable-512.png", 512, 0.56),
    ("apple-touch-icon.png", 180, 0.66),
    ("favicon-32.png", 32, 0.94),
]


def page_for(svg: str, size: int, share: float, background: str | None) -> str:
    data = base64.b64encode(svg.encode()).decode()
    mark = round(size * share)
    fill = f"background:{background};" if background else "background:transparent;"
    return (
        "<!doctype html><html><body style='margin:0'>"
        f"<div style='width:{size}px;height:{size}px;{fill}display:grid;place-items:center'>"
        f"<img src='data:image/svg+xml;base64,{data}' width='{mark}' height='{mark}'></div></body></html>"
    )


def main() -> None:
    svg = (ICONS / "mark.svg").read_text(encoding="utf-8")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for name, size, share in TARGETS:
            page = browser.new_page(viewport={"width": size, "height": size}, device_scale_factor=1)
            page.set_content(page_for(svg, size, share, None if name.startswith("favicon") else BACKGROUND))
            page.wait_for_timeout(150)
            page.screenshot(path=str(ICONS / name), omit_background=name.startswith("favicon"))
            page.close()
            print("wrote", name)
        browser.close()


if __name__ == "__main__":
    main()
