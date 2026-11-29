#!/usr/bin/env python3
"""Make Graphite's wallpaper: slate light drifting over graphite.

    dev/gen-wallpaper.py                      → wallpapers/Graphite/graphite.jpg (3840×2160)
    dev/gen-wallpaper.py out.png 1280 720     a small preview

Graphite's glass is tuned for a dark picture with some colour in it: the top bar
and dock are near-clear and blend into it, and the blur pipelines lift it with
a white frost rather than dimming it. A flat dark picture would make the glass
look like grey strips, so this one has soft light for the blur to carry: a wide
slate glow low on the left, a faint one high on the right, and a long thin band
across. Fine grain keeps the gradients from banding. Needs numpy and Pillow.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent.parent


def rgb(hex_):
    return np.array([int(hex_[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float64) / 255


def blob(x, y, cx, cy, rx, ry):
    return np.exp(-(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2))


def render(w: int, h: int, seed: int = 50) -> np.ndarray:
    aspect = w / h
    y, x = np.mgrid[0:h, 0:w].astype(np.float64)
    x, y = x / h, y / h                                       # 0..aspect across, 0..1 down
    img = (rgb("#0d1015") * (1 - y)[..., None] + rgb("#14171d") * y[..., None])   # graphite, a little lighter low
    light = [
        (blob(x, y, 0.18 * aspect, 0.92, 0.55, 0.42), rgb("#5d7186"), 0.55),   # slate, low left
        (blob(x, y, 0.42 * aspect, 1.05, 0.70, 0.30), rgb("#3b4a5e"), 0.45),   # deep slate under it
        (blob(x, y, 0.86 * aspect, 0.12, 0.45, 0.30), rgb("#4a5a6e"), 0.30),   # faint, high right
        (blob(x, y, 0.62 * aspect, 0.40, 0.55, 0.35), rgb("#2a3446"), 0.35),   # indigo haze, middle
    ]
    # a long thin band rising from left to right, brightest a third of the way along
    t = x / aspect
    curve = 0.78 - 0.42 * t + 0.10 * np.sin(t * np.pi * 1.3)
    band = np.exp(-((y - curve) / (0.035 + 0.05 * t)) ** 2) * np.exp(-((t - 0.35) / 0.42) ** 2)
    light.append((band, rgb("#a8b8ca"), 0.22))
    for mask, colour, strength in light:
        a = (mask * strength)[..., None]
        img = img * (1 - a) + colour * a                       # over
    # a slight vignette, so the corners sit under the bar and dock
    img *= (0.88 + 0.12 * blob(x, y, 0.5 * aspect, 0.55, 0.9 * aspect, 0.9))[..., None]
    grain = np.random.default_rng(seed).normal(0, 1.1 / 255, (h, w, 1))
    return np.clip(img + grain, 0, 1)


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "wallpapers/Graphite/graphite.jpg"
    w, h = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (3840, 2160)
    img = Image.fromarray((render(w, h) * 255 + 0.5).astype(np.uint8))
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix.lower() in (".jpg", ".jpeg"):
        img.save(out, quality=90, subsampling=0, optimize=True)
    else:
        img.save(out)
    luma = np.asarray(img.convert("L"), dtype=np.float64).mean()
    print(f"{out} ({w}×{h}, {out.stat().st_size // 1024} KB, mean luma {luma:.0f}/255)")


if __name__ == "__main__":
    main()
