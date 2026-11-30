@echo off
REM 在 Windows 上打包单文件 exe（需要 Python 3.9+）
cd /d "%~dp0.."
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
pyinstaller packaging\clip-cover.spec --noconfirm
echo.
echo 完成：dist\ClipCover.exe
