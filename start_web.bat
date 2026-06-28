@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo 正在关闭旧服务...
python kill_port.py 8765

echo 启动 Web 服务...
python web_app.py
pause
