# Changelog

## v0.2.0 — 2026-12-01

封面帧可以自己挑，界面里能直接拖着看视频。

- 实时预览播放器：10fps 抽帧播放，播放头随时拖动，实时看画面
- 封面帧自选：拖动播放头到任意一帧，点「用当前帧作封面」
- 选区直接拖：时间轴上紫色选区两端可拖，同步起始时间/截取时长
- 封面缩略图与 GIF 首帧缩略图实时更新
- 新增 `--cover-at 秒` 命令行参数，指定封面帧
- GUI 依赖 Pillow（预览用），已打包进 exe

## v0.1.0 — 2026-11-30

第一个版本。

- 图形界面（tkinter）：选择视频、实时预览封面与 GIF 首帧、参数调整、日志与进度条
- 首帧封面：`<视频名>-cover.png`
- 片段 GIF：`<视频名>-clip.gif`，默认截取 5 秒，调色板量化，循环播放
- 命令行：`clip-cover [input]`，支持 `--start/--duration/--fps/--width/--json` 等
- 内置 ffmpeg（imageio-ffmpeg），Windows 单文件 `ClipCover.exe`
