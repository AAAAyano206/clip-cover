from pathlib import Path

import pytest

from clip_cover.core import (
    COVER_16X9,
    COVER_9X16,
    ClipCoverError,
    default_output_paths,
    extract_cover,
    extract_gif_frame,
    find_ffmpeg,
    format_time,
    generate,
    make_gif,
    parse_probe_output,
    parse_size,
    probe,
    read_gif_info,
)


def png_size(path) -> tuple:
    """读 PNG 的 IHDR 拿宽高（不依赖 Pillow）。"""
    data = Path(path).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def test_find_ffmpeg():
    assert Path(find_ffmpeg()).is_file()


def test_probe(sample_video):
    info = probe(sample_video)
    assert info.duration == pytest.approx(3.0, abs=0.2)
    assert (info.width, info.height) == (320, 240)
    assert info.fps == pytest.approx(24, abs=0.5)
    assert info.codec == "h264"
    assert not info.has_audio
    assert "320×240" in info.summary()


def test_probe_missing_file(tmp_path):
    with pytest.raises(ClipCoverError, match="文件不存在"):
        probe(tmp_path / "nope.mp4")


def test_parse_probe_output():
    text = """
Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'demo.mp4':
  Duration: 00:01:23.45, start: 0.000000, bitrate: 1200 kb/s
    Stream #0:0(und): Video: h264 (High), yuv420p(tv, progressive), 1920x1080 [SAR 1:1 DAR 16:9], 29.97 fps, 30 tbr
    Stream #0:1(und): Audio: aac (LC), 48000 Hz, stereo, fltp, 128 kb/s
"""
    info = parse_probe_output(text)
    assert info.duration == pytest.approx(83.45)
    assert (info.width, info.height) == (1920, 1080)
    assert info.fps == pytest.approx(29.97)
    assert info.codec == "h264"
    assert info.has_audio


def test_parse_probe_output_without_video():
    with pytest.raises(ClipCoverError, match="没有可用的视频流"):
        parse_probe_output("Duration: 00:00:10.00, start: 0.0\n  Stream #0:0: Audio: aac\n")


def test_extract_cover(sample_video, tmp_path):
    result = extract_cover(sample_video, tmp_path / "cover.png")
    assert result.path.is_file()
    assert result.path.stat().st_size > 0
    assert (result.width, result.height) == (320, 240)


def test_parse_size():
    assert parse_size("1920x1080") == (1920, 1080)
    assert parse_size("1080×1920") == (1080, 1920)
    with pytest.raises(ClipCoverError, match="宽x高"):
        parse_size("1920")
    with pytest.raises(ClipCoverError, match="宽x高"):
        parse_size("abcxdef")
    with pytest.raises(ClipCoverError, match="16–8192"):
        parse_size("8x8")


def test_default_output_paths(tmp_path):
    cover16, cover9, gif = default_output_paths(tmp_path / "a.mp4", tmp_path)
    assert cover16.name == "a-cover-16x9.png"
    assert cover9.name == "a-cover-9x16.png"
    assert gif.name == "a-clip.gif"


def test_extract_cover_sizes(sample_video, tmp_path):
    result = extract_cover(sample_video, tmp_path / "h.png", size=COVER_16X9)
    assert (result.width, result.height) == COVER_16X9
    assert png_size(result.path) == COVER_16X9

    for fit in ("blur", "crop", "pad"):
        target = tmp_path / ("v-%s.png" % fit)
        result = extract_cover(sample_video, target, size=COVER_9X16, fit=fit)
        assert (result.width, result.height) == COVER_9X16
        assert png_size(result.path) == COVER_9X16


def test_extract_cover_at(sample_video, tmp_path):
    first = extract_cover(sample_video, tmp_path / "first.png")
    later = extract_cover(sample_video, tmp_path / "later.png", at=1.5)
    assert first.path.is_file() and later.path.is_file()
    assert first.path.read_bytes() != later.path.read_bytes()


def test_make_gif(sample_video, tmp_path):
    target = tmp_path / "clip.gif"
    result = make_gif(sample_video, target, start=0.5, duration=1.5, fps=12, width=200)
    assert target.is_file()
    assert (result.width, result.height) == (200, 150)
    assert result.duration == pytest.approx(1.5, abs=0.35)
    assert 15 <= result.frames <= 20
    assert result.size_bytes == target.stat().st_size
    width, height, duration, frames = read_gif_info(target)
    assert (width, height) == (200, 150)
    assert duration == pytest.approx(1.5, abs=0.35)
    assert 15 <= frames <= 20


def test_make_gif_colors(sample_video, tmp_path):
    target = tmp_path / "few-colors.gif"
    result = make_gif(sample_video, target, duration=0.5, fps=8, width=160, colors=4)
    assert result.frames >= 3
    assert target.stat().st_size > 0


def test_make_gif_bad_colors(sample_video, tmp_path):
    with pytest.raises(ClipCoverError, match="颜色数"):
        make_gif(sample_video, tmp_path / "x.gif", duration=0.5, width=160, colors=1)


def test_make_gif_non_looping(sample_video, tmp_path):
    target = tmp_path / "once.gif"
    make_gif(sample_video, target, duration=0.5, fps=8, width=160, loop=False)
    data = target.read_bytes()
    assert data[:6] == b"GIF89a"
    # NETSCAPE2.0 循环扩展只在循环时写入；不循环应该没有它。
    assert b"NETSCAPE2.0" not in data


def test_make_gif_short_video_clamps(sample_video, tmp_path):
    target = tmp_path / "short.gif"
    result = make_gif(sample_video, target, start=2.5, duration=5, fps=8, width=160)
    assert 0 < result.duration <= 1.0
    assert result.frames < 10


def test_make_gif_rejects_bad_params(sample_video, tmp_path):
    with pytest.raises(ClipCoverError, match="时长"):
        make_gif(sample_video, tmp_path / "x.gif", duration=0)
    with pytest.raises(ClipCoverError, match="帧率"):
        make_gif(sample_video, tmp_path / "x.gif", fps=0)
    with pytest.raises(ClipCoverError, match="宽度"):
        make_gif(sample_video, tmp_path / "x.gif", width=1)


def test_generate(sample_video, tmp_path):
    result = generate(
        sample_video, outdir=tmp_path, start=1, duration=1, fps=10, width=160
    )
    assert result.cover is not None and result.cover.path.is_file()
    assert result.cover.path.name == "sample-cover-16x9.png"
    assert result.cover.variant == "16x9"
    assert result.cover_9x16 is not None and result.cover_9x16.path.is_file()
    assert result.cover_9x16.path.name == "sample-cover-9x16.png"
    assert result.cover_9x16.variant == "9x16"
    assert result.gif is not None and result.gif.path.is_file()
    assert result.gif.path.name == "sample-clip.gif"
    assert result.gif.fps == 10
    assert (result.gif.width, result.gif.height) == (160, 120)


def test_generate_custom_cover_sizes(sample_video, tmp_path):
    result = generate(
        sample_video,
        outdir=tmp_path,
        duration=1,
        width=160,
        cover_16x9=(640, 360),
        cover_9x16=(360, 640),
        vertical_fit="pad",
    )
    assert (result.cover.width, result.cover.height) == (640, 360)
    assert (result.cover_9x16.width, result.cover_9x16.height) == (360, 640)
    assert any("封面 16:9" in m for m in result.messages)
    assert any("封面 9:16" in m for m in result.messages)


def test_generate_cover_at(sample_video, tmp_path):
    result = generate(
        sample_video, outdir=tmp_path, duration=1, width=160, cover_at=1.0
    )
    assert result.cover is not None and result.cover.path.is_file()
    assert any("提取封面帧（00:01.0）" in m for m in result.messages)


def test_generate_requires_output(sample_video):
    with pytest.raises(ClipCoverError, match="至少要生成一个"):
        generate(sample_video, with_cover=False, with_gif=False)


def test_extract_gif_frame(sample_video, tmp_path):
    gif = tmp_path / "clip.gif"
    make_gif(sample_video, gif, duration=0.5, fps=8, width=160)
    frame = extract_gif_frame(gif, tmp_path / "frame.png")
    assert frame.width == 160 and frame.height == 120
    assert frame.path.is_file()


def test_format_time():
    assert format_time(5) == "00:05.0"
    assert format_time(65.25) == "01:05.2"
    assert format_time(3661) == "1:01:01.0"
    assert format_time(-3) == "00:00.0"
