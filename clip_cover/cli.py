"""命令行入口。

骨架只做三件事：解析参数、给 --version、跑 run()。把 run() 换成真正要做的事。
"""

from __future__ import annotations

import argparse

from . import __version__


def run(args: argparse.Namespace) -> int:
    print("clip-cover %s 就绪" % __version__)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="clip-cover", description="从 MP4 截取首帧封面与指定片段 GIF 的可视化小工具")
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return run(args)
