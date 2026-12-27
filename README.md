# iPixel Twitch

Twitch channel points middleware for **iPixel Color** LED panels, powered by [pypixelcolor](https://github.com/lucagoc/pypixelcolor).

Viewers redeem channel points on your Twitch stream, and your LED panel lights up with effects, their username, or their message — in real time.

## Features

- **Twitch EventSub integration** — WebSocket-based, no public URL or port forwarding needed
- **Channel point rewards** — Map any custom reward to one or more panel actions
- **Rich actions** — Send text, usernames, messages, images, control brightness/power, and more
- **Built-in effects** — Rainbow, flash, firework, heart, party mode, scroll text
- **Rate limiting** — Global cooldown + per-user, per-reward cooldowns
- **Action queue** — Serializes BLE commands to avoid overwhelming the panel
- **Windows system tray app** — Runs in the background with a dashboard for configuration
- **Hot-reload config** — Changes take effect without restart
- **Headless mode** — Run without GUI for server deployments
- **Auto-reconnect** — Handles BLE and Twitch disconnections gracefully

## How it works

```
┌──────────────┐     ┌─────────────────┐     ┌──────────────┐     ┌─────────────┐
│   Twitch     │────▶│  EventSub WS    │────▶│ Action Router │────▶│ Action Queue│
│  Redemption  │     │  (WebSocket)    │     │  (Cooldowns)  │     │ (Rate Limit)│
└──────────────┘     └─────────────────┘     └──────────────┘     ┌─────┘
                                                                  │
                                                                  ▼
┌──────────────┐     ┌─────────────────┐     ┌──────────────┐
│  iPixel     │◀────│  pypixelcolor   │◀────│   Panel       │
│  LED Panel  │     │  (BLE Client)   │     │  Controller   │
└──────────────┘     └─────────────────┘     └──────────────┘
```

1. A viewer redeems a channel point reward on your stream
2. Twitch sends an EventSub notification over WebSocket
3. The router matches the reward ID against your configured mappings
4. Actions are queued (with per-user and global rate limiting)
5. The panel controller executes actions via pypixelcolor over BLE

## Quick Start

### Prerequisites

- Windows 10/11 (or Linux/macOS for headless mode)
- Python 3.11+
- An iPixel Color LED panel
- A Twitch account with channel point rewards enabled
- A [Twitch Developer Console](https://dev.twitch.tv/console) application

### Installation

#### Option 1: Windows Executable (no Python required)

Download the latest `iPixelTwitch-Windows-vX.Y.Z.zip` from [GitHub Releases](https://github.com/woutvde/ipixel-twitch/releases), extract it, and run `iPixelTwitch.exe`.

#### Option 2: From Source

```bash
# Clone the repo
git clone https://github.com/woutvde/ipixel-twitch.git
cd ipixel-twitch

# Create a virtual environment
python -m venv .venv
.venv\Scripts\activate  # Windows
# source .venv/bin/activate  # Linux/macOS

# Install
pip install -e ".[dev]"
```

### Creating a Release

Releases are automated via GitHub Actions. To create a new release:

```bash
# Bump version in pyproject.toml and src/ipixel_twitch/__init__.py
# Commit and tag
git tag v0.1.0
git push origin v0.1.0
```

This triggers the Release workflow which:
- Builds the Windows executable and packages it as a zip
- Builds the Python wheel and sdist
- Creates a GitHub Release with all packages attached

> **Note:** PyPI publishing is not yet configured. To enable it, set up [trusted publishing](https://docs.pypi.org/trusted-publishers/) on PyPI and uncomment the `publish-pypi` job in `.github/workflows/release.yml`.

### Twitch App Setup

1. Go to [Twitch Developer Console](https://dev.twitch.tv/console)
2. Create a new application
3. Set the OAuth redirect URL to `http://localhost:8765/callback`
4. Note your **Client ID** and **Client Secret**
5. Generate a **user access token** with these scopes:
   - `channel:read:redemptions`
   - `channel:manage:redemptions` (optional, for managing rewards)

   You can use the [Twitch Token Generator](https://twitchtokengenerator.com/) or:
   ```bash
   # Using Twitch CLI
   twitch token -u -s "channel:read:redemptions"
   ```

### Panel Setup

1. Power on your iPixel Color panel
2. Enable Bluetooth pairing mode
3. Run the app and click **Scan for Panel** in Settings
4. Select your device

### First Run

```bash
# Launch the GUI
ipixel-twitch

# Or scan for devices from CLI
ipixel-twitch scan

# List your Twitch rewards
ipixel-twitch rewards

# Test an action
ipixel-twitch test send_text --param text="Hello!" --param color=FF0000
```

### Configuration

1. Open the **Settings** tab
2. Enter your Twitch credentials (channel name, client ID, bot token)
3. Scan for and select your panel
4. Go to the **Rewards** tab
5. Click **Fetch from Twitch** to see your available rewards
6. Click **+ Add Mapping** to create a reward → action mapping
7. Click **Start** to begin listening

## Reward Mapping Examples

### Show username on redemption

| Field | Value |
|-------|-------|
| Reward | "Shout Out" |
| Action | `send_username` |
| Params | `{"animation": "scroll_left", "color": "00FF00", "speed": 80}` |

### Rainbow effect

| Field | Value |
|-------|-------|
| Reward | "Rainbow" |
| Action | `effect_rainbow` |
| Params | `{"cycles": 3, "delay": 0.3}` |
| Duration | 5 (seconds) |

### Display viewer message

| Field | Value |
|-------|-------|
| Reward | "Message on Screen" |
| Action | `send_message` |
| Params | `{"animation": "scroll_left", "color": "FFFFFF"}` |
| Require message | ✓ |

### Party mode

| Field | Value |
|-------|-------|
| Reward | "Party Time" |
| Action | `effect_scroll_text` |
| Params | `{"text": "PARTY!", "color": "FF00FF"}` |

## Available Actions

| Action | Description | Key Params |
|--------|-------------|------------|
| `send_text` | Display custom text | `text`, `color`, `animation`, `speed` |
| `send_username` | Display the redeemer's username | `color`, `animation`, `speed` |
| `send_message` | Display username + their message | `color`, `animation`, `speed` |
| `send_image` | Display an image or GIF | `path`, `resize_method` |
| `set_brightness` | Set panel brightness | `level` (0-100) |
| `set_power` | Turn panel on/off | `on` (bool) |
| `set_fun_mode` | Toggle fun mode | `enable` (bool) |
| `set_rhythm_mode` | Audio-reactive mode | `style` (0-4), `l1`-`l11` (0-15) |
| `set_clock_mode` | Show clock | `style` (0-8), `show_date`, `format_24` |
| `set_pixel` | Set a single pixel | `x`, `y`, `color` |
| `clear` | Clear the panel | — |
| `show_slot` | Show a saved slot | `number` |
| `effect_rainbow` | Cycle rainbow colors | `cycles`, `delay` |
| `effect_flash` | Flash the panel | `count`, `color`, `delay` |
| `effect_firework` | Random pixel bursts | `bursts` |
| `effect_heart` | Pulsing heart | `count`, `delay` |
| `effect_scroll_text` | Scroll custom text | `text`, `color`, `speed` |

### Text Animations

`static`, `scroll_left`, `scroll_right`, `scroll_up`, `scroll_down`, `blink`, `fade`, `snowflake`, `laser`

### Template Variables

Use `{username}` and `{message}` in text params for dynamic content:
```json
{"text": "Thanks {username}!", "color": "00FF00"}
```

## CLI Reference

```bash
ipixel-twitch                  # Launch GUI
ipixel-twitch --headless       # Run without GUI
ipixel-twitch scan             # Scan for BLE panels
ipixel-twitch scan --timeout 10
ipixel-twitch rewards          # List Twitch channel point rewards
ipixel-twitch test send_text --param text="Hi" --param color=FF0000
ipixel-twitch test effect_rainbow --param cycles=2 --param delay=0.3
ipixel-twitch --log-level DEBUG
ipixel-twitch --config-db /path/to/config.db
```

Test command `--param` values are parsed as JSON when possible (for example, `2`, `0.3`, and `false`), with plain text used as a fallback. Quote string values that resemble JSON primitives, such as `--param '"true"'`.

## Building a Windows Executable

Releases are built automatically by the [Release workflow](.github/workflows/release.yml) when you push a version tag (e.g. `v0.1.0`). See [Creating a Release](#creating-a-release) above.

For local builds:

```bash
pip install pyinstaller
pyinstaller --noconfirm --onefile --windowed \
    --name "iPixelTwitch" \
    --collect-all pypixelcolor \
    --collect-all customtkinter \
    --collect-all pystray \
    src/ipixel_twitch/__main__.py

# Output: dist/iPixelTwitch.exe
```

Or use the provided build script:
```bash
scripts\build-windows.bat
```

## Development

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest tests/ -v

# Lint
ruff check src tests

# Type check
mypy src
```

## Project Structure

```
ipixel-twitch/
├── src/ipixel_twitch/
│   ├── __main__.py          # CLI entry point
│   ├── config/              # Configuration models + SQLite store
│   │   ├── models.py        # Pydantic models
│   │   └── store.py         # SQLite persistence
│   ├── twitch/              # Twitch integration
│   │   ├── bot.py           # High-level bot wrapper
│   │   └── eventsub.py      # EventSub WebSocket client
│   ├── panel/               # Panel control
│   │   ├── controller.py    # pypixelcolor wrapper
│   │   ├── actions.py       # Action executor
│   │   └── effects.py       # Effect implementations
│   ├── core/                # Core orchestration
│   │   ├── engine.py        # Main engine
│   │   ├── router.py        # Redemption → action routing
│   │   └── queue.py         # Rate-limited action queue
│   ├── gui/                 # Windows GUI
│   │   ├── app.py           # GUI orchestrator
│   │   ├── tray.py          # System tray icon
│   │   └── windows/         # Dashboard, dialogs
│   └── utils/               # Logging, helpers
├── tests/                   # Test suite
├── scripts/                 # Build scripts
└── .github/workflows/       # CI/CD
```

## Troubleshooting

### Panel won't connect
- Make sure the panel is in pairing mode (usually hold the power button)
- Try running `ipixel-twitch scan` to verify the device is discoverable
- On Windows, ensure Bluetooth is enabled and the device is paired in Windows Settings first

### Twitch events not received
- Verify your bot token has the `channel:read:redemptions` scope
- Check that the channel name is correct (no @ symbol)
- Ensure the reward ID in your mapping matches the one from Twitch (use `ipixel-twitch rewards`)

### Actions are slow
- Increase `global_cooldown_seconds` if the panel can't keep up
- BLE has limited bandwidth; complex effects take time to transmit

## License

MIT — see [LICENSE](LICENSE) for details.

## Acknowledgments

- [pypixelcolor](https://github.com/lucagoc/pypixelcolor) by lucagoc — the excellent Python library for iPixel Color devices
- [TwitchIO](https://github.com/TwitchIO/TwitchIO) — Twitch API framework
- The iPixel Color reverse engineering community
