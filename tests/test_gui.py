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
