# clip-cover

<p align="center">
  <a href="https://github.com/AAAAyano206/clip-cover/actions/workflows/test.yml"><img alt="test" src="https://github.com/AAAAyano206/clip-cover/actions/workflows/test.yml/badge.svg"></a>
  <a href="https://github.com/AAAAyano206/clip-cover/releases"><img alt="release" src="https://img.shields.io/github/v/release/AAAAyano206/clip-cover"></a>
  <a href="LICENSE"><img alt="license" src="https://img.shields.io/github/license/AAAAyano206/clip-cover"></a>
  <a href="https://www.python.org/"><img alt="python" src="https://img.shields.io/badge/python-3.9%2B-7c6cf0"></a>
</p>

**拖入一个 MP4，在实时预览里挑一帧，一次导出 16:9 横版和 9:16 竖版两版封面，再拖一段区间转成 GIF。** 自带图形界面，Windows 下载 exe、macOS 下载 .app，双击就能用。

![界面截图](docs/screenshot.png)

## 功能

- **封面帧任选**：拖动播放头到想用的那一帧，点「用当前帧作封面」
- **横竖双封面**：同一帧同时导出 16:9 与 9:16，尺寸可配，短视频和视频平台都能用
- **竖版填充三选一**：模糊背景（默认）、居中裁剪、留黑边
- **实时视频预览**：10fps 抽帧播放，播放头随手拖，画面跟着变
- **选区拖拽**：时间轴上紫色选区两端可拖，起始时间与截取时长自动同步
- **片段 GIF**：默认 5 秒（可调起点/时长/帧率/宽度），调色板量化，循环播放
- **可视化界面**：画面、选区、封面帧与 GIF 首帧缩略图、日志、进度都在一起
- **批量处理**：一次选多个视频，统一参数逐个生成（失败的不影响其他）
- **颜色数可调**：调色板颜色数 2–256，体积和质量自己权衡
- **命令行**：同样的能力，支持多输入与 `--json`，方便脚本批处理
- **自带 ffmpeg**：打包进 exe / app，不用额外安装
- **开箱即用**：GitHub Actions 自动构建 Windows `ClipCover.exe` 与 macOS `ClipCover.app`

## 下载

### Windows（推荐）

到 [Releases](https://github.com/AAAAyano206/clip-cover/releases) 下载最新的 `ClipCover.exe`，双击运行。exe 内置 ffmpeg 和图形界面，约 60MB。单文件 exe 可能被 Windows Defender 提示「未知发布者」，点「更多信息 → 仍要运行」即可。

### macOS

到 [Releases](https://github.com/AAAAyano206/clip-cover/releases) 下载 `ClipCover-macos.zip`，解压得到 `ClipCover.app` 拖进「应用程序」。首次打开如果提示「无法验证开发者」，去「系统设置 → 隐私与安全性」点「仍要打开」。

### 从源码安装

需要 Python 3.9+，Windows/macOS 自带 Tkinter（Linux 需 `python3-tk`）。

```bash
pipx install "git+https://github.com/AAAAyano206/clip-cover"
```

或者：

```bash
git clone git@github.com:AAAAyano206/clip-cover.git
cd clip-cover
uv venv .venv && uv pip install -e ".[dev]"
```

## 快速开始

```bash
clip-cover                          # 打开图形界面
clip-cover input.mp4                # 第 0 秒那一帧 → 16:9 + 9:16 两版封面，再出 5 秒 GIF
clip-cover input.mp4 --cover-at 3.5 # 第 3.5 秒那一帧做封面
clip-cover input.mp4 --start 12 --duration 5
clip-cover input.mp4 --cover-16x9 1280x720 --cover-9x16 720x1280
clip-cover input.mp4 --vertical-fit crop  # 竖版用居中裁剪而不是模糊背景
clip-cover a.mp4 b.mp4 -o ~/clips  # 批量：多个视频统一参数
```

默认输出到视频同目录：

- `input-cover-16x9.png`：横版封面，默认 1920×1080
- `input-cover-9x16.png`：竖版封面，默认 1080×1920
- `input-clip.gif`：截取片段

界面里也可以直接「选择视频…」，参数随意调，点「开始生成」。

![生成示例](docs/demo.gif)

## 用法

### 图形界面

1. 点「选择视频…」选一个 MP4（按住 Shift/Ctrl 可多选，进入批量模式），界面自动读取时长/分辨率/帧率
2. 在「实时预览」里拖动白色播放头到想当封面的位置，点「用当前帧作封面」（两张缩略图会同时更新）
3. 在时间轴上拖动紫色选区两端，圈出要转 GIF 的区间（或直接改起始时间/截取时长）
4. 设定横版/竖版封面尺寸（默认 1920x1080 与 1080x1920）、竖版填充方式、GIF 帧率与宽度
5. 点「开始生成」，完成后看封面帧与 GIF 首帧缩略图，日志里有文件名和大小
6. 「打开输出目录」直接看结果

### 命令行

```text
clip-cover [input ...] [-o 输出目录] [--start 秒] [--duration 秒]
                [--cover-at 秒] [--cover-16x9 宽x高] [--cover-9x16 宽x高]
                [--vertical-fit blur|crop|pad] [--fps 帧率] [--width 宽度]
                [--colors 颜色数] [--no-loop] [--cover-only] [--gif-only]
                [--json] [--check]
```

| 参数 | 说明 |
| --- | --- |
| `input` | 输入 MP4，可给多个做批量；省略时打开图形界面 |
| `-o, --outdir` | 输出目录，默认视频所在目录 |
| `--start` | 起始时间（秒），默认 0 |
| `--duration` | 截取时长（秒），默认 5 |
| `--cover-at` | 封面帧时间（秒），默认 0 即第一帧 |
| `--cover-16x9` | 横版封面尺寸，默认 `1920x1080` |
| `--cover-9x16` | 竖版封面尺寸，默认 `1080x1920` |
| `--vertical-fit` | 竖版填充：`blur` 模糊背景（默认）、`crop` 居中裁剪、`pad` 留黑边 |
| `--fps` | GIF 帧率，默认 15 |
| `--width` | GIF 宽度（像素），默认 480，高度按比例 |
| `--colors` | 调色板颜色数 2–256，默认 256 |
| `--no-loop` | 只播放一次 |
| `--cover-only` | 只生成封面 |
| `--gif-only` | 只生成 GIF |
| `--json` | 机器可读输出 |
| `--check` | 检查 ffmpeg 是否可用 |

示例：

```bash
# 只出封面（第 2.5 秒那一帧）
clip-cover demo.mp4 --cover-only --cover-at 2.5

# 截 00:01:20 起的 5 秒，GIF 宽 600
clip-cover demo.mp4 --start 80 --duration 5 --width 600

# 批量处理（--json 会输出数组）
clip-cover a.mp4 b.mp4 -o out --duration 3 --width 640

# 给脚本用
clip-cover demo.mp4 --json
```

## 输出文件

- 横版封面：`<视频名>-cover-16x9.png`，默认 1920×1080
- 竖版封面：`<视频名>-cover-9x16.png`，默认 1080×1920
- GIF：`<视频名>-clip.gif`，宽度可配，高度等比

## 打包可执行文件（本地）

```bash
python -m pip install -e ".[dev]"
pyinstaller packaging/clip-cover.spec --noconfirm
```

- Windows：产物在 `dist\ClipCover.exe`，懒人版直接双击 [`packaging\build_exe.bat`](packaging/build_exe.bat)
- macOS：产物是 `dist/ClipCover.app`，右键「打开」即可运行
- GitHub Actions 每次发版自动构建 Windows exe 与 macOS app，Windows job 还会启动一次 exe 做冒烟测试

## 工作原理

封面（以 16:9 为例）：

```bash
ffmpeg -i input.mp4 -ss 3.5 -map 0:v:0 -frames:v 1 \
  -vf "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080" \
  input-cover-16x9.png
```

`-ss` 在 `-i` 之后，保证精确定位到指定帧。

9:16 竖版（模糊背景填充）：

```bash
ffmpeg -i input.mp4 -ss 3.5 -map 0:v:0 -frames:v 1 -vf "
  split[bg][fg];
  [bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:2[blurred];
  [fg]scale=1080:1920:force_original_aspect_ratio=decrease[front];
  [blurred][front]overlay=(W-w)/2:(H-h)/2" input-cover-9x16.png
```

`--vertical-fit crop` 则直接把画面裁成 9:16，`pad` 用黑边补齐。

GIF：

```bash
ffmpeg -ss 12 -i input.mp4 -t 5 -vf "fps=15,scale=480:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=256:stats_mode=diff[p];[s1][p]paletteuse=dither=sierra2_4a" -loop 0 input-clip.gif
```

先统计调色板再映射，颜色和渐变会比直接编码干净很多。ffmpeg 二进制来自 `imageio-ffmpeg`，打包时一起塞进 exe。

## 开发

```bash
uv venv .venv && uv pip install -e ".[dev]"
.venv/bin/python -m pytest -q
```

项目结构：

```text
clip_cover/
  core.py   # ffmpeg 调用、探测、封面与 GIF 生成
  cli.py    # 命令行
  gui.py    # tkinter 界面（实时预览、时间轴选区、缩略图）
packaging/  # PyInstaller 配置与入口
scripts/    # demo 素材与图标生成脚本
tests/      # pytest
```

重新生成 README 里的素材：

```bash
.venv/bin/python scripts/make_demo.py
.venv/bin/python scripts/make_icon.py
```

## 发版

1. 改 `pyproject.toml` 和 `clip_cover/__init__.py` 的版本号
2. 在 `CHANGELOG.md` 里加一段 `## vX.Y.Z — 日期`
3. 提交并推送 main，然后打 tag：

```bash
git tag -a v0.2.0 -m "v0.2.0" && git push origin v0.2.0
```

`release.yml` 会校验 tag 与版本号一致，跑测试、构建 wheel/sdist 与 `ClipCover.exe` 并创建 Release。注意别把 tag 打在 `[skip ci]` 的 bot 提交上。

## License

MIT
