@echo off
chcp 65001 >nul
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m course_paper_writer.desktop
    exit /b 0
)

if exist ".venv\Scripts\course-paper-desktop.exe" (
    start "" ".venv\Scripts\course-paper-desktop.exe"
    exit /b 0
)

echo [Course Paper Writer] 未检测到本地虚拟环境 .venv。
echo 请先在当前目录执行：
echo   python -m venv .venv --system-site-packages
echo   .\.venv\Scripts\python.exe -m pip install -e ".[docs,science,desktop]"
pause
exit /b 1
