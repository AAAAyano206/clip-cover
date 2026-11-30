import pytest

tk = pytest.importorskip("tkinter")


def test_app_builds():
    from clip_cover.gui import ClipCoverApp

    try:
        app = ClipCoverApp()
    except tk.TclError:
        pytest.skip("当前环境没有图形显示")
    try:
        app.withdraw()
        assert "选帧封面" in app.title()
        assert str(app.generate_btn["state"]) == "disabled"
        assert str(app.play_btn["state"]) == "disabled"
        assert str(app.cover_btn["state"]) == "disabled"
        assert app.time_var.get() == "00:00.0 / 00:00.0"
        assert app.timeline.winfo_exists()
        assert app.info_var.get()
        assert app.log_text.get("1.0", "end").strip()
    finally:
        app.destroy()


def test_batch_mode(sample_video, tmp_path):
    from clip_cover.gui import ClipCoverApp

    try:
        app = ClipCoverApp()
    except tk.TclError:
        pytest.skip("当前环境没有图形显示")
    copy = tmp_path / "second.mp4"
    copy.write_bytes(sample_video.read_bytes())
    try:
        app.withdraw()
        app._load_batch([sample_video, copy])
        assert "批量模式" in app.video_var.get()
        assert str(app.generate_btn["state"]) == "normal"
        assert len(app._batch) == 2
        assert "各视频起始时间" in app.cover_label.cget("text")
    finally:
        app.destroy()
