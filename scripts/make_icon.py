#!/usr/bin/env python3
"""生成 LLM Wiki 蜡烛美学图标：暖白 squircle + 克制琥珀烛光。"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
S = 8
SIZE = 256
HS = SIZE * S
CREAM = "#FBF7F1"
LINE = "#E8DFD3"
INK = "#2D2926"
AMBER = "#C8793E"
WICK = "#6B5B4B"


def squircle_mask(size: int, inset: int, power: float = 4.2) -> Image.Image:
    half = size / 2
    r = half - inset
    img = Image.new("L", (size, size), 0)
    px = img.load()
    for y in range(size):
        yy = abs((y + 0.5 - half) / r)
        for x in range(size):
            xx = abs((x + 0.5 - half) / r)
            if xx ** power + yy ** power <= 1:
                px[x, y] = 255
    return img


def main() -> None:
    hi = Image.new("RGBA", (HS, HS), (0, 0, 0, 0))
    outer = squircle_mask(HS, 0)
    inner = squircle_mask(HS, int(1.6 * S))

    bg = Image.new("RGBA", (HS, HS), LINE + "00")
    bg.paste(Image.new("RGBA", (HS, HS), LINE), (0, 0), outer)
    bg.paste(Image.new("RGBA", (HS, HS), CREAM), (0, 0), inner)
    hi.alpha_composite(bg)

    d = ImageDraw.Draw(hi)
    u = S

    d.rounded_rectangle((101 * u, 116 * u, 155 * u, 196 * u), radius=12 * u, fill=INK)
    d.rounded_rectangle((106 * u, 121 * u, 150 * u, 191 * u), radius=9 * u, fill="#3A342F")
    d.line((128 * u, 116 * u, 128 * u, 104 * u), fill=WICK, width=3 * u)

    flame = [
        (128 * u, 52 * u),
        (146 * u, 88 * u),
        (143 * u, 103 * u),
        (128 * u, 114 * u),
        (113 * u, 103 * u),
        (110 * u, 88 * u),
    ]
    d.polygon(flame, fill=AMBER)
    d.ellipse((121 * u, 89 * u, 135 * u, 109 * u), fill="#F4E6D2")

    icon = hi.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    icon.save(ROOT / "wiki-icon.png")

    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    icon.save(ROOT / "wiki.ico", sizes=ico_sizes)
    print("icon ok")


if __name__ == "__main__":
    main()
