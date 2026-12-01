import json

import pytest

from clip_cover.cli import main


def test_version(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert "clip-cover" in capsys.readouterr().out


def test_generate_cli(sample_video, tmp_path, capsys):
    code = main(
        [
            str(sample_video),
            "-o",
            str(tmp_path),
            "--start",
            "0.5",
            "--duration",
            "1",
            "--fps",
            "8",
            "--width",
            "160",
        ]
    )
    assert code == 0
    output = capsys.readouterr().out
    assert "封面 16:9" in output
    assert "封面 9:16" in output
    assert "GIF" in output
    assert (tmp_path / "sample-cover-16x9.png").is_file()
    assert (tmp_path / "sample-clip.gif").is_file()


def test_generate_cli_json(sample_video, tmp_path, capsys):
    code = main(
        [
            str(sample_video),
            "-o",
            str(tmp_path),
            "--duration",
            "0.5",
            "--fps",
            "8",
            "--width",
            "160",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["cover"]["path"].endswith("sample-cover-16x9.png")
    assert payload["cover_9x16"]["path"].endswith("sample-cover-9x16.png")
    assert payload["cover"]["variant"] == "16x9"
    assert payload["gif"]["width"] == 160
    assert payload["gif"]["fps"] == 8
    assert payload["gif"]["duration"] == pytest.approx(0.5, abs=0.2)


def test_cover_only(sample_video, tmp_path):
    code = main(
        [
            str(sample_video),
            "-o",
            str(tmp_path),
            "--cover-only",
        ]
    )
    assert code == 0
    assert (tmp_path / "sample-cover-16x9.png").is_file()
    assert (tmp_path / "sample-cover-9x16.png").is_file()
    assert not (tmp_path / "sample-clip.gif").exists()


def test_cover_at(sample_video, tmp_path, capsys):
    code = main(
        [
            str(sample_video),
            "-o",
            str(tmp_path),
            "--cover-only",
            "--cover-at",
            "1.5",
        ]
    )
    assert code == 0
    assert (tmp_path / "sample-cover-16x9.png").is_file()
    assert "封面" in capsys.readouterr().out


def test_custom_cover_sizes(sample_video, tmp_path, capsys):
    code = main(
        [
            str(sample_video),
            "-o",
            str(tmp_path),
            "--cover-only",
            "--cover-16x9",
            "640x360",
            "--cover-9x16",
            "360x640",
            "--vertical-fit",
            "pad",
        ]
    )
    assert code == 0
    output = capsys.readouterr().out
    assert "640×360" in output
    assert "360×640" in output


def test_gif_only(sample_video, tmp_path):
    code = main(
        [
            str(sample_video),
            "-o",
            str(tmp_path),
            "--duration",
            "0.5",
            "--width",
            "160",
            "--gif-only",
        ]
    )
    assert code == 0
    assert not (tmp_path / "sample-cover-16x9.png").exists()
    assert not (tmp_path / "sample-cover-9x16.png").exists()
    assert (tmp_path / "sample-clip.gif").is_file()


def test_conflicting_flags(sample_video, capsys):
    code = main([str(sample_video), "--cover-only", "--gif-only"])
    assert code == 2
    assert "不能同时使用" in capsys.readouterr().err


def test_missing_file(tmp_path, capsys):
    code = main([str(tmp_path / "missing.mp4")])
    assert code == 1
    assert "文件不存在" in capsys.readouterr().err


def test_multiple_inputs(sample_video, tmp_path, capsys):
    code = main(
        [
            str(sample_video),
            str(sample_video),
            "-o",
            str(tmp_path),
            "--duration",
            "0.5",
            "--fps",
            "8",
            "--width",
            "160",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert isinstance(payload, list) and len(payload) == 2


def test_colors(sample_video, tmp_path):
    code = main(
        [
            str(sample_video),
            "-o",
            str(tmp_path),
            "--duration",
            "0.5",
            "--fps",
            "8",
            "--width",
            "160",
            "--colors",
            "8",
            "--gif-only",
        ]
    )
    assert code == 0
    assert (tmp_path / "sample-clip.gif").is_file()


def test_check(capsys):
    assert main(["--check"]) == 0
    assert "ffmpeg:" in capsys.readouterr().out
