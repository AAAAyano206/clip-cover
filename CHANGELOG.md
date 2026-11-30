# Changelog

## v0.1.0 — 2026-11-30

第一个版本。

- 图形界面（tkinter）：选择视频、实时预览封面与 GIF 首帧、参数调整、日志与进度条
- 首帧封面：`<视频名>-cover.png`
- 片段 GIF：`<视频名>-clip.gif`，默认截取 5 秒，调色板量化，循环播放
- 命令行：`clip-cover [input]`，支持 `--start/--duration/--fps/--width/--json` 等
- 内置 ffmpeg（imageio-ffmpeg），Windows 单文件 `ClipCover.exe`
