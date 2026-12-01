"""核心逻辑：定位 ffmpeg、读取视频信息、提取封面帧、截取 GIF。

只依赖标准库和 imageio-ffmpeg 自带的 ffmpeg 二进制，不要求用户
单独安装 ffmpeg。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, List, Optional

ProgressCallback = Callable[[str], None]

DEFAULT_DURATION = 5.0
DEFAULT_FPS = 15
DEFAULT_WIDTH = 480
GIF_MAX_COLORS = 256
# 封面比例：短视频平台常用的横版与竖版
COVER_16X9 = (1920, 1080)
COVER_9X16 = (1080, 1920)
VERTICAL_FITS = ("blur", "crop", "pad")
VERTICAL_FIT_LABELS = {
    "blur": "模糊背景",
    "crop": "居中裁剪",
    "pad": "留黑边",
}


class ClipCoverError(RuntimeError):
    """工具内部可预期的错误，消息可以直接展示给用户。"""


@dataclass
class VideoInfo:
    path: Path
    duration: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    codec: str = ""
    has_audio: bool = False

    @property
    def duration_text(self) -> str:
        return format_time(self.duration)

    def summary(self) -> str:
        parts = [self.duration_text]
        if self.width and self.height:
            parts.append("%d×%d" % (self.width, self.height))
        if self.fps:
            parts.append(("%.2f" % self.fps).rstrip("0").rstrip(".") + " fps")
        if self.codec:
            parts.append(self.codec)
        return " · ".join(parts)


@dataclass
class CoverResult:
    path: Path
    width: int = 0
    height: int = 0
    variant: str = ""


@dataclass
class GifResult:
    path: Path
    width: int = 0
    height: int = 0
    duration: float = 0.0
    fps: int = 0
    frames: int = 0
    size_bytes: int = 0


@dataclass
class GenerateResult:
    input: Path
    cover: Optional[CoverResult] = None
    cover_9x16: Optional[CoverResult] = None
    gif: Optional[GifResult] = None
    messages: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# ffmpeg 定位
# ---------------------------------------------------------------------------

def _ffmpeg_candidates() -> Iterable[str]:
    env = os.environ.get("CLIP_COVER_FFMPEG")
    if env:
        yield env

    frozen_root = getattr(sys, "_MEIPASS", None)
    if frozen_root:
        binaries = Path(frozen_root) / "imageio_ffmpeg" / "binaries"
        if binaries.is_dir():
            for candidate in sorted(binaries.iterdir()):
                if candidate.is_file() and candidate.name.startswith("ffmpeg"):
                    yield str(candidate)

    try:
        import imageio_ffmpeg  # type: ignore

        yield imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass

    found = shutil.which("ffmpeg")
    if found:
        yield found


def find_ffmpeg() -> str:
    """返回可用的 ffmpeg 可执行文件路径。

    查找顺序：CLIP_COVER_FFMPEG 环境变量 → 打包资源 → imageio-ffmpeg
    自带二进制 → 系统 PATH。
    """
    for candidate in _ffmpeg_candidates():
        if candidate and Path(candidate).is_file():
            # 确认它真的能跑，避免拿到损坏的半截二进制。
            try:
                subprocess.run(
                    [candidate, "-version"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                    check=True,
                )
            except (OSError, subprocess.SubprocessError):
                continue
            return candidate
    raise ClipCoverError(
        "找不到可用的 ffmpeg。请安装 imageio-ffmpeg（pip install imageio-ffmpeg），"
        "或把 ffmpeg 放进 PATH，或设置环境变量 CLIP_COVER_FFMPEG 指向它。"
    )


def _run_ffmpeg(args: List[str], timeout: int = 900) -> subprocess.CompletedProcess:
    ffmpeg = find_ffmpeg()
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"] + args
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise ClipCoverError("ffmpeg 处理超时（超过 %d 秒）。" % timeout)
    except OSError as exc:
        raise ClipCoverError("无法启动 ffmpeg：%s" % exc)
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        tail = "\n".join(detail.splitlines()[-6:]) or "（没有错误输出）"
        raise ClipCoverError("ffmpeg 处理失败：\n%s" % tail)
    return proc


# ---------------------------------------------------------------------------
# 读取视频信息
# ---------------------------------------------------------------------------

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VIDEO_STREAM_RE = re.compile(r"Stream #\d+:\d+.*?: Video:\s*([A-Za-z0-9_\-]+)")
_SIZE_RE = re.compile(r",\s*(\d{2,5})x(\d{2,5})[\s,[]")
_FPS_RE = re.compile(r"(\d+(?:\.\d+)?)\s+fps")
_AUDIO_RE = re.compile(r"Stream #\d+:\d+.*?: Audio:")


def probe(path: os.PathLike | str) -> VideoInfo:
    """用 ffmpeg -i 解析视频时长、分辨率、帧率和编码。"""
    media = Path(path).expanduser()
    if not media.is_file():
        raise ClipCoverError("文件不存在：%s" % media)

    ffmpeg = find_ffmpeg()
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", str(media)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        raise ClipCoverError("读取视频信息超时：%s" % media.name)
    except OSError as exc:
        raise ClipCoverError("无法启动 ffmpeg：%s" % exc)

    text = proc.stderr.decode("utf-8", "replace")
    info = parse_probe_output(text)
    info.path = media
    return info


def parse_probe_output(text: str) -> VideoInfo:
    """从 ffmpeg 的 stderr 文本里解析视频元数据（便于单测）。"""
    info = VideoInfo(path=Path(""))
    match = _DURATION_RE.search(text)
    if match:
        hours, minutes, seconds = match.groups()
        info.duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    video_line = ""
    for line in text.splitlines():
        if "Stream #" in line and ": Video:" in line:
            video_line = line
            break
    if not video_line:
        raise ClipCoverError("这个文件里没有可用的视频流，可能不是视频文件。")

    codec = _VIDEO_STREAM_RE.search(video_line)
    if codec:
        info.codec = codec.group(1).lower()

    size = _SIZE_RE.search(video_line)
    if size:
        info.width, info.height = int(size.group(1)), int(size.group(2))

    fps = _FPS_RE.search(video_line)
    if fps:
        info.fps = float(fps.group(1))

    info.has_audio = bool(_AUDIO_RE.search(text))
    return info


def format_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours >= 1:
        return "%d:%02d:%04.1f" % (int(hours), int(minutes), secs)
    return "%02d:%04.1f" % (int(minutes), secs)


# ---------------------------------------------------------------------------
# 生成
# ---------------------------------------------------------------------------

def default_output_paths(
    source: os.PathLike | str, outdir: Optional[os.PathLike | str] = None
) -> tuple:
    """返回 (16:9 封面路径, 9:16 封面路径, GIF 路径)。默认输出到源文件旁边。"""
    source = Path(source)
    folder = Path(outdir).expanduser() if outdir else source.parent
    stem = source.stem
    return (
        folder / (stem + "-cover-16x9.png"),
        folder / (stem + "-cover-9x16.png"),
        folder / (stem + "-clip.gif"),
    )


def parse_size(text: str) -> tuple:
    """把 "1920x1080" / "1920×1080" 解析成 (宽, 高)。"""
    text = str(text or "").strip()
    parts = re.split(r"[xX×*]", text)
    if len(parts) != 2:
        raise ClipCoverError("尺寸格式应为「宽x高」，例如 1920x1080。")
    try:
        width, height = int(parts[0]), int(parts[1])
    except ValueError:
        raise ClipCoverError("尺寸格式应为「宽x高」，例如 1920x1080。") from None
    if not (16 <= width <= 8192 and 16 <= height <= 8192):
        raise ClipCoverError("封面尺寸需要在 16–8192 像素之间。")
    return width, height


def _cover_filter(size: tuple, fit: str = "crop") -> str:
    """把画面缩放/填充到目标尺寸的 ffmpeg 滤镜。"""
    width, height = size
    if fit == "pad":
        return "scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black" % (
            width,
            height,
            width,
            height,
        )
    if fit == "blur":
        return (
            "split[bg][fg];"
            "[bg]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,boxblur=24:2[blurred];"
            "[fg]scale=%d:%d:force_original_aspect_ratio=decrease[front];"
            "[blurred][front]overlay=(W-w)/2:(H-h)/2"
        ) % (width, height, width, height, width, height)
    return "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d" % (
        width,
        height,
        width,
        height,
    )


def _validate(start: float, duration: float, fps: int, width: int, colors: int = GIF_MAX_COLORS) -> None:
    if duration <= 0:
        raise ClipCoverError("截取时长必须大于 0 秒。")
    if start < 0:
        raise ClipCoverError("起始时间不能是负数。")
    if not (1 <= fps <= 60):
        raise ClipCoverError("帧率需要在 1–60 之间。")
    if not (16 <= width <= 3840):
        raise ClipCoverError("宽度需要在 16–3840 像素之间。")
    if not (2 <= colors <= GIF_MAX_COLORS):
        raise ClipCoverError("颜色数需要在 2–256 之间。")


def extract_cover(
    source: os.PathLike | str,
    destination: os.PathLike | str,
    at: float = 0.0,
    size: Optional[tuple] = None,
    fit: str = "crop",
    on_progress: Optional[ProgressCallback] = None,
) -> CoverResult:
    """把视频指定时间点的画面保存成 PNG 封面。

    size 为 None 时按原始分辨率输出；给了 (宽, 高) 就缩放/填充到该尺寸。
    fit 控制画面怎么适配目标比例：crop 居中裁剪、blur 模糊背景、pad 留黑边。
    """
    source = Path(source)
    target = Path(destination)
    if not source.is_file():
        raise ClipCoverError("文件不存在：%s" % source)
    info = probe(source)
    at = max(0.0, float(at))
    if info.duration > 0:
        if at > info.duration:
            raise ClipCoverError(
                "封面帧时间 %s 超出视频时长 %s，请重新指定。"
                % (format_time(at), format_time(info.duration))
            )
        at = min(at, max(0.0, info.duration - 0.05))
    target.parent.mkdir(parents=True, exist_ok=True)
    if on_progress:
        on_progress("正在提取封面帧（%s）…" % format_time(at))

    args = ["-i", str(source), "-ss", "%.3f" % at, "-map", "0:v:0", "-frames:v", "1"]
    if size:
        if fit not in VERTICAL_FITS:
            raise ClipCoverError("封面填充方式只能是 %s。" % "、".join(VERTICAL_FITS))
        args += ["-vf", _cover_filter(size, fit)]
    args += ["-f", "image2", str(target)]

    _run_ffmpeg(args)
    if not target.is_file() or target.stat().st_size == 0:
        raise ClipCoverError("封面帧提取失败，没有生成封面文件。")

    if size:
        width, height = size
    else:
        width, height = info.width, info.height
    return CoverResult(path=target, width=width, height=height)


def _build_gif_filter(fps: int, width: int, colors: int = GIF_MAX_COLORS) -> str:
    stages = ["fps=%d" % fps]
    if width:
        stages.append("scale=%d:-1:flags=lanczos" % width)
    stages.append(
        "split[s0][s1];[s0]palettegen=max_colors=%d:stats_mode=diff[p];"
        "[s1][p]paletteuse=dither=sierra2_4a" % colors
    )
    return ",".join(stages)


def make_gif(
    source: os.PathLike | str,
    destination: os.PathLike | str,
    start: float = 0.0,
    duration: float = DEFAULT_DURATION,
    fps: int = DEFAULT_FPS,
    width: int = DEFAULT_WIDTH,
    colors: int = GIF_MAX_COLORS,
    loop: bool = True,
    on_progress: Optional[ProgressCallback] = None,
) -> GifResult:
    """从 start 秒开始截取 duration 秒，编码成高质量 GIF。"""
    source = Path(source)
    target = Path(destination)
    if not source.is_file():
        raise ClipCoverError("文件不存在：%s" % source)
    _validate(start, duration, fps, width, colors)

    target.parent.mkdir(parents=True, exist_ok=True)
    if on_progress:
        on_progress("正在编码 GIF…")

    args = [
        "-ss",
        "%.3f" % start,
        "-t",
        "%.3f" % duration,
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-vf",
        _build_gif_filter(fps, width, colors),
        "-loop",
        "0" if loop else "-1",
        str(target),
    ]
    _run_ffmpeg(args)

    if not target.is_file() or target.stat().st_size == 0:
        raise ClipCoverError("GIF 生成失败，没有生成文件。")

    gif_width, gif_height, gif_duration, gif_frames = read_gif_info(target)
    return GifResult(
        path=target,
        width=gif_width,
        height=gif_height,
        duration=gif_duration,
        fps=fps,
        frames=gif_frames,
        size_bytes=target.stat().st_size,
    )


def extract_gif_frame(
    gif_path: os.PathLike | str,
    destination: os.PathLike | str,
) -> CoverResult:
    """从生成好的 GIF 里抽一帧 PNG，供界面预览。"""
    gif = Path(gif_path)
    target = Path(destination)
    if not gif.is_file():
        raise ClipCoverError("GIF 不存在：%s" % gif)
    target.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(["-i", str(gif), "-frames:v", "1", "-f", "image2", str(target)])
    width, height, _duration, _frames = read_gif_info(gif)
    return CoverResult(path=target, width=width, height=height)


def generate(
    source: os.PathLike | str,
    outdir: Optional[os.PathLike | str] = None,
    start: float = 0.0,
    duration: float = DEFAULT_DURATION,
    fps: int = DEFAULT_FPS,
    width: int = DEFAULT_WIDTH,
    colors: int = GIF_MAX_COLORS,
    loop: bool = True,
    with_cover: bool = True,
    with_gif: bool = True,
    cover_at: float = 0.0,
    cover_16x9: tuple = COVER_16X9,
    cover_9x16: tuple = COVER_9X16,
    vertical_fit: str = "blur",
    on_progress: Optional[ProgressCallback] = None,
) -> GenerateResult:
    """一次完成横版 + 竖版封面和 GIF，返回所有产物路径。"""
    if not with_cover and not with_gif:
        raise ClipCoverError("封面和 GIF 至少要生成一个。")

    source = Path(source).expanduser()
    if not source.is_file():
        raise ClipCoverError("文件不存在：%s" % source)
    _validate(start, duration, fps, width, colors)

    if vertical_fit not in VERTICAL_FITS:
        raise ClipCoverError("竖版填充方式只能是 %s。" % "、".join(VERTICAL_FITS))

    outdir_path = Path(outdir).expanduser() if outdir else source.parent
    outdir_path.mkdir(parents=True, exist_ok=True)
    cover_path, cover9_path, gif_path = default_output_paths(source, outdir_path)

    result = GenerateResult(input=source)
    if with_cover:
        result.messages.append("提取封面帧（%s）" % format_time(cover_at))
        result.cover = extract_cover(
            source,
            cover_path,
            at=cover_at,
            size=cover_16x9,
            fit="crop",
            on_progress=on_progress,
        )
        result.cover.variant = "16x9"
        result.messages.append("封面 16:9：%s" % result.cover.path.name)
        result.cover_9x16 = extract_cover(
            source,
            cover9_path,
            at=cover_at,
            size=cover_9x16,
            fit=vertical_fit,
            on_progress=on_progress,
        )
        result.cover_9x16.variant = "9x16"
        result.messages.append("封面 9:16：%s" % result.cover_9x16.path.name)

    if with_gif:
        result.messages.append("截取 %.1f 秒生成 GIF" % duration)
        result.gif = make_gif(
            source,
            gif_path,
            start=start,
            duration=duration,
            fps=fps,
            width=width,
            colors=colors,
            loop=loop,
            on_progress=on_progress,
        )
        result.messages.append("GIF：%s" % result.gif.path.name)

    return result


# ---------------------------------------------------------------------------
# GIF 元数据解析（不依赖 ffprobe / Pillow）
# ---------------------------------------------------------------------------

def read_gif_info(path: os.PathLike | str) -> tuple:
    """读取 GIF 的宽、高、总时长（秒）和帧数。

    手写解析 GIF 结构，避免为了一个预览功能引入 Pillow / ffprobe。
    返回 (width, height, duration, frames)。
    """
    data = Path(path).read_bytes()
    if len(data) < 13 or data[:6] not in (b"GIF89a", b"GIF87a"):
        raise ClipCoverError("不是有效的 GIF 文件：%s" % Path(path).name)
    width = int.from_bytes(data[6:8], "little")
    height = int.from_bytes(data[8:10], "little")
    pos = 13
    flags = data[10]
    if flags & 0x80:  # 全局调色板
        pos += 3 * (2 ** ((flags & 0x07) + 1))

    frames = 0
    delay_cs = 0
    while pos < len(data):
        marker = data[pos]
        if marker == 0x3B:  # trailer
            break
        if marker == 0x21:  # extension
            if pos + 2 >= len(data):
                break
            label = data[pos + 1]
            pos += 2
            if label == 0xF9 and pos + 5 < len(data):
                delay_cs += int.from_bytes(data[pos + 2 : pos + 4], "little")
            pos = _skip_sub_blocks(data, pos)
        elif marker == 0x2C:  # image descriptor
            frames += 1
            if pos + 10 > len(data):
                break
            local_flags = data[pos + 9]
            pos += 10
            if local_flags & 0x80:
                pos += 3 * (2 ** ((local_flags & 0x07) + 1))
            pos += 1  # LZW minimum code size
            pos = _skip_sub_blocks(data, pos)
        else:
            break

    return width, height, delay_cs / 100.0, frames


def _skip_sub_blocks(data: bytes, pos: int) -> int:
    while pos < len(data):
        size = data[pos]
        pos += 1
        if size == 0:
            break
        pos += size
    return pos
