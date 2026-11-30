"""图形界面（tkinter）。

界面只负责收集参数和展示结果，真正的活都交给 core。
所有 ffmpeg 调用都在后台线程跑，避免界面卡死。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk
from typing import List, Optional

from . import __version__
from .core import (
    DEFAULT_DURATION,
    DEFAULT_FPS,
    DEFAULT_WIDTH,
    ClipCoverError,
    CoverResult,
    GenerateResult,
    GifResult,
    VideoInfo,
    default_output_paths,
    extract_cover,
    extract_gif_frame,
    format_time,
    generate,
    probe,
)

BG = "#12141f"
CARD = "#1b1e2d"
CARD_ALT = "#232739"
BORDER = "#2e3348"
TEXT = "#e8eaf6"
MUTED = "#9aa1b9"
DIM = "#6c7390"
ACCENT = "#7c6cf0"
ACCENT_HOVER = "#8f81f5"
OK_GREEN = "#7ee2a8"
ERR_RED = "#ff9090"

PREVIEW_W = 300
PREVIEW_H = 180


def _pick_font(root: tk.Misc) -> str:
    families = set(tkfont.families(root))
    for name in (
        "PingFang SC",
        "Microsoft YaHei UI",
        "Microsoft YaHei",
        "Noto Sans CJK SC",
        "WenQuanYi Micro Hei",
        "Segoe UI",
        "Helvetica Neue",
        "Arial",
    ):
        if name in families:
            return name
    return "TkDefaultFont"


def _human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%.0f %s" if unit == "B" else "%.1f %s") % (value, unit)
        value /= 1024
    return "%.1f GB" % value


class ClipCoverApp(tk.Tk):
    def __init__(self, initial_input: Optional[str] = None):
        super().__init__()
        self.title("Clip Cover · 首帧封面与 GIF")
        self.geometry("1000x720")
        self.minsize(900, 650)
        self.configure(bg=BG)
        self._font = _pick_font(self)
        self._tmpdir = Path(tempfile.mkdtemp(prefix="clip-cover-"))
        self._video: Optional[Path] = None
        self._info: Optional[VideoInfo] = None
        self._outdir: Optional[Path] = None
        self._last_output: Optional[Path] = None
        self._busy = False
        self._cover_image: Optional[tk.PhotoImage] = None
        self._gif_image: Optional[tk.PhotoImage] = None

        self._setup_style()
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._append_log("等待选择视频…")
        if initial_input:
            self.after(120, lambda: self.load_video(initial_input))

    # ------------------------------------------------------------------
    # 样式与布局
    # ------------------------------------------------------------------
    def _setup_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        font = self._font
        style.configure(".", background=BG, foreground=TEXT, font=(font, 10))
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("Card.TLabel", background=CARD, foreground=TEXT)
        style.configure("Muted.TLabel", background=CARD, foreground=MUTED)
        style.configure("Title.TLabel", background=CARD, foreground=TEXT, font=(font, 13, "bold"))
        style.configure(
            "TEntry",
            fieldbackground=CARD_ALT,
            foreground=TEXT,
            insertcolor=TEXT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=(8, 6),
        )
        style.map("Path.TEntry", fieldbackground=[("readonly", CARD_ALT)], foreground=[("readonly", TEXT)])
        style.configure(
            "TSpinbox",
            fieldbackground=CARD_ALT,
            background=CARD_ALT,
            foreground=TEXT,
            arrowcolor=MUTED,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=(6, 4),
        )
        style.map("TSpinbox", foreground=[("disabled", DIM)], fieldbackground=[("disabled", CARD)])
        style.configure("TCheckbutton", background=CARD, foreground=TEXT, font=(font, 10))
        style.map("TCheckbutton", background=[("active", CARD)], foreground=[("active", TEXT)])
        style.configure(
            "Accent.TButton",
            background=ACCENT,
            foreground="#ffffff",
            borderwidth=0,
            focusthickness=0,
            padding=(22, 10),
            font=(font, 11, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[("active", ACCENT_HOVER), ("disabled", "#33374d")],
            foreground=[("disabled", "#777d96")],
        )
        style.configure(
            "Ghost.TButton",
            background=CARD_ALT,
            foreground=TEXT,
            borderwidth=0,
            focusthickness=0,
            padding=(12, 7),
        )
        style.map(
            "Ghost.TButton",
            background=[("active", "#2c3149"), ("disabled", CARD)],
            foreground=[("disabled", DIM)],
        )
        style.configure(
            "TProgressbar",
            troughcolor=CARD_ALT,
            background=ACCENT,
            borderwidth=0,
            thickness=6,
        )

    def _build_ui(self) -> None:
        font = self._font
        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", padx=28, pady=(20, 6))
        tk.Label(header, text="Clip Cover", bg=BG, fg=TEXT, font=(font, 24, "bold")).pack(side="left")
        tk.Label(
            header,
            text="  首帧封面 + 片段 GIF",
            bg=BG,
            fg=MUTED,
            font=(font, 12),
        ).pack(side="left", pady=(9, 0))
        self.open_btn = ttk.Button(
            header,
            text="打开输出目录",
            style="Ghost.TButton",
            command=self.open_output_dir,
            state="disabled",
        )
        self.open_btn.pack(side="right", pady=(6, 0))

        # 文件选择卡片
        file_card = tk.Frame(self, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        file_card.pack(fill="x", padx=28, pady=8)
        inner = tk.Frame(file_card, bg=CARD)
        inner.pack(fill="x", padx=16, pady=14)
        tk.Label(inner, text="视频文件", bg=CARD, fg=MUTED, font=(font, 10)).grid(
            row=0, column=0, sticky="w"
        )
        self.path_var = tk.StringVar()
        self.path_entry = ttk.Entry(
            inner, textvariable=self.path_var, state="readonly", style="Path.TEntry"
        )
        self.path_entry.grid(row=1, column=0, sticky="ew", pady=(6, 0), ipady=2)
        ttk.Button(
            inner, text="选择视频…", style="Ghost.TButton", command=self.choose_file
        ).grid(row=1, column=1, padx=(10, 0), pady=(6, 0))
        inner.columnconfigure(0, weight=1)
        self.info_var = tk.StringVar(value="支持 MP4 / MOV / MKV / WebM")
        tk.Label(
            inner, textvariable=self.info_var, bg=CARD, fg=MUTED, font=(font, 10)
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))

        # 主体
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=28, pady=8)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        left = tk.Frame(body, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 14))
        right = tk.Frame(body, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        right.grid(row=0, column=1, sticky="nsew")

        self._build_settings(left)
        self._build_preview(right)
        self._build_footer()

    def _build_settings(self, parent: tk.Frame) -> None:
        font = self._font
        box = tk.Frame(parent, bg=CARD)
        box.pack(fill="both", expand=True, padx=18, pady=16)
        tk.Label(box, text="生成设置", bg=CARD, fg=TEXT, font=(font, 13, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12)
        )
        box.columnconfigure(1, weight=1)

        self.start_var = tk.StringVar(value="0.0")
        self.duration_var = tk.StringVar(value="%.1f" % DEFAULT_DURATION)
        self.fps_var = tk.StringVar(value=str(DEFAULT_FPS))
        self.width_var = tk.StringVar(value=str(DEFAULT_WIDTH))
        self.loop_var = tk.BooleanVar(value=True)
        self.outdir_var = tk.StringVar()

        def label(row: int, text: str) -> None:
            tk.Label(box, text=text, bg=CARD, fg=MUTED, font=(font, 10)).grid(
                row=row, column=0, sticky="w", pady=7
            )

        label(1, "起始时间（秒）")
        self.start_spin = ttk.Spinbox(
            box, from_=0, to=86400, increment=0.1, textvariable=self.start_var, width=10
        )
        self.start_spin.grid(row=1, column=1, sticky="ew", padx=(14, 0), pady=7)

        label(2, "截取时长（秒）")
        self.duration_spin = ttk.Spinbox(
            box, from_=0.5, to=60, increment=0.5, textvariable=self.duration_var, width=10
        )
        self.duration_spin.grid(row=2, column=1, sticky="ew", padx=(14, 0), pady=7)

        label(3, "GIF 帧率")
        self.fps_spin = ttk.Spinbox(
            box, from_=5, to=30, increment=1, textvariable=self.fps_var, width=10
        )
        self.fps_spin.grid(row=3, column=1, sticky="ew", padx=(14, 0), pady=7)

        label(4, "GIF 宽度（px）")
        self.width_spin = ttk.Spinbox(
            box, from_=160, to=1280, increment=40, textvariable=self.width_var, width=10
        )
        self.width_spin.grid(row=4, column=1, sticky="ew", padx=(14, 0), pady=7)

        ttk.Checkbutton(box, text="循环播放", variable=self.loop_var).grid(
            row=5, column=1, sticky="w", padx=(14, 0), pady=(8, 6)
        )

        label(6, "输出目录")
        outdir_row = tk.Frame(box, bg=CARD)
        outdir_row.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(2, 6))
        self.outdir_entry = ttk.Entry(outdir_row, textvariable=self.outdir_var, style="Path.TEntry")
        self.outdir_entry.pack(side="left", fill="x", expand=True)
        ttk.Button(
            outdir_row, text="浏览…", style="Ghost.TButton", command=self.choose_outdir
        ).pack(side="left", padx=(8, 0))

        tk.Label(
            box,
            text="默认输出到视频旁边：\n<文件名>-cover.png 与 <文件名>-clip.gif",
            bg=CARD,
            fg=DIM,
            font=(font, 9),
            justify="left",
        ).grid(row=8, column=0, columnspan=2, sticky="w", pady=(14, 0))

    def _build_preview(self, parent: tk.Frame) -> None:
        font = self._font
        head = tk.Frame(parent, bg=CARD)
        head.pack(fill="x", padx=18, pady=(16, 8))
        tk.Label(head, text="预览", bg=CARD, fg=TEXT, font=(font, 13, "bold")).pack(side="left")
        self.preview_hint = tk.Label(
            head, text="选择视频后自动提取首帧", bg=CARD, fg=DIM, font=(font, 9)
        )
        self.preview_hint.pack(side="right", pady=(4, 0))

        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", padx=18)
        self.cover_canvas = self._make_preview_box(row, "封面 · 第一帧", 0)
        self.gif_canvas = self._make_preview_box(row, "GIF · 首帧", 1)
        row.columnconfigure(0, weight=1)
        row.columnconfigure(1, weight=1)

        log_head = tk.Frame(parent, bg=CARD)
        log_head.pack(fill="x", padx=18, pady=(16, 4))
        tk.Label(log_head, text="日志", bg=CARD, fg=TEXT, font=(font, 10, "bold")).pack(side="left")

        self.log = tk.Text(
            parent,
            height=6,
            bg="#101322",
            fg="#c7cbe0",
            insertbackground=TEXT,
            relief="flat",
            font=(font, 9),
            padx=10,
            pady=8,
            wrap="word",
            state="disabled",
        )
        self.log.pack(fill="both", expand=True, padx=18, pady=(0, 16))
        self.log.tag_configure("ok", foreground=OK_GREEN)
        self.log.tag_configure("err", foreground=ERR_RED)
        self.log.tag_configure("muted", foreground=MUTED)

    def _make_preview_box(self, parent: tk.Frame, title: str, column: int) -> tk.Canvas:
        font = self._font
        box = tk.Frame(parent, bg=CARD_ALT, highlightthickness=1, highlightbackground=BORDER)
        box.grid(row=0, column=column, sticky="nsew", padx=(0, 10) if column == 0 else (10, 0))
        tk.Label(box, text=title, bg=CARD_ALT, fg=MUTED, font=(font, 9)).pack(pady=(9, 5))
        canvas = tk.Canvas(
            box, width=PREVIEW_W, height=PREVIEW_H, bg=CARD_ALT, highlightthickness=0
        )
        canvas.pack(padx=10, pady=(0, 10))
        self._canvas_placeholder(canvas, "等待生成")
        return canvas

    def _build_footer(self) -> None:
        font = self._font
        footer = tk.Frame(self, bg=BG)
        footer.pack(fill="x", padx=28, pady=(2, 18))
        self.progress = ttk.Progressbar(footer, mode="indeterminate", length=200)
        self.progress.pack(side="left", pady=(6, 0))
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(
            footer, textvariable=self.status_var, bg=BG, fg=MUTED, font=(font, 10)
        ).pack(side="left", padx=14, pady=(6, 0))
        self.generate_btn = ttk.Button(
            footer,
            text="开始生成",
            style="Accent.TButton",
            command=self.start_generate,
            state="disabled",
        )
        self.generate_btn.pack(side="right")

    # ------------------------------------------------------------------
    # 选择与读取
    # ------------------------------------------------------------------
    def choose_file(self) -> None:
        path = filedialog.askopenfilename(
            title="选择视频",
            filetypes=[
                ("视频文件", "*.mp4 *.mov *.m4v *.mkv *.webm *.avi"),
                ("所有文件", "*.*"),
            ],
        )
        if path:
            self.load_video(path)

    def choose_outdir(self) -> None:
        initial = self.outdir_var.get() or (str(self._video.parent) if self._video else str(Path.home()))
        path = filedialog.askdirectory(title="选择输出目录", initialdir=initial)
        if path:
            self.outdir_var.set(path)

    def load_video(self, path: str) -> None:
        video = Path(path).expanduser()
        self._video = video
        self._info = None
        self._last_output = None
        self.open_btn.configure(state="disabled")
        self.generate_btn.configure(state="disabled")
        self.path_var.set(str(video))
        self.info_var.set("正在读取视频信息…")
        self._set_status("读取视频信息…")
        self._canvas_placeholder(self.cover_canvas, "提取首帧…")
        self._canvas_placeholder(self.gif_canvas, "等待生成")
        self._preview_cover_image = None
        self._preview_gif_image = None
        self._append_log("选择视频：%s" % video.name, "muted")
        threading.Thread(target=self._probe_worker, args=(video,), daemon=True).start()

    def _probe_worker(self, video: Path) -> None:
        try:
            info = probe(video)
            preview = self._tmpdir / "cover-preview.png"
            extract_cover(video, preview)
            self.after(0, self._on_probed, info, preview, None)
        except ClipCoverError as exc:
            self.after(0, self._on_probed, None, None, exc)
        except Exception as exc:  # pragma: no cover - 防御
            self.after(0, self._on_probed, None, None, exc)

    def _on_probed(
        self,
        info: Optional[VideoInfo],
        preview: Optional[Path],
        error: Optional[BaseException],
    ) -> None:
        if error is not None:
            self.info_var.set("读取失败：%s" % error)
            self._set_status("读取失败")
            self._append_log("读取失败：%s" % error, "err")
            messagebox.showerror("读取失败", str(error))
            return
        assert info is not None
        self._info = info
        self.info_var.set(info.summary())
        self.outdir_var.set(str(self._video.parent) if self._video else "")
        if preview:
            self._set_canvas_image(self.cover_canvas, preview, "cover")
            self.preview_hint.configure(text="首帧已提取，等待生成 GIF")
        self._set_status("就绪，可以生成")
        self.generate_btn.configure(state="normal")
        self._append_log("视频信息：%s" % info.summary())

        # 视频比默认时长还短时，自动缩短截取时长，省得用户困惑。
        if info.duration and info.duration < float(self.duration_var.get()):
            self.duration_var.set("%.1f" % max(0.5, info.duration))
            self._append_log(
                "视频只有 %.1f 秒，截取时长已自动调整为 %.1f 秒"
                % (info.duration, max(0.5, info.duration)),
                "muted",
            )

    # ------------------------------------------------------------------
    # 生成
    # ------------------------------------------------------------------
    def start_generate(self) -> None:
        if self._busy or not self._video:
            return
        try:
            start = float(self.start_var.get())
            duration = float(self.duration_var.get())
            fps = int(float(self.fps_var.get()))
            width = int(float(self.width_var.get()))
        except ValueError:
            messagebox.showerror("参数不对", "起始时间、时长、帧率、宽度都必须是数字。")
            return

        if self._info and self._info.duration and start >= self._info.duration:
            messagebox.showerror(
                "起始时间超出范围",
                "视频只有 %s，起始时间不能大于等于它。" % format_time(self._info.duration),
            )
            return

        outdir_text = self.outdir_var.get().strip()
        outdir = Path(outdir_text).expanduser() if outdir_text else self._video.parent
        self._busy = True
        self.generate_btn.configure(state="disabled")
        self.open_btn.configure(state="disabled")
        self.progress.start(12)
        self._set_status("准备中…")
        self._append_log(
            "开始生成：起始 %.1fs / 时长 %.1fs / %dfps / %dpx"
            % (start, duration, fps, width)
        )
        threading.Thread(
            target=self._generate_worker,
            args=(self._video, outdir, start, duration, fps, width, self.loop_var.get()),
            daemon=True,
        ).start()

    def _generate_worker(
        self,
        video: Path,
        outdir: Path,
        start: float,
        duration: float,
        fps: int,
        width: int,
        loop: bool,
    ) -> None:
        try:
            result = generate(
                video,
                outdir=outdir,
                start=start,
                duration=duration,
                fps=fps,
                width=width,
                loop=loop,
                on_progress=lambda message: self.after(0, self._set_status, message),
            )
            self.after(0, self._on_generated, result, None)
        except ClipCoverError as exc:
            self.after(0, self._on_generated, None, exc)
        except Exception as exc:  # pragma: no cover - 防御
            self.after(0, self._on_generated, None, exc)

    def _on_generated(
        self, result: Optional[GenerateResult], error: Optional[BaseException]
    ) -> None:
        self._busy = False
        self.progress.stop()
        self.generate_btn.configure(state="normal")

        if error is not None or result is None:
            self._set_status("生成失败")
            self._append_log("生成失败：%s" % error, "err")
            messagebox.showerror("生成失败", str(error))
            return

        output_dir = None
        if result.cover:
            self._set_canvas_image(self.cover_canvas, result.cover.path, "cover")
            output_dir = result.cover.path.parent
            self._append_log(
                "封面完成：%s（%d×%d）"
                % (result.cover.path.name, result.cover.width, result.cover.height),
                "ok",
            )
        if result.gif:
            gif = result.gif
            preview = self._tmpdir / "gif-preview.png"
            try:
                extract_gif_frame(gif.path, preview)
                self._set_canvas_image(self.gif_canvas, preview, "gif")
            except ClipCoverError:
                pass
            output_dir = gif.path.parent
            self._append_log(
                "GIF 完成：%s（%.1fs · %d×%d · %d 帧 · %s）"
                % (
                    gif.path.name,
                    gif.duration,
                    gif.width,
                    gif.height,
                    gif.frames,
                    _human_size(gif.size_bytes),
                ),
                "ok",
            )
        if output_dir:
            self._last_output = output_dir
            self.preview_hint.configure(text="已生成，可以打开输出目录")
            self.open_btn.configure(state="normal")
            self._set_status("完成！输出在 %s" % output_dir)
            self._append_log("全部完成，输出目录：%s" % output_dir, "ok")

    # ------------------------------------------------------------------
    # 小工具
    # ------------------------------------------------------------------
    def _canvas_placeholder(self, canvas: tk.Canvas, text: str) -> None:
        canvas.delete("all")
        canvas.create_text(
            PREVIEW_W // 2,
            PREVIEW_H // 2,
            text=text,
            fill=DIM,
            font=(self._font, 10),
        )

    def _set_canvas_image(self, canvas: tk.Canvas, path: Path, kind: str) -> None:
        try:
            image = tk.PhotoImage(file=str(path))
        except tk.TclError as exc:
            self._append_log("预览加载失败：%s" % exc, "err")
            return
        factor = max(
            1,
            (image.width() + PREVIEW_W - 1) // PREVIEW_W,
            (image.height() + PREVIEW_H - 1) // PREVIEW_H,
        )
        if factor > 1:
            image = image.subsample(factor, factor)
        canvas.delete("all")
        canvas.create_image(PREVIEW_W // 2, PREVIEW_H // 2, image=image)
        if kind == "cover":
            self._cover_image = image
        else:
            self._gif_image = image

    def _append_log(self, message: str, tag: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", "[%s] %s\n" % (_now(), message), tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _set_status(self, text: str) -> None:
        self.status_var.set(text)

    def open_output_dir(self) -> None:
        if not self._last_output:
            return
        path = str(self._last_output)
        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", path])
            elif os.name == "nt":
                os.startfile(path)  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", path])
        except OSError as exc:
            messagebox.showerror("打不开目录", str(exc))

    def _on_close(self) -> None:
        self.destroy()
        shutil.rmtree(self._tmpdir, ignore_errors=True)


def _now() -> str:
    from datetime import datetime

    return datetime.now().strftime("%H:%M:%S")


def main(argv: Optional[List[str]] = None) -> int:
    if os.name == "nt":  # Windows 高 DPI
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    argv = argv or []
    try:
        app = ClipCoverApp(initial_input=argv[0] if argv else None)
    except tk.TclError as exc:
        if sys.stderr is not None:
            print("无法启动图形界面：%s" % exc, file=sys.stderr)
            print("无显示环境请用命令行：clip-cover 输入.mp4", file=sys.stderr)
        return 1
    app.mainloop()
    return 0
