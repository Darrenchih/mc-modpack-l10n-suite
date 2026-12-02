@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 Minecraft 整合包全量汉化辅助工作台...
python -m mcl10n serve --port 8765
pause
