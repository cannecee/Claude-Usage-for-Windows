# Claude Usage Bar

A Windows system tray app that shows your Claude Pro/Max subscription usage in real time.

![tray icon showing 5h and 7d bars](.github/preview.png)

## Features

- **Dual-bar tray icon** — 5-hour and 7-day utilization at a glance, color-coded green → yellow → red
- **Detailed popover** — per-window limits, per-model breakdown (if available from API), and live reset timers
- **Extra usage tracking** — displays USD spent vs. monthly budget with remaining balance
- **Usage history chart** — line chart for 5h / 7d / Opus usage over 1h · 6h · 1d · 7d · 30d
- **Hover to inspect** — crosshair + exact values at any point on the chart
- **Configurable polling** — 5 min / 15 min / 30 min / 1 hour presets
- **Auto-start support** — one-click Windows startup registration via `autostart.bat`

## Requirements

- Windows 10 / 11
- Python 3.8 or newer → https://python.org/downloads
- A Claude Pro or Max subscription

## Installation

```bat
# 1. Clone or download this repo
git clone https://github.com/YOUR_USERNAME/claude-usage-bar.git
cd claude-usage-bar

# 2. Install dependencies
install.bat

# 3. Run
run.bat
```

Or manually:

```bat
pip install -r requirements.txt
pythonw claude_usage_bar.py
```

## Getting your sessionKey

The app uses your browser session cookie — no API key or third-party access is involved.

1. Open **claude.ai** in your browser and sign in
2. Press **F12** → **Application** tab → **Cookies** → `https://claude.ai`
3. Find the `sessionKey` row and copy its **Value** (starts with `sk-ant-sid…`)
4. Right-click the tray icon → **Ayarlar** → paste the key → **Kaydet**

> The key is stored locally at `%USERPROFILE%\.config\claude-usage-bar\config.json` and never leaves your machine.

## Auto-start with Windows

```bat
autostart.bat
```

This adds a shortcut to your Windows Startup folder so the app launches automatically on login.

To remove it, delete the shortcut at:
```
%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Claude Usage Bar.lnk
```

## Usage history

Data is saved to `%USERPROFILE%\.config\claude-usage-bar\history.json` (up to ~2000 entries, roughly 30 days at 5-minute polling). The file is plain JSON — you can inspect or delete it at any time.

## Dependencies

| Package | Purpose |
|---------|---------|
| [curl_cffi](https://github.com/yifeikong/curl_cffi) | Browser-impersonating HTTP client |
| [pystray](https://github.com/moses-palmer/pystray) | Windows system tray icon |
| [Pillow](https://python-pillow.org/) | Tray icon rendering |

## Notes

- The app calls `claude.ai/api/organizations` and `.../usage` — the same endpoints the web UI uses. There is no official public API for usage data.
- If Claude changes their web API, the app may stop working until updated.
- The sessionKey expires when you sign out of claude.ai. If the icon shows an error, re-copy the key.

## License

MIT
