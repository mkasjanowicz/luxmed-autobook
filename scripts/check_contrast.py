#!/usr/bin/env python3
"""Check WCAG contrast of semantic token pairs in app/static/css/tokens.css (light and dark).

Run: python scripts/check_contrast.py   (exit code 1 when a required pair fails)
"""
from __future__ import annotations

import math
import re
import sys
from pathlib import Path

TOKENS = Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "tokens.css"

# (foreground, background, minimum ratio). 4.5 text, 3.0 large text / UI components.
PAIRS = [
    ("ink", "bg", 4.5), ("ink", "surface", 4.5), ("ink-2", "surface", 4.5), ("ink-2", "bg", 4.5),
    ("ink-2", "bg-nav", 4.5), ("ink-3", "surface", 4.5), ("ink-3", "bg", 4.5), ("ink-3", "surface-2", 4.5),
    ("ink-3", "bg-nav", 4.5),
    ("on-accent", "accent", 4.5), ("on-accent", "accent-hover", 4.5), ("accent-ink", "surface", 4.5),
    ("accent-ink", "bg", 4.5), ("accent-ink", "accent-soft", 4.5),
    ("success", "surface", 4.5), ("success", "success-soft", 4.5),
    ("warning", "surface", 4.5), ("warning", "warning-soft", 4.5),
    ("danger", "surface", 4.5), ("danger", "danger-soft", 4.5),
    ("demo", "demo-soft", 4.5),
    ("line-strong", "surface", 1.3), ("focus", "surface", 3.0), ("focus", "bg", 3.0),
    ("success-dot", "surface", 2.0), ("warning-dot", "surface", 1.5), ("danger-dot", "surface", 3.0),
]


def oklch_to_luminance(l: float, c: float, h: float) -> float:
    a, b = c * math.cos(math.radians(h)), c * math.sin(math.radians(h))
    l_, m_, s_ = (l + 0.3963377774 * a + 0.2158037573 * b, l - 0.1055613458 * a - 0.0638541728 * b,
                  l - 0.0894841775 * a - 1.2914855480 * b)
    lc, mc, sc = l_ ** 3, m_ ** 3, s_ ** 3
    r = 4.0767416621 * lc - 3.3077115913 * mc + 0.2309699292 * sc
    g = -1.2684380046 * lc + 2.6097574011 * mc - 0.3413193965 * sc
    bl = -0.0041960863 * lc - 0.7034186147 * mc + 1.7076147010 * sc
    r, g, bl = (min(1.0, max(0.0, value)) for value in (r, g, bl))
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl


def parse_block(text: str) -> dict[str, float]:
    values = {}
    for name, l, c, h in re.findall(r"--([\w-]+):\s*oklch\(([\d.]+) ([\d.]+) ([\d.]+)\)", text):
        values[name] = oklch_to_luminance(float(l), float(c), float(h))
    return values


def ratio(a: float, b: float) -> float:
    high, low = max(a, b), min(a, b)
    return (high + 0.05) / (low + 0.05)


def main() -> int:
    css = TOKENS.read_text(encoding="utf-8")
    light_block = css.split(":root[data-theme=\"dark\"]")[0]
    dark_block = css.split(":root[data-theme=\"dark\"]")[1].split("@media")[0]
    light = parse_block(light_block)
    dark = {**light, **parse_block(dark_block)}
    failed = 0
    for theme, values in (("light", light), ("dark", dark)):
        for fg, bg, minimum in PAIRS:
            value = ratio(values[fg], values[bg])
            ok = value >= minimum
            failed += not ok
            print(f"{theme:5} {fg:>12} on {bg:<13} {value:5.2f}  (min {minimum})  {'ok' if ok else 'FAIL'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
