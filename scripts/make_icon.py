#!/usr/bin/env python3
"""生成 Windows exe 图标（Pillow，仅开发时运行）。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SIZE = 256

TOP = (138, 126, 250)
BOTTOM = (88, 86, 214)


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def main() -> int:
    gradient = Image.new("RGB", (SIZE, SIZE))
    draw = ImageDraw.Draw(gradient)
    for y in range(SIZE):
        ratio = y / (SIZE - 1)
        color = tuple(
            int(TOP[i] + (BOTTOM[i] - TOP[i]) * ratio) for i in range(3)
        )
        draw.line([(0, y), (SIZE, y)], fill=color)

    icon = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    icon.paste(gradient, (0, 0), rounded_mask(SIZE, 58))
    draw = ImageDraw.Draw(icon)

    # 白色播放三角
    draw.polygon([(102, 82), (102, 174), (178, 128)], fill=(255, 255, 255, 255))

    # 底部胶片孔，暗示 GIF
    for x in (84, 108, 132, 156, 180):
        draw.rounded_rectangle((x, 196, x + 12, 210), radius=4, fill=(255, 255, 255, 170))

    out = ROOT / "packaging" / "icon.ico"
    out.parent.mkdir(parents=True, exist_ok=True)
    icon.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("icon:", out, out.stat().st_size)

    icns = ROOT / "packaging" / "icon.icns"
    icon.save(icns, format="ICNS")
    print("icns:", icns, icns.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
