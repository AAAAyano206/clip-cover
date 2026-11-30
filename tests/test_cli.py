import subprocess
import sys


def test_version():
    out = subprocess.run(
        [sys.executable, "-m", "clip_cover", "--version"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "clip-cover 0.1.0" in out.stdout


def test_runs():
    out = subprocess.run(
        [sys.executable, "-m", "clip_cover"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "就绪" in out.stdout
