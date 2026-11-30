# clip-cover

<p align="center">
  <a href="https://github.com/AAAAyano206/clip-cover/actions/workflows/test.yml"><img alt="test" src="https://github.com/AAAAyano206/clip-cover/actions/workflows/test.yml/badge.svg"></a>
  <a href="https://github.com/AAAAyano206/clip-cover/releases"><img alt="release" src="https://img.shields.io/github/v/release/AAAAyano206/clip-cover"></a>
  <a href="LICENSE"><img alt="license" src="https://img.shields.io/github/license/AAAAyano206/clip-cover"></a>
  <a href="https://www.python.org/"><img alt="python" src="https://img.shields.io/badge/python-3.9%2B-7c6cf0"></a>
</p>

**拖入一个 MP4，自动拿第一帧做封面，再把任意 5 秒截成 GIF。** 自带图形界面，Windows 直接下载 exe 双击就能用。

![界面截图](docs/screenshot.png)

## 功能

- **首帧封面**：抽第一帧存成 PNG
- **片段 GIF**：默认截取 5 秒（可调起点/时长/帧率/宽度），调色板量化，循环播放
- **可视化界面**：封面与 GIF 首帧实时预览，参数、日志、进度一目了然
- **命令行**：同样的能力，支持 `--json`，方便脚本批处理
- **自带 ffmpeg**：打包进 exe，不用额外安装
- **Windows exe**：GitHub Actions 自动构建单文件 `ClipCover.exe`

## 下载

### Windows（推荐）

到 [Releases](https://github.com/AAAAyano206/clip-cover/releases) 下载最新的 `ClipCover.exe`，双击运行。exe 内置 ffmpeg，约 80–100MB。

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
clip-cover input.mp4                # 提取首帧封面 + 5 秒 GIF
clip-cover input.mp4 --start 12 --duration 5
```

默认输出到视频同目录：

- `input-cover.png`：第一帧封面
- `input-clip.gif`：截取片段

界面里也可以直接「选择视频…」，参数随意调，点「开始生成」。

![生成示例](docs/demo.gif)

## 用法

### 图形界面

1. 点「选择视频…」选一个 MP4，界面自动读取时长/分辨率/帧率并预览首帧
2. 拖动「起始时间」，设定截取时长（默认 5 秒）、GIF 帧率与宽度
3. 点「开始生成」，完成后预览 GIF 首帧，日志里有文件名和大小
4. 「打开输出目录」直接看结果

### 命令行

```text
clip-cover [input] [-o 输出目录] [--start 秒] [--duration 秒]
                [--fps 帧率] [--width 宽度] [--no-loop]
                [--cover-only] [--gif-only] [--json] [--check]
```

| 参数 | 说明 |
| --- | --- |
| `input` | 输入 MP4；省略时打开图形界面 |
| `-o, --outdir` | 输出目录，默认视频所在目录 |
| `--start` | 起始时间（秒），默认 0 |
| `--duration` | 截取时长（秒），默认 5 |
| `--fps` | GIF 帧率，默认 15 |
| `--width` | GIF 宽度（像素），默认 480，高度按比例 |
| `--no-loop` | 只播放一次 |
| `--cover-only` | 只生成封面 |
| `--gif-only` | 只生成 GIF |
| `--json` | 机器可读输出 |
| `--check` | 检查 ffmpeg 是否可用 |

示例：

```bash
# 只出封面
clip-cover demo.mp4 --cover-only

# 截 00:01:20 起的 5 秒，GIF 宽 600
clip-cover demo.mp4 --start 80 --duration 5 --width 600

# 给脚本用
clip-cover demo.mp4 --json
```

## 输出文件

- 封面：`<视频名>-cover.png`，原始分辨率
- GIF：`<视频名>-clip.gif`，宽度可配，高度等比

## 打包 Windows exe（本地）

```bat
python -m pip install -e ".[dev]"
pyinstaller packaging/clip-cover.spec --noconfirm
```

产物在 `dist\ClipCover.exe`。懒人版直接双击 [`packaging\build_exe.bat`](packaging/build_exe.bat)。GitHub Actions 每次发版自动构建一次。

## 工作原理

封面：

```bash
ffmpeg -i input.mp4 -map 0:v:0 -frames:v 1 input-cover.png
```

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
  gui.py    # tkinter 界面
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
