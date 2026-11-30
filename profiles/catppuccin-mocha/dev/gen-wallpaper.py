#!/usr/bin/env python3
"""Make the profile's wallpaper: soft Mocha light over its darkest base.

    dev/gen-wallpaper.py                      → wallpapers/Catppuccin-Mocha/mocha.jpg (3840×2160)
    dev/gen-wallpaper.py out.png 1280 720     a small preview

Crust at the top, base low down, and three wide glows in Mocha's own colours:
mauve low on the left, blue high on the right, a little pink between them, with
a faint lavender band rising across. Dark enough that the top bar (crust) and
the dock sit on it without a hard edge. Fine grain keeps the gradients from
banding. Needs numpy and Pillow.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from palette import c  # noqa: E402

HERE = Path(__file__).resolve().parent.parent


def rgb(name):
    h = c(name)
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float64) / 255


def blob(x, y, cx, cy, rx, ry):
    return np.exp(-(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2))


def render(w: int, h: int, seed: int = 50) -> np.ndarray:
    aspect = w / h
    y, x = np.mgrid[0:h, 0:w].astype(np.float64)
    x, y = x / h, y / h                                       # 0..aspect across, 0..1 down
    img = rgb("crust") * (1 - y)[..., None] + rgb("base") * y[..., None]
    light = [
        (blob(x, y, 0.16 * aspect, 0.95, 0.60, 0.45), rgb("mauve"), 0.42),    # mauve, low left
        (blob(x, y, 0.88 * aspect, 0.10, 0.55, 0.38), rgb("blue"), 0.26),     # blue, high right
        (blob(x, y, 0.55 * aspect, 0.70, 0.45, 0.30), rgb("pink"), 0.14),     # pink, between
        (blob(x, y, 0.40 * aspect, 1.10, 0.80, 0.30), rgb("surface0"), 0.50),  # a floor under it all
    ]
    t = x / aspect
    curve = 0.80 - 0.46 * t + 0.08 * np.sin(t * np.pi * 1.4)
    band = np.exp(-((y - curve) / (0.03 + 0.05 * t)) ** 2) * np.exp(-((t - 0.40) / 0.45) ** 2)
    light.append((band, rgb("lavender"), 0.20))
    for mask, colour, strength in light:
        a = (mask * strength)[..., None]
        img = img * (1 - a) + colour * a                       # over
    img *= (0.86 + 0.14 * blob(x, y, 0.5 * aspect, 0.55, 0.9 * aspect, 0.9))[..., None]   # vignette
    grain = np.random.default_rng(seed).normal(0, 1.1 / 255, (h, w, 1))
    return np.clip(img + grain, 0, 1)


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "wallpapers/Catppuccin-Mocha/mocha.jpg"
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
