@echo off
REM Build script for creating a Windows executable with PyInstaller
REM Usage: scripts\build-windows.bat

setlocal

cd /d "%~dp0\.."

echo Installing dependencies...
pip install -e ".[dev]"
pip install pyinstaller

echo Building iPixelTwitch.exe...
pyinstaller --noconfirm --onefile --windowed ^
    --name "iPixelTwitch" ^
    --collect-all pypixelcolor ^
    --collect-all customtkinter ^
    --collect-all pystray ^
    --collect-all bleak ^
    --collect-all aiohttp ^
    --collect-all websockets ^
    --collect-all aiosqlite ^
    src/ipixel_twitch/__main__.py

echo.
echo Build complete! Output: dist\iPixelTwitch.exe
endlocal
