"""命令行入口。

不带参数运行相当于打开图形界面：``clip-cover`` 或 ``clip-cover gui``。
带输入文件则走 CLI 批量生成。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .core import (
    COVER_16X9,
    COVER_9X16,
    DEFAULT_DURATION,
    DEFAULT_FPS,
    DEFAULT_WIDTH,
    VERTICAL_FITS,
    ClipCoverError,
    find_ffmpeg,
    generate,
    parse_size,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clip-cover",
        description="从 MP4 选帧做封面、截片段转 GIF。",
    )
    parser.add_argument(
        "inputs",
        nargs="*",
        metavar="input",
        help="输入视频文件，可给多个（不填则打开图形界面）",
    )
    parser.add_argument(
        "-o", "--outdir", help="输出目录（默认与输入视频相同）"
    )
    parser.add_argument("--start", type=float, default=0.0, help="GIF 起始秒数（默认 0）")
    parser.add_argument(
        "--duration",
        type=float,
        default=DEFAULT_DURATION,
        help="GIF 截取时长秒数（默认 5）",
    )
    parser.add_argument("--fps", type=int, default=DEFAULT_FPS, help="GIF 帧率（默认 15）")
    parser.add_argument(
        "--width", type=int, default=DEFAULT_WIDTH, help="GIF 宽度像素（默认 480）"
    )
    parser.add_argument(
        "--colors",
        type=int,
        default=256,
        help="GIF 调色板最大颜色数（2–256，默认 256）",
    )
    parser.add_argument("--no-loop", action="store_true", help="GIF 只播放一次")
    parser.add_argument(
        "--cover-at",
        type=float,
        default=0.0,
        help="封面帧时间秒数（默认 0，即第一帧）",
    )
    parser.add_argument(
        "--cover-16x9",
        type=parse_size,
        default=COVER_16X9,
        metavar="宽x高",
        help="16:9 封面尺寸（默认 1920x1080）",
    )
    parser.add_argument(
        "--cover-9x16",
        type=parse_size,
        default=COVER_9X16,
        metavar="宽x高",
        help="9:16 封面尺寸（默认 1080x1920）",
    )
    parser.add_argument(
        "--vertical-fit",
        choices=VERTICAL_FITS,
        default="blur",
        help="竖版封面填充方式：blur 模糊背景（默认）、crop 居中裁剪、pad 留黑边",
    )
    parser.add_argument("--cover-only", action="store_true", help="只生成封面")
    parser.add_argument("--gif-only", action="store_true", help="只生成 GIF")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    parser.add_argument(
        "--check", action="store_true", help="检查 ffmpeg 环境后退出"
    )
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    return parser


def run(args: argparse.Namespace) -> int:
    if args.cover_only and args.gif_only:
        print("错误：--cover-only 和 --gif-only 不能同时使用。", file=sys.stderr)
        return 2
    if args.check:
        path = find_ffmpeg()
        print("ffmpeg: %s" % path)
        return 0

    results = []
    for path in args.inputs:
        try:
            results.append(
                generate(
                    path,
                    outdir=args.outdir,
                    start=args.start,
                    duration=args.duration,
                    fps=args.fps,
                    width=args.width,
                    colors=args.colors,
                    loop=not args.no_loop,
                    with_cover=not args.gif_only,
                    with_gif=not args.cover_only,
                    cover_at=args.cover_at,
                    cover_16x9=args.cover_16x9,
                    cover_9x16=args.cover_9x16,
                    vertical_fit=args.vertical_fit,
                    on_progress=lambda message: print("· " + message, file=sys.stderr),
                )
            )
        except ClipCoverError as exc:
            print("错误：%s" % exc, file=sys.stderr)
            return 1

    if args.json:
        payload = [_result_payload(result) for result in results]
        if len(payload) == 1:
            payload = payload[0]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    for result in results:
        if result.cover:
            print(
                "封面 16:9  %s  (%d×%d)"
                % (result.cover.path, result.cover.width, result.cover.height)
            )
        if result.cover_9x16:
            print(
                "封面 9:16  %s  (%d×%d)"
                % (
                    result.cover_9x16.path,
                    result.cover_9x16.width,
                    result.cover_9x16.height,
                )
            )
        if result.gif:
            print(
                "GIF   %s  (%.1fs · %d×%d · %d 帧 · %s)"
                % (
                    result.gif.path,
                    result.gif.duration,
                    result.gif.width,
                    result.gif.height,
                    result.gif.frames,
                    _human_size(result.gif.size_bytes),
                )
            )
    return 0


def _result_payload(result) -> dict:
    payload = {"input": str(result.input), "cover": None, "cover_9x16": None, "gif": None}
    if result.cover:
        payload["cover"] = {
            "path": str(result.cover.path),
            "width": result.cover.width,
            "height": result.cover.height,
            "variant": "16x9",
        }
    if result.cover_9x16:
        payload["cover_9x16"] = {
            "path": str(result.cover_9x16.path),
            "width": result.cover_9x16.width,
            "height": result.cover_9x16.height,
            "variant": "9x16",
        }
    if result.gif:
        payload["gif"] = {
            "path": str(result.gif.path),
            "width": result.gif.width,
            "height": result.gif.height,
            "duration": round(result.gif.duration, 2),
            "fps": result.gif.fps,
            "frames": result.gif.frames,
            "bytes": result.gif.size_bytes,
        }
    return payload


def _human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%.0f %s" if unit == "B" else "%.1f %s") % (value, unit)
        value /= 1024
    return "%.1f GB" % value


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] == "gui":
        from .gui import main as gui_main

        return gui_main(argv[1:] if argv else [])
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.check:
        return run(args)
    if not args.inputs:
        parser.print_help()
        return 2
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
