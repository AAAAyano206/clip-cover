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
        assert "首帧封面" in app.title()
        assert str(app.generate_btn["state"]) == "disabled"
        assert app.info_var.get()
        assert app.log.get("1.0", "end").strip()
    finally:
        app.destroy()
