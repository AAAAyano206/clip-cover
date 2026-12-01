"""tkinter 界面：实时预览，拖动播放头选封面帧，拖动选区选 GIF 区间。"""

from __future__ import annotations

import io
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from PIL import Image, ImageTk

from .core import (
    COVER_16X9,
    COVER_9X16,
    DEFAULT_DURATION,
    DEFAULT_FPS,
    DEFAULT_WIDTH,
    ClipCoverError,
    VideoInfo,
    extract_cover,
    extract_gif_frame,
    find_ffmpeg,
    format_time,
    generate,
    parse_size,
    probe,
)

BG = "#12141f"
CARD = "#1b1e2d"
CARD_HI = "#232637"
TEXT = "#ece9f6"
MUTED = "#9a9cb8"
ACCENT = "#7c6cf0"
ACCENT_DIM = "#4b3fa8"
CYAN = "#78d6f0"
OK = "#67e8a0"
ERR = "#f08a8a"
TRACK = "#2a2d3f"

PREVIEW_FPS = 10
PREVIEW_WIDTH = 320
CANVAS_W, CANVAS_H = 320, 180
THUMB_16_W, THUMB_16_H = 120, 68
THUMB_9_W, THUMB_9_H = 68, 120
FIT_LABELS = {"blur": "模糊背景", "crop": "居中裁剪", "pad": "留黑边"}
FIT_KEYS = {v: k for k, v in FIT_LABELS.items()}
TL_PAD = 14
TL_HEIGHT = 44


def _read_exact(stream, size: int) -> Optional[bytes]:
    chunks = []
    remaining = size
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


class ClipCoverApp(tk.Tk):
    def __init__(self, initial: Optional[str] = None):
        super().__init__()
        self.title("Clip Cover — 选帧封面 + 片段 GIF")
        self.configure(bg=BG)
        self.geometry("1040x840")
        self.minsize(960, 760)

        self._video: Optional[Path] = None
        self._info: Optional[VideoInfo] = None
        self._cover_time = 0.0
        self._playhead = 0.0
        self._sel_start = 0.0
        self._sel_end = DEFAULT_DURATION
        self._playing = False
        self._play_proc: Optional[subprocess.Popen] = None
        self._play_thread: Optional[threading.Thread] = None
        self._play_stop = threading.Event()
        self._play_token = 0
        self._closing = False
        self._syncing = False
        self._busy = False
        self._gen = 0
        self._ui_queue: "queue.Queue" = queue.Queue()
        self._drain_after = None
        self._frame_after = None
        self._photo = None
        self._cover_photo = None
        self._gif_photo = None
        self._thumb_token = 0
        self._gif_token = 0
        self._preview_item = None
        self._drag = None
        self._last_output: Optional[Path] = None
        self._batch: list = []
        self._batch_total = 0
        self._tl_total = 1.0
        self._tmpdir = Path(tempfile.mkdtemp(prefix="clip-cover-"))
        self._tmp_seq = 0

        self._build_styles()
        self._build_ui()
        self.log("Clip Cover 已就绪 · 选择视频开始")
        self._drain_ui_queue()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        if initial:
            self.after(120, lambda: self._load_video(Path(initial)))

    # ------------------------------------------------------------------
    # 样式与布局
    # ------------------------------------------------------------------

    def _build_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", font=("Helvetica", 12))
        style.configure("App.TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("Card.TLabel", background=CARD, foreground=TEXT)
        style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=("Helvetica", 10))
        style.configure("H1.TLabel", background=BG, foreground=TEXT, font=("Helvetica", 24, "bold"))
        style.configure("Sub.TLabel", background=BG, foreground=MUTED, font=("Helvetica", 11))
        style.configure("Section.TLabel", background=CARD, foreground=TEXT, font=("Helvetica", 14, "bold"))
        style.configure(
            "Accent.TButton",
            background=ACCENT,
            foreground="white",
            borderwidth=0,
            padding=(18, 9),
            font=("Helvetica", 11, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[("active", "#8d7ff5"), ("disabled", "#3a3550")],
            foreground=[("disabled", "#8d8aa8")],
        )
        style.configure(
            "Ghost.TButton",
            background=CARD_HI,
            foreground=TEXT,
            borderwidth=0,
            padding=(12, 7),
        )
        style.map("Ghost.TButton", background=[("active", "#2e3248"), ("disabled", "#1f2233")])
        style.configure(
            "TSpinbox",
            fieldbackground=CARD_HI,
            background=CARD_HI,
            foreground=TEXT,
            arrowcolor=TEXT,
            borderwidth=0,
            insertcolor=TEXT,
        )
        style.configure("TEntry", fieldbackground=CARD_HI, foreground=TEXT, insertcolor=TEXT, borderwidth=0)
        style.configure(
            "TCombobox",
            fieldbackground=CARD_HI,
            background=CARD_HI,
            foreground=TEXT,
            arrowcolor=TEXT,
            bordercolor=CARD_HI,
            lightcolor=CARD_HI,
            darkcolor=CARD_HI,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", CARD_HI)],
            foreground=[("readonly", TEXT)],
            selectbackground=[("readonly", CARD_HI)],
            selectforeground=[("readonly", TEXT)],
        )
        style.configure("TCheckbutton", background=CARD, foreground=TEXT)
        style.map("TCheckbutton", background=[("active", CARD)])
        style.configure(
            "Horizontal.TProgressbar",
            background=ACCENT,
            troughcolor=CARD_HI,
            borderwidth=0,
            thickness=6,
        )

    def _card(self, parent, **kwargs) -> ttk.Frame:
        frame = ttk.Frame(parent, style="Card.TFrame", padding=16)
        frame.grid(**kwargs)
        return frame

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # ---- 顶栏 ----
        header = ttk.Frame(self, style="App.TFrame", padding=(24, 18, 24, 8))
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(1, weight=1)
        ttk.Label(header, text="Clip Cover", style="H1.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, text="选帧封面 + 片段 GIF", style="Sub.TLabel").grid(
            row=0, column=1, sticky="w", padx=(12, 0), pady=(10, 0)
        )
        self.open_btn = ttk.Button(
            header, text="打开输出目录", style="Ghost.TButton", command=self._open_outdir, state="disabled"
        )
        self.open_btn.grid(row=0, column=2, sticky="e")

        # ---- 视频文件 ----
        filecard = self._card(self, row=1, column=0, sticky="ew", padx=24, pady=(4, 8))
        filecard.grid_columnconfigure(0, weight=1)
        ttk.Label(filecard, text="视频文件", style="Muted.TLabel").grid(row=0, column=0, sticky="w", columnspan=2)
        self.video_var = tk.StringVar()
        video_entry = ttk.Entry(filecard, textvariable=self.video_var, state="readonly", style="TEntry")
        video_entry.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        ttk.Button(filecard, text="选择视频…", style="Ghost.TButton", command=self._choose_video).grid(
            row=1, column=1, padx=(10, 0), pady=(4, 0)
        )
        self.info_var = tk.StringVar(value="还没有选择视频")
        ttk.Label(filecard, textvariable=self.info_var, style="Muted.TLabel").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(6, 0)
        )

        # ---- 主体 ----
        body = ttk.Frame(self, style="App.TFrame", padding=(24, 0, 24, 8))
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=0, minsize=330)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        settings = ttk.Frame(body, style="Card.TFrame", padding=12)
        settings.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        settings.grid_columnconfigure(1, weight=1)

        ttk.Label(settings, text="生成设置", style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12)
        )

        self.start_var = tk.StringVar(value="0.0")
        self.dur_var = tk.StringVar(value="%.1f" % DEFAULT_DURATION)
        self.fps_var = tk.StringVar(value=str(DEFAULT_FPS))
        self.width_var = tk.StringVar(value=str(DEFAULT_WIDTH))
        self.colors_var = tk.StringVar(value="256")
        self.cover16_var = tk.StringVar(value="%dx%d" % COVER_16X9)
        self.cover9_var = tk.StringVar(value="%dx%d" % COVER_9X16)
        self.vertical_fit_var = tk.StringVar(value=FIT_LABELS["blur"])
        self.start_var.trace_add("write", self._on_start_edit)
        self.dur_var.trace_add("write", self._on_dur_edit)

        rows = [
            ("起始时间（秒）", self.start_var, 0.0, 1e9, 0.5),
            ("截取时长（秒）", self.dur_var, 0.1, 600.0, 0.5),
            ("GIF 帧率", self.fps_var, 2, 50, 1),
            ("GIF 宽度（px）", self.width_var, 80, 1600, 20),
            ("最大颜色数", self.colors_var, 2, 256, 16),
        ]
        for i, (label, var, low, high, step) in enumerate(rows, start=1):
            ttk.Label(settings, text=label, style="Card.TLabel").grid(row=i, column=0, sticky="w", pady=3)
            ttk.Spinbox(
                settings,
                textvariable=var,
                from_=low,
                to=high,
                increment=step,
                style="TSpinbox",
                width=10,
            ).grid(row=i, column=1, sticky="e", pady=3)

        self.loop_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(settings, text="循环播放", variable=self.loop_var, style="TCheckbutton").grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(4, 6)
        )

        ttk.Separator(settings).grid(row=7, column=0, columnspan=2, sticky="ew", pady=4)

        ttk.Label(settings, text="封面 16:9（宽x高）", style="Card.TLabel").grid(
            row=8, column=0, sticky="w", pady=2
        )
        ttk.Entry(settings, textvariable=self.cover16_var, style="TEntry", width=12).grid(
            row=8, column=1, sticky="e", pady=2
        )
        ttk.Label(settings, text="封面 9:16（宽x高）", style="Card.TLabel").grid(
            row=9, column=0, sticky="w", pady=2
        )
        ttk.Entry(settings, textvariable=self.cover9_var, style="TEntry", width=12).grid(
            row=9, column=1, sticky="e", pady=2
        )
        ttk.Label(settings, text="竖版填充", style="Card.TLabel").grid(row=10, column=0, sticky="w", pady=2)
        ttk.Combobox(
            settings,
            textvariable=self.vertical_fit_var,
            values=list(FIT_LABELS.values()),
            state="readonly",
            style="TCombobox",
            width=10,
        ).grid(row=10, column=1, sticky="e", pady=2)

        ttk.Separator(settings).grid(row=11, column=0, columnspan=2, sticky="ew", pady=4)

        self.cover_label = ttk.Label(settings, text="封面帧  00:00.0", style="Card.TLabel")
        self.cover_label.grid(row=12, column=0, columnspan=2, sticky="w")
        ttk.Label(settings, text="用预览里的播放头挑一帧，点「用当前帧作封面」。", style="Muted.TLabel").grid(
            row=13, column=0, columnspan=2, sticky="w", pady=(2, 8)
        )

        ttk.Label(settings, text="输出目录", style="Muted.TLabel").grid(row=14, column=0, columnspan=2, sticky="w")
        outdir_row = ttk.Frame(settings, style="Card.TFrame")
        outdir_row.grid(row=15, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        outdir_row.grid_columnconfigure(0, weight=1)
        self.outdir_var = tk.StringVar()
        ttk.Entry(outdir_row, textvariable=self.outdir_var, style="TEntry").grid(row=0, column=0, sticky="ew")
        ttk.Button(outdir_row, text="浏览…", style="Ghost.TButton", command=self._choose_outdir).grid(
            row=0, column=1, padx=(8, 0)
        )
        ttk.Label(
            settings,
            text="默认输出到视频旁边：\n<文件名>-cover-16x9.png、<文件名>-cover-9x16.png\n与 <文件名>-clip.gif",
            style="Muted.TLabel",
        ).grid(row=16, column=0, columnspan=2, sticky="w", pady=(8, 0))
        settings.grid_rowconfigure(17, weight=1)

        # ---- 预览 ----
        preview = ttk.Frame(body, style="Card.TFrame", padding=12)
        preview.grid(row=0, column=1, sticky="nsew")
        preview.grid_columnconfigure(0, weight=1)

        title_row = ttk.Frame(preview, style="Card.TFrame")
        title_row.grid(row=0, column=0, sticky="ew")
        title_row.grid_columnconfigure(1, weight=1)
        ttk.Label(title_row, text="实时预览", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self.preview_hint = ttk.Label(title_row, text="选择视频后自动显示预览", style="Muted.TLabel")
        self.preview_hint.grid(row=0, column=1, sticky="e")

        self.preview_canvas = tk.Canvas(
            preview, width=CANVAS_W, height=CANVAS_H, bg="#05060c", highlightthickness=0
        )
        self.preview_canvas.grid(row=1, column=0, pady=(10, 6))
        self.preview_canvas.create_text(
            CANVAS_W // 2, CANVAS_H // 2, text="选择视频后开始预览", fill="#4a4d66", font=("Helvetica", 12)
        )

        controls = ttk.Frame(preview, style="Card.TFrame")
        controls.grid(row=2, column=0, sticky="ew")
        controls.grid_columnconfigure(2, weight=1)
        self.play_btn = ttk.Button(
            controls, text="▶ 播放", style="Ghost.TButton", command=self._toggle_play, state="disabled"
        )
        self.play_btn.grid(row=0, column=0, sticky="w")
        self.time_var = tk.StringVar(value="00:00.0 / 00:00.0")
        ttk.Label(controls, textvariable=self.time_var, style="Muted.TLabel").grid(
            row=0, column=1, padx=12, sticky="w"
        )
        self.cover_btn = ttk.Button(
            controls, text="用当前帧作封面", style="Ghost.TButton", command=self._set_cover_frame, state="disabled"
        )
        self.cover_btn.grid(row=0, column=3, sticky="e")

        self.timeline = tk.Canvas(
            preview, height=TL_HEIGHT, bg=CARD, highlightthickness=0, cursor="hand2"
        )
        self.timeline.grid(row=3, column=0, sticky="ew", pady=(10, 2))
        self.timeline.bind("<Button-1>", self._tl_press)
        self.timeline.bind("<B1-Motion>", self._tl_motion)
        self.timeline.bind("<ButtonRelease-1>", self._tl_release)
        self.timeline.bind("<Configure>", lambda _e: self._redraw_timeline())

        thumbs = ttk.Frame(preview, style="Card.TFrame")
        thumbs.grid(row=4, column=0, sticky="w", pady=(8, 0))

        thumb16 = ttk.Frame(thumbs, style="Card.TFrame")
        thumb16.grid(row=0, column=0, sticky="nw")
        ttk.Label(thumb16, text="16:9 封面", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.cover16_thumb = tk.Canvas(
            thumb16, width=THUMB_16_W, height=THUMB_16_H, bg="#05060c", highlightthickness=0
        )
        self.cover16_thumb.grid(row=1, column=0, pady=(2, 0))

        thumb9 = ttk.Frame(thumbs, style="Card.TFrame")
        thumb9.grid(row=0, column=1, sticky="nw", padx=(14, 0))
        ttk.Label(thumb9, text="9:16 封面", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.cover9_thumb = tk.Canvas(
            thumb9, width=THUMB_9_W, height=THUMB_9_H, bg="#05060c", highlightthickness=0
        )
        self.cover9_thumb.grid(row=1, column=0, pady=(2, 0))

        thumb_gif = ttk.Frame(thumbs, style="Card.TFrame")
        thumb_gif.grid(row=0, column=2, sticky="nw", padx=(14, 0))
        ttk.Label(thumb_gif, text="GIF · 首帧", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.gif_thumb = tk.Canvas(
            thumb_gif, width=THUMB_16_W, height=THUMB_16_H, bg="#05060c", highlightthickness=0
        )
        self.gif_thumb.grid(row=1, column=0, pady=(2, 0))

        # ---- 日志（全宽，单独一行）----
        logcard = ttk.Frame(self, style="Card.TFrame", padding=(12, 8))
        logcard.grid(row=3, column=0, sticky="ew", padx=24, pady=(0, 8))
        logcard.grid_columnconfigure(0, weight=1)
        ttk.Label(logcard, text="日志", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.log_text = tk.Text(
            logcard,
            height=3,
            bg="#0f1119",
            fg="#b9bcd4",
            insertbackground=TEXT,
            relief="flat",
            font=("Menlo", 10),
            bd=0,
            padx=8,
            pady=4,
            state="disabled",
        )
        self.log_text.grid(row=1, column=0, sticky="ew", pady=(2, 0))
        self.log_text.tag_configure("ok", foreground=OK)
        self.log_text.tag_configure("err", foreground=ERR)

        # ---- 底部操作 ----
        footer = ttk.Frame(self, style="App.TFrame", padding=(24, 4, 24, 14))
        footer.grid(row=4, column=0, sticky="ew")
        footer.grid_columnconfigure(0, weight=1)
        self.progress = ttk.Progressbar(footer, mode="determinate", style="Horizontal.TProgressbar")
        self.progress.grid(row=0, column=0, sticky="ew", padx=(0, 16))
        self.generate_btn = ttk.Button(
            footer, text="开始生成", style="Accent.TButton", command=self._start_generate, state="disabled"
        )
        self.generate_btn.grid(row=0, column=1, sticky="e")

        self._draw_thumb_placeholder(self.cover16_thumb)
        self._draw_thumb_placeholder(self.cover9_thumb)
        self._draw_thumb_placeholder(self.gif_thumb)

    def _draw_thumb_placeholder(self, canvas: tk.Canvas) -> None:
        canvas.delete("all")
        width = int(canvas.cget("width"))
        height = int(canvas.cget("height"))
        canvas.create_text(
            width // 2, height // 2, text="—", fill="#3c3f56", font=("Helvetica", 14)
        )

    # ------------------------------------------------------------------
    # 选择文件 / 加载视频
    # ------------------------------------------------------------------

    def _choose_video(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择视频（可多选，批量生成）",
            filetypes=[
                ("视频文件", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                ("所有文件", "*.*"),
            ],
        )
        if paths:
            self._load_video_or_batch([Path(p) for p in paths])

    def _choose_outdir(self) -> None:
        path = filedialog.askdirectory(title="选择输出目录", initialdir=self.outdir_var.get() or str(self._video.parent if self._video else Path.home()))
        if path:
            self.outdir_var.set(path)

    def _load_video_or_batch(self, paths: list) -> None:
        if len(paths) == 1:
            self._load_video(paths[0])
            return
        self._load_batch(paths)

    def _load_batch(self, paths: list) -> None:
        self._stop_play()
        self._batch = list(paths)
        self._batch_total = len(paths)
        self._video = None
        self._info = None
        self.video_var.set("已选择 %d 个视频（批量模式）" % len(paths))
        preview = "；".join(p.name for p in paths[:3])
        if len(paths) > 3:
            preview += " 等"
        self.info_var.set("%d 个视频 · %s" % (len(paths), preview))
        self.outdir_var.set("")
        self.play_btn.configure(state="disabled")
        self.cover_btn.configure(state="disabled")
        self.generate_btn.configure(state="normal")
        self.cover_label.configure(text="封面帧  各视频起始时间")
        self.time_var.set("00:00.0 / 00:00.0")
        self.timeline.delete("all")
        self._tl_total = 1.0
        self._draw_thumb_placeholder(self.cover16_thumb)
        self._draw_thumb_placeholder(self.cover9_thumb)
        self._clear_gif_thumb()
        self.preview_canvas.delete("all")
        self.preview_canvas.create_text(
            CANVAS_W // 2,
            CANVAS_H // 2,
            text="批量模式：%d 个视频\n按统一参数生成，封面帧取各自起始时间" % len(paths),
            fill="#8b89b0",
            font=("Helvetica", 12),
            justify="center",
        )
        self.log("批量模式：已选 %d 个视频，点「开始生成」逐个处理" % len(paths))
        self.preview_hint.configure(text="批量模式 · 统一参数")

    def _load_video(self, path: Path) -> None:
        self._batch = []
        try:
            info = probe(path)
        except ClipCoverError as exc:
            messagebox.showerror("无法读取视频", str(exc), parent=self)
            return
        self._stop_play()
        self._video = path
        self._info = info
        self._cover_time = 0.0
        self._playhead = 0.0
        self._sel_start = 0.0
        self._sel_end = max(0.2, min(DEFAULT_DURATION, info.duration or DEFAULT_DURATION))
        self.video_var.set(str(path))
        self.info_var.set(info.summary())
        self.outdir_var.set(str(path.parent))
        self._sync_entries()
        self.cover_label.configure(text="封面帧  %s" % format_time(self._cover_time))
        self.time_var.set("%s / %s" % (format_time(0.0), format_time(info.duration)))
        self.play_btn.configure(state="normal")
        self.cover_btn.configure(state="normal")
        self.generate_btn.configure(state="normal")
        self._redraw_timeline()
        self._request_frame(0.0)
        self._request_cover_thumb()
        self._clear_gif_thumb()
        self.log("视频信息：%s" % info.summary())
        self.preview_hint.configure(text="拖白色播放头选帧 · 拖选区两端选 GIF 区间")

    def _sync_entries(self) -> None:
        self._syncing = True
        try:
            self.start_var.set("%.1f" % self._sel_start)
            self.dur_var.set("%.1f" % max(0.1, self._sel_end - self._sel_start))
        finally:
            self._syncing = False

    def _on_start_edit(self, *_args) -> None:
        if self._syncing or not self._info:
            return
        try:
            value = float(self.start_var.get())
        except ValueError:
            return
        value = max(0.0, min(value, max(0.0, self._info.duration - 0.1)))
        self._sel_start = value
        self._sel_end = max(self._sel_start + 0.1, min(self._sel_end, self._info.duration))
        self._sync_entries()
        self._redraw_timeline()

    def _on_dur_edit(self, *_args) -> None:
        if self._syncing or not self._info:
            return
        try:
            value = float(self.dur_var.get())
        except ValueError:
            return
        value = max(0.1, min(value, max(0.1, self._info.duration - self._sel_start)))
        self._sel_end = self._sel_start + value
        self._redraw_timeline()

    # ------------------------------------------------------------------
    # 预览帧
    # ------------------------------------------------------------------

    def _request_frame(self, at: float) -> None:
        if not self._video:
            return
        self._gen += 1
        gen = self._gen
        if self._frame_after:
            self.after_cancel(self._frame_after)
        self._frame_after = self.after(60, lambda: self._frame_worker(at, gen))

    def _frame_worker(self, at: float, gen: int) -> None:
        self._frame_after = None
        if gen != self._gen or self._closing or not self._video:
            return
        try:
            img = self._grab_frame(at, PREVIEW_WIDTH)
        except ClipCoverError as exc:
            self._post(self.log, str(exc), "err")
            return
        except Exception as exc:  # noqa: BLE001 - 预览失败不影响主流程
            self._post(self.log, "预览失败：%s" % exc, "err")
            return
        if gen != self._gen or self._closing:
            return
        self._post(self._show_preview, img)

    def _grab_frame(self, at: float, width: int) -> Image.Image:
        assert self._video is not None
        if self._info and self._info.duration > 0:
            at = min(at, self._info.duration - 0.05)
        at = max(0.0, at)
        ffmpeg = find_ffmpeg()
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(self._video),
            "-ss",
            "%.3f" % max(0.0, at),
            "-frames:v",
            "1",
            "-vf",
            "scale=%d:-2" % width,
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "pipe:1",
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=60)
        if proc.returncode != 0 or not proc.stdout:
            raise ClipCoverError("预览帧提取失败：%s" % proc.stderr.decode("utf-8", "replace").strip())
        return Image.open(io.BytesIO(proc.stdout)).convert("RGB")

    def _show_preview(self, img: Image.Image) -> None:
        if self._closing:
            return
        self._render_preview_no_thumbnail(img)

    def _show_playing_frame(self, img: Image.Image, at: float) -> None:
        if self._closing or not self._playing or not self._info:
            return
        self._playhead = min(at, self._info.duration)
        self._update_time_label()
        self._redraw_timeline()
        self._render_preview_no_thumbnail(img)

    def _render_preview_no_thumbnail(self, img: Image.Image) -> None:
        img = img.copy()
        width = self.preview_canvas.winfo_width() or CANVAS_W
        height = self.preview_canvas.winfo_height() or CANVAS_H
        img.thumbnail((width, height), Image.LANCZOS)
        photo = ImageTk.PhotoImage(img)
        self._photo = photo
        self.preview_canvas.delete("all")
        self.preview_canvas.create_image(width // 2, height // 2, anchor="center", image=photo)

    # ------------------------------------------------------------------
    # 播放
    # ------------------------------------------------------------------

    def _preview_dims(self) -> tuple:
        assert self._info is not None
        width = PREVIEW_WIDTH
        height = int(round(self._info.height * width / self._info.width)) if self._info.width else 0
        height = max(2, height - (height % 2))
        return width, height

    def _toggle_play(self) -> None:
        if self._playing:
            self._stop_play()
        else:
            self._start_play()

    def _start_play(self) -> None:
        if not self._video or not self._info or self._info.duration <= 0:
            return
        start = self._playhead
        if start >= self._info.duration - 0.2:
            start = 0.0
        self._play_stop.clear()
        self._playing = True
        self._play_token += 1
        token = self._play_token
        self.play_btn.configure(text="暂停")
        self.preview_hint.configure(text="正在播放")
        self._play_thread = threading.Thread(
            target=self._play_loop, args=(start, token, self.loop_var.get()), daemon=True
        )
        self._play_thread.start()

    def _stop_play(self) -> None:
        self._play_stop.set()
        proc = self._play_proc
        if proc is not None:
            try:
                proc.terminate()
            except OSError:
                pass
        self._playing = False
        if getattr(self, "play_btn", None) is not None and self.play_btn.winfo_exists():
            self.play_btn.configure(text="▶ 播放")
        if getattr(self, "preview_hint", None) is not None and self.preview_hint.winfo_exists():
            if self._video:
                self.preview_hint.configure(text="拖白色播放头选帧 · 拖选区两端选 GIF 区间")

    def _play_loop(self, start: float, token: int, loop: bool) -> None:
        assert self._video is not None and self._info is not None
        ffmpeg = find_ffmpeg()
        pw, ph = self._preview_dims()
        frame_size = pw * ph * 3
        pos = start
        while not self._play_stop.is_set() and not self._closing:
            cmd = [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                "%.3f" % max(0.0, pos),
                "-i",
                str(self._video),
                "-vf",
                "fps=%d,scale=%d:%d" % (PREVIEW_FPS, pw, ph),
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "pipe:1",
            ]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self._play_proc = proc
            t0 = time.monotonic()
            idx = 0
            ended = False
            try:
                while not self._play_stop.is_set():
                    if proc.stdout is None:
                        ended = True
                        break
                    data = _read_exact(proc.stdout, frame_size)
                    if data is None:
                        ended = True
                        break
                    delay = (t0 + idx / PREVIEW_FPS) - time.monotonic()
                    if delay > 0:
                        time.sleep(min(delay, 0.25))
                    if self._play_stop.is_set():
                        break
                    at = pos + idx / PREVIEW_FPS
                    if at >= self._info.duration:
                        ended = True
                        break
                    img = Image.frombytes("RGB", (pw, ph), data)
                    self._post(self._show_playing_frame, img, at)
                    idx += 1
            finally:
                if proc.stdout is not None:
                    try:
                        proc.stdout.close()
                    except OSError:
                        pass
                try:
                    proc.terminate()
                    proc.wait(timeout=1)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                if self._play_proc is proc:
                    self._play_proc = None
            if self._play_stop.is_set() or not ended:
                break
            if loop and not self._closing:
                pos = 0.0
                continue
            break
        if token == self._play_token:
            self._post(self._on_playback_end)

    def _on_playback_end(self) -> None:
        if self._closing:
            return
        self._playing = False
        self.play_btn.configure(text="▶ 播放")
        if self._info:
            self.preview_hint.configure(text="拖白色播放头选帧 · 拖选区两端选 GIF 区间")

    def _post(self, fn, *args) -> None:
        if self._closing:
            return
        self._ui_queue.put((fn, args))

    def _drain_ui_queue(self) -> None:
        try:
            while True:
                fn, args = self._ui_queue.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        except tk.TclError:
            return
        if not self._closing:
            self._drain_after = self.after(30, self._drain_ui_queue)

    # ------------------------------------------------------------------
    # 时间轴
    # ------------------------------------------------------------------

    def _x_to_t(self, x: float) -> float:
        width = max(1, self.timeline.winfo_width() - 2 * TL_PAD)
        return min(self._tl_total, max(0.0, (x - TL_PAD) / width * self._tl_total))

    def _t_to_x(self, t: float) -> float:
        width = max(1, self.timeline.winfo_width() - 2 * TL_PAD)
        return TL_PAD + max(0.0, min(t, self._tl_total)) / self._tl_total * width

    def _redraw_timeline(self) -> None:
        canvas = self.timeline
        if not canvas.winfo_exists() or not self._info:
            return
        canvas.delete("all")
        width = canvas.winfo_width() or 600
        mid = TL_HEIGHT // 2 + 2
        x0, x1 = TL_PAD, width - TL_PAD
        self._tl_total = max(self._info.duration, 0.001)
        canvas.create_rectangle(x0, mid - 3, x1, mid + 3, fill=TRACK, outline="")
        xs = self._t_to_x(self._sel_start)
        xe = self._t_to_x(self._sel_end)
        canvas.create_rectangle(xs, mid - 9, xe, mid + 9, fill=ACCENT_DIM, outline=ACCENT, stipple="gray50")
        canvas.create_rectangle(xs, mid - 9, xs + 4, mid + 9, fill=ACCENT, outline="")
        canvas.create_rectangle(xe - 4, mid - 9, xe, mid + 9, fill=ACCENT, outline="")
        step = max(1.0, self._tl_total / 8)
        t = 0.0
        while t <= self._tl_total + 0.001:
            x = self._t_to_x(t)
            canvas.create_line(x, mid + 9, x, mid + 13, fill="#4a4d66")
            t += step
        xc = self._t_to_x(self._cover_time)
        canvas.create_polygon(xc, mid - 11, xc - 5, mid - 19, xc + 5, mid - 19, fill=CYAN, outline="")
        xh = self._t_to_x(self._playhead)
        canvas.create_line(xh, mid - 16, xh, mid + 12, fill=TEXT, width=2)
        canvas.create_oval(xh - 4, mid + 8, xh + 4, mid + 16, fill=TEXT, outline="")

    def _tl_press(self, event) -> None:
        if not self._info:
            return
        self._stop_play()
        t = self._x_to_t(event.x)
        xh = self._t_to_x(self._playhead)
        xs = self._t_to_x(self._sel_start)
        xe = self._t_to_x(self._sel_end)
        if abs(event.x - xs) <= 8:
            self._drag = "sel_start"
        elif abs(event.x - xe) <= 8:
            self._drag = "sel_end"
        else:
            self._drag = "playhead"
            self._seek(t)

    def _tl_motion(self, event) -> None:
        if not self._info or not self._drag:
            return
        t = self._x_to_t(event.x)
        dur = max(0.1, self._info.duration)
        if self._drag == "playhead":
            self._seek(t)
        elif self._drag == "sel_start":
            self._sel_start = min(max(0.0, t), self._sel_end - 0.1)
            self._sync_entries()
            self._redraw_timeline()
        elif self._drag == "sel_end":
            self._sel_end = min(dur, max(self._sel_start + 0.1, t))
            self._sync_entries()
            self._redraw_timeline()

    def _tl_release(self, _event) -> None:
        self._drag = None

    def _seek(self, at: float) -> None:
        if not self._info:
            return
        self._stop_play()
        self._playhead = min(max(0.0, at), self._info.duration)
        self._update_time_label()
        self._redraw_timeline()
        self._request_frame(self._playhead)

    def _update_time_label(self) -> None:
        if not self._info:
            return
        self.time_var.set("%s / %s" % (format_time(self._playhead), format_time(self._info.duration)))

    # ------------------------------------------------------------------
    # 封面帧缩略图
    # ------------------------------------------------------------------

    def _fit_key(self) -> str:
        return FIT_KEYS.get(self.vertical_fit_var.get(), "blur")

    def _request_cover_thumb(self) -> None:
        if not self._video:
            return
        at = self._cover_time
        fit = self._fit_key()
        video = self._video
        self._tmp_seq += 1
        target9 = self._tmpdir / ("cover9-%d.png" % self._tmp_seq)
        self._thumb_token += 1
        token = self._thumb_token

        def worker() -> None:
            try:
                img16 = self._grab_frame(at, THUMB_16_W * 2)
            except Exception:  # noqa: BLE001
                img16 = None
            if token != self._thumb_token or self._closing:
                return
            if img16 is not None and not self._closing:
                self._post(
                    self._show_thumb, self.cover16_thumb, img16, "cover16", THUMB_16_W, THUMB_16_H
                )
            try:
                extract_cover(
                    video,
                    target9,
                    at=at,
                    size=(THUMB_9_W * 3, THUMB_9_H * 3),
                    fit=fit,
                )
                img9 = Image.open(target9).convert("RGB")
            except Exception:  # noqa: BLE001
                return
            if token != self._thumb_token or self._closing:
                return
            self._post(self._show_thumb, self.cover9_thumb, img9, "cover9", THUMB_9_W, THUMB_9_H)

        threading.Thread(target=worker, daemon=True).start()

    def _show_thumb(self, canvas: tk.Canvas, img: Image.Image, key: str, width: int, height: int) -> None:
        if self._closing:
            return
        img = img.copy()
        img.thumbnail((width, height), Image.LANCZOS)
        photo = ImageTk.PhotoImage(img)
        setattr(self, "_%s_photo" % key, photo)
        canvas.delete("all")
        canvas.create_image(width // 2, height // 2, anchor="center", image=photo)

    def _clear_gif_thumb(self) -> None:
        self._draw_thumb_placeholder(self.gif_thumb)

    def _set_cover_frame(self) -> None:
        if not self._video:
            return
        self._cover_time = self._playhead
        self.cover_label.configure(text="封面帧  %s" % format_time(self._cover_time))
        self._request_cover_thumb()
        self._redraw_timeline()
        self.log("封面帧设为 %s" % format_time(self._cover_time))

    # ------------------------------------------------------------------
    # 生成
    # ------------------------------------------------------------------

    def _start_generate(self) -> None:
        if self._busy:
            return
        if not self._video and not self._batch:
            return
        try:
            start = float(self.start_var.get() or 0)
            duration = float(self.dur_var.get() or 0)
            fps = int(float(self.fps_var.get() or DEFAULT_FPS))
            width = int(float(self.width_var.get() or DEFAULT_WIDTH))
            colors = int(float(self.colors_var.get() or 256))
            size16 = parse_size(self.cover16_var.get())
            size9 = parse_size(self.cover9_var.get())
        except ValueError:
            messagebox.showwarning("参数不对", "起始时间、时长、帧率、宽度和颜色数都必须是数字。", parent=self)
            return
        except ClipCoverError as exc:
            messagebox.showwarning("参数不对", str(exc), parent=self)
            return
        if duration <= 0:
            messagebox.showwarning("参数不对", "截取时长必须大于 0。", parent=self)
            return
        outdir = self.outdir_var.get().strip()
        cover_at = self._cover_time
        loop = self.loop_var.get()
        fit = self._fit_key()

        if self._batch:
            self._start_batch_generate(start, duration, fps, width, colors, outdir, loop, size16, size9, fit)
            return
        outdir = outdir or str(self._video.parent)
        self._stop_play()
        self._busy = True
        self.generate_btn.configure(state="disabled")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self.preview_hint.configure(text="正在生成…")
        self.log(
            "开始生成：起始 %.1fs / 时长 %.1fs / %dfps / %dpx / 封面帧 %s"
            % (start, duration, fps, width, format_time(cover_at))
        )
        self.log(
            "封面：16:9 %dx%d、9:16 %dx%d（%s）"
            % (size16[0], size16[1], size9[0], size9[1], FIT_LABELS[fit])
        )

        def worker() -> None:
            try:
                result = generate(
                    self._video,
                    outdir=outdir,
                    start=start,
                    duration=duration,
                    fps=fps,
                    width=width,
                    colors=colors,
                    loop=loop,
                    cover_at=cover_at,
                    cover_16x9=size16,
                    cover_9x16=size9,
                    vertical_fit=fit,
                    on_progress=lambda message: self._post(self.log, message),
                )
            except ClipCoverError as exc:
                self._post(self._on_generate_error, str(exc))
                return
            except Exception as exc:  # noqa: BLE001
                import traceback

                self._post(self._on_generate_error, "生成失败：%s\n%s" % (exc, traceback.format_exc()))
                return
            self._post(self._on_generated, result)

        threading.Thread(target=worker, daemon=True).start()

    def _start_batch_generate(
        self,
        start: float,
        duration: float,
        fps: int,
        width: int,
        colors: int,
        outdir: str,
        loop: bool,
        size16: tuple,
        size9: tuple,
        fit: str,
    ) -> None:
        self._stop_play()
        self._busy = True
        self.generate_btn.configure(state="disabled")
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.preview_hint.configure(text="批量生成中…")
        total = len(self._batch)
        self.log(
            "批量开始：%d 个视频 / 起始 %.1fs / 时长 %.1fs / %dfps / %dpx / %d 色 / 封面 %dx%d + %dx%d"
            % (total, start, duration, fps, width, colors, size16[0], size16[1], size9[0], size9[1])
        )
        batch = list(self._batch)

        def worker() -> None:
            results, errors = [], []
            for index, video in enumerate(batch, start=1):
                self._post(self.log, "（%d/%d）%s" % (index, total, video.name))
                try:
                    result = generate(
                        video,
                        outdir=outdir or None,
                        start=start,
                        duration=duration,
                        fps=fps,
                        width=width,
                        colors=colors,
                        loop=loop,
                        cover_at=start,
                        cover_16x9=size16,
                        cover_9x16=size9,
                        vertical_fit=fit,
                        on_progress=lambda message: self._post(self.log, message),
                    )
                    results.append(result)
                except ClipCoverError as exc:
                    errors.append((video.name, str(exc)))
                    self._post(self.log, "失败：%s · %s" % (video.name, exc), "err")
                except Exception as exc:  # noqa: BLE001
                    errors.append((video.name, str(exc)))
                    self._post(self.log, "失败：%s · %s" % (video.name, exc), "err")
                self._post(self._set_batch_progress, index, total)
            self._post(self._on_batch_done, results, errors)

        threading.Thread(target=worker, daemon=True).start()

    def _set_batch_progress(self, done: int, total: int) -> None:
        self.progress.configure(value=round(done * 100.0 / max(1, total)))

    def _on_batch_done(self, results: list, errors: list) -> None:
        self._busy = False
        self.progress.stop()
        self.progress.configure(mode="determinate", value=100)
        self.generate_btn.configure(state="normal")
        if results:
            last = results[-1]
            self._last_output = (last.cover or last.gif).path.parent
            self.open_btn.configure(state="normal")
            if last.cover:
                self._load_cover_thumb(last.cover.path, "cover16")
            if last.cover_9x16:
                self._load_cover_thumb(last.cover_9x16.path, "cover9")
            if last.gif:
                self._load_gif_thumb(last.gif.path)
        if errors:
            self.preview_hint.configure(text="批量完成，有 %d 个失败" % len(errors))
            self.log("批量完成：%d 成功，%d 失败" % (len(results), len(errors)), "err")
            messagebox.showwarning(
                "部分失败",
                "\n".join("%s：%s" % (name, msg) for name, msg in errors[:6]),
                parent=self,
            )
        else:
            self.preview_hint.configure(text="批量完成，共 %d 个" % len(results))
            self.log("批量完成：%d 个视频全部成功" % len(results), "ok")

    def _on_generate_error(self, message: str) -> None:
        self._busy = False
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.generate_btn.configure(state="normal")
        self.preview_hint.configure(text="拖白色播放头选帧 · 拖选区两端选 GIF 区间")
        self.log(message, "err")
        messagebox.showerror("生成失败", message, parent=self)

    def _on_generated(self, result) -> None:
        self._busy = False
        self.progress.stop()
        self.progress.configure(mode="determinate", value=100)
        self.generate_btn.configure(state="normal")
        self._last_output = (result.cover or result.gif).path.parent
        self.open_btn.configure(state="normal")
        if result.cover:
            self.log("封面 16:9 完成：%s (%d×%d)" % (result.cover.path.name, result.cover.width, result.cover.height), "ok")
            self._load_cover_thumb(result.cover.path, "cover16")
        if result.cover_9x16:
            self.log(
                "封面 9:16 完成：%s (%d×%d)"
                % (
                    result.cover_9x16.path.name,
                    result.cover_9x16.width,
                    result.cover_9x16.height,
                ),
                "ok",
            )
            self._load_cover_thumb(result.cover_9x16.path, "cover9")
        if result.gif:
            self.log(
                "GIF 完成：%s (%.1fs · %d×%d · %d 帧 · %s)"
                % (
                    result.gif.path.name,
                    result.gif.duration,
                    result.gif.width,
                    result.gif.height,
                    result.gif.frames,
                    self._human_size(result.gif.size_bytes),
                ),
                "ok",
            )
            self._load_gif_thumb(result.gif.path)
        self.log("全部完成，输出目录：%s" % self._last_output, "ok")
        self.preview_hint.configure(text="已生成，可以打开输出目录")

    def _load_cover_thumb(self, path: Path, key: str = "cover16") -> None:
        if key == "cover9":
            canvas, width, height = self.cover9_thumb, THUMB_9_W, THUMB_9_H
        else:
            canvas, width, height = self.cover16_thumb, THUMB_16_W, THUMB_16_H

        self._thumb_token += 1
        token = self._thumb_token

        def worker() -> None:
            try:
                img = Image.open(path).convert("RGB")
            except Exception:  # noqa: BLE001
                return
            if token != self._thumb_token or self._closing:
                return
            self._post(self._show_thumb, canvas, img, key, width, height)

        threading.Thread(target=worker, daemon=True).start()

    def _load_gif_thumb(self, path: Path) -> None:
        self._tmp_seq += 1
        target = self._tmpdir / ("gif-frame-%d.png" % self._tmp_seq)

        self._gif_token += 1
        token = self._gif_token

        def worker() -> None:
            try:
                extract_gif_frame(path, target)
                img = Image.open(target).convert("RGB")
            except Exception:  # noqa: BLE001
                return
            if token != self._gif_token or self._closing:
                return
            self._post(self._show_thumb, self.gif_thumb, img, "gif", THUMB_16_W, THUMB_16_H)

        threading.Thread(target=worker, daemon=True).start()

    # ------------------------------------------------------------------
    # 日志 / 收尾
    # ------------------------------------------------------------------

    def log(self, message: str, tag: str = "") -> None:
        if not self.log_text.winfo_exists():
            return
        self.log_text.configure(state="normal")
        self.log_text.insert("end", "[%s] %s\n" % (time.strftime("%H:%M:%S"), message), tag)
        self.log_text.configure(state="disabled")
        self.log_text.see("end")

    def _open_outdir(self) -> None:
        if not self._last_output:
            return
        try:
            subprocess.Popen(["open" if sys.platform == "darwin" else "explorer" if sys.platform == "win32" else "xdg-open", str(self._last_output)])
        except OSError as exc:
            messagebox.showerror("打不开目录", str(exc), parent=self)

    def _on_close(self) -> None:
        self._closing = True
        if self._drain_after:
            self.after_cancel(self._drain_after)
        self._stop_play()
        shutil.rmtree(self._tmpdir, ignore_errors=True)
        self.destroy()

    @staticmethod
    def _human_size(size: int) -> str:
        value = float(size)
        for unit in ("B", "KB", "MB", "GB"):
            if value < 1024 or unit == "GB":
                return ("%.0f %s" if unit == "B" else "%.1f %s") % (value, unit)
            value /= 1024
        return "%.1f GB" % value


def main(argv: Optional[list] = None) -> int:
    argv = list(argv or [])
    if sys.platform == "win32":
        try:
            from ctypes import windll

            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
    try:
        app = ClipCoverApp(initial=argv[0] if argv else None)
    except tk.TclError as exc:
        if sys.stderr is not None:
            print("无法启动图形界面（没有可用的显示环境？）：%s" % exc, file=sys.stderr)
        return 1
    app.mainloop()
    return 0
