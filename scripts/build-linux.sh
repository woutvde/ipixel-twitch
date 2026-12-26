#!/usr/bin/env bash
# Build script for creating a Linux executable with PyInstaller
# Usage: ./scripts/build-linux.sh

set -e

cd "$(dirname "$0")/.."

echo "Installing dependencies..."
pip install -e ".[dev]"
pip install pyinstaller

echo "Building ipixel-twitch..."
pyinstaller --noconfirm --onefile \
    --name "ipixel-twitch" \
    --collect-all pypixelcolor \
    --collect-all customtkinter \
    --collect-all pystray \
    --collect-all bleak \
    --collect-all aiohttp \
    --collect-all websockets \
    --collect-all aiosqlite \
    src/ipixel_twitch/__main__.py

echo ""
echo "Build complete! Output: dist/ipixel-twitch"
