#!/usr/bin/env python3
"""生成 README 用的演示素材（demo.mp4 → 封面 / GIF / GUI 截图）。

这个脚本只在开发机上用，需要 numpy 和 Pillow，不属于运行时依赖。
用法：.venv/bin/python scripts/make_demo.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from clip_cover.core import find_ffmpeg

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
TMP = Path("/tmp/clip-cover-demo")
W, H, FPS, DUR = 1280, 720, 30, 10
FONT_REGULAR = "/System/Library/Fonts/Supplemental/Arial.ttf"
FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"

BACKGROUND_TOP = (26, 29, 51)
BACKGROUND_BOTTOM = (13, 15, 26)
BLOBS = [
    ((124, 108, 240), 430.0, 0.42, 0.0, 0.62),
    ((240, 166, 192), 360.0, 0.55, 2.1, 0.48),
    ((108, 208, 240), 330.0, 0.38, 4.2, 0.42),
]


def render_demo_video(path: Path) -> None:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    mix = (xx / W) * 0.5 + (yy / H) * 0.5
    base = np.stack(
        [
            np.full((H, W), BACKGROUND_TOP[0], np.float32) * (1 - mix)
            + BACKGROUND_BOTTOM[0] * mix,
            np.full((H, W), BACKGROUND_TOP[1], np.float32) * (1 - mix)
            + BACKGROUND_BOTTOM[1] * mix,
            np.full((H, W), BACKGROUND_TOP[2], np.float32) * (1 - mix)
            + BACKGROUND_BOTTOM[2] * mix,
        ],
        axis=-1,
    )
    dist_x = (xx - W / 2) ** 2
    dist_y = (yy - H / 2) ** 2
    vignette = 1.0 - 0.55 * ((dist_x + dist_y) / (W * W / 4 + H * H / 4)) ** 1.2
    vignette = np.clip(vignette, 0.25, 1.0)[..., None]

    title_font = ImageFont.truetype(FONT_BOLD, 76)
    subtitle_font = ImageFont.truetype(FONT_REGULAR, 26)
    hint_font = ImageFont.truetype(FONT_REGULAR, 18)

    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "%dx%d" % (W, H),
        "-r",
        str(FPS),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "19",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    total = FPS * DUR
    for index in range(total):
        t = index / FPS
        frame = base.copy()
        for color, radius, speed, phase, strength in BLOBS:
            cx = W * (0.5 + 0.28 * np.cos(2 * np.pi * (speed * t / DUR + phase)))
            cy = H * (0.5 + 0.30 * np.sin(2 * np.pi * (speed * t / DUR + phase * 1.3)))
            weight = strength * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * radius**2))
            frame = frame * (1 - weight[..., None]) + np.array(color, np.float32) * weight[..., None]
        frame = np.clip(frame * vignette, 0, 255).astype(np.uint8)
        image = Image.fromarray(frame, "RGB")
        draw = ImageDraw.Draw(image, "RGBA")
        draw.rounded_rectangle(
            (W // 2 - 330, 232, W // 2 + 330, 470),
            radius=28,
            fill=(10, 12, 22, 92),
            outline=(255, 255, 255, 26),
            width=1,
        )
        draw.text((W // 2, 318), "Clip Cover", font=title_font, fill=(255, 255, 255), anchor="mm")
        draw.text(
            (W // 2, 392),
            "MP4  →  FIRST FRAME + GIF",
            font=subtitle_font,
            fill=(205, 208, 232),
            anchor="mm",
        )
        draw.text(
            (W // 2, 432),
            "one click · cover thumbnail · 5 second loop",
            font=hint_font,
            fill=(150, 156, 186),
            anchor="mm",
        )
        proc.stdin.write(image.tobytes())
    proc.stdin.close()
    code = proc.wait()
    if code != 0:
        raise SystemExit("ffmpeg 编码失败：%d" % code)
    print("demo video:", path, path.stat().st_size)


def main() -> int:
    DOCS.mkdir(exist_ok=True)
    video = TMP / "demo.mp4"
    render_demo_video(video)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "clip_cover.cli",
            str(video),
            "-o",
            str(DOCS),
            "--cover-only",
            "--cover-at",
            "0.5",
            "--cover-16x9",
            "1280x720",
            "--cover-9x16",
            "720x1280",
        ],
        check=True,
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "clip_cover.cli",
            str(video),
            "-o",
            str(DOCS),
            "--start",
            "0.5",
            "--duration",
            "4",
            "--fps",
            "15",
            "--width",
            "640",
            "--gif-only",
        ],
        check=True,
        cwd=ROOT,
    )
    (DOCS / "demo-clip.gif").replace(DOCS / "demo.gif")
    print("done:", sorted(p.name for p in DOCS.iterdir()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
