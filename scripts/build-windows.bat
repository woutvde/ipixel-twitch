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
    --collect-all winrt ^
    --collect-submodules winrt.windows.devices.bluetooth ^
    --collect-submodules winrt.windows.devices.bluetooth.advertisement ^
    --collect-submodules winrt.windows.devices.bluetooth.genericattributeprofile ^
    --collect-submodules winrt.windows.devices.enumeration ^
    --collect-submodules winrt.windows.devices.radios ^
    --collect-submodules winrt.windows.foundation ^
    --collect-submodules winrt.windows.foundation.collections ^
    --collect-submodules winrt.windows.storage.streams ^
    --collect-all aiohttp ^
    --collect-all websockets ^
    --collect-all aiosqlite ^
    src/ipixel_twitch/__main__.py

echo.
echo Build complete! Output: dist\iPixelTwitch.exe
endlocal
