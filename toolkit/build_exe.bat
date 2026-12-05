@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === 正在构建 Windows 免 Python 单文件便携版 (MCL10N-Workbench.exe) ===
python build_portable_exe.py
pause
