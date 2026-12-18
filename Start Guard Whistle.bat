@echo off
cd /d "%~dp0"
where pyw >nul 2>nul
if %errorlevel%==0 (
    py -3 -c "import tkinter, miniaudio" >nul 2>nul
    if errorlevel 1 goto missing_dependencies
    start "" pyw -3 "%~dp0whistle.py"
    exit /b
)
where pythonw >nul 2>nul
if %errorlevel%==0 (
    python -c "import tkinter, miniaudio" >nul 2>nul
    if errorlevel 1 goto missing_dependencies
    start "" pythonw "%~dp0whistle.py"
    exit /b
)
echo Python 3 with tkinter is required. Install it from https://www.python.org/downloads/
pause
exit /b 1

:missing_dependencies
echo Python with tkinter and the miniaudio dependency are required.
echo Open a terminal in this folder and run: py -3 -m pip install -r requirements.txt
echo If py is unavailable, use: python -m pip install -r requirements.txt
pause
exit /b 1
