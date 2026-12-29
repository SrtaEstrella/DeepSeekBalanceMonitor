# DeepSeek Balance Monitor

A Windows tray app that periodically queries the DeepSeek API for account balance and alerts on low balance.

[中文版](README_zh.md)

![preview](assets/preview.png)

![Desktop widget preview](assets/preview_widget.png)

The desktop widget (Rust 2.x `dsmon2-widget`, 2.4.0+) reads this Python build over the local 18964 contract.

[Mac WebView screenshots](assets/webview%20screenshots/) — menu bar, settings UI, history chart, light theme

> **Version note**
>
> - The original Rust 1.x Windows and Linux builds (`rust-windows/`, `rust-linux/`, Plasma 6 widget) are **no longer maintained**; their download and build instructions have been withdrawn.
> - For a Rust build, use **Rust 2.x**: <https://github.com/wenyinos/DeepSeekBalanceMonitor/releases/latest>

---

## Current Version Highlights

- **Python v2.5.1 (synced with upstream v2.4.2 & Rust 2.x v2.4.2–v2.5.1)**:
  - **10 families, 23 platforms**: adds Xiaomi MiMo (balance / Token Plan), Kimi For Coding (CN / Global), StepFun Step Plan (CN / Global), and GLM Balance (CN / Global); aligns DeepSeek, GLM Coding, MiniMax, Command Code (4-step `/alpha` flow), OpenCode Go (`/inference/go/v1/usage` fallback), OpenRouter (403 `/key` fallback), and CodeArts (`used`/`cap`).
  - **Desktop widget drag-reorder**: the Manage page adds a "Desktop widget card order" panel with drag handles and up/down buttons across balance and subscription cards, synced via `widget_order`; the 18964 server adds `HEATMAP_DAYS = 36`, `window_monthly_code`, loopback `Host` check, 8 KiB request cap, 5 s `/check` cooldown, and caching.
  - **Main window UI upgrade**: unified 2-column subscription cards (an odd trailing card stays in the left column) with embedded `Canvas` billing-cycle charts, per-account reset day (`billing_day`), and non-clipping countdowns; Pillow icons, 3-step setup guide, direct console links, inline duplicate-key validation, and a 2-column Overview page with multi-window bars.
  - **Hardening**: request-local HTTP openers, `clean_header_token`, 1 MiB / 4 MiB body caps, `tp-` redaction; atomic config writes, 2 MiB log rotation, atomic backups and restore validation; backwards-compatible `package_history` columns (`user_version=2`), 120 s deduplication, and `total`-based currency-isolated spend.
- **Python v2.4.2**: removed Rainmeter support (`rainmeter-widget/`, 17654 server, scripts & CI); added the "Custom alert line" switch, preferred-account monthly budget alerts, content-sized API dialog with localized billing-period labels, darker default "fast" tray colour, and stopped retrying failed tab builders.

<details>
<summary>Older highlights (v2.4.1 and earlier)</summary>

- OpenCode Go exact quota (Python v2.4.1): exact meters from `/console/api/go/status` (`usedMicroCents` / `limitMicroCents`), falling back to public endpoint integers.
- Huawei Cloud CodeArts (Python v2.4.1): AK/SK pair signed locally with `SDK-HMAC-SHA256` for total, basic, on-demand and bonus credit buckets.
- Account usability (Python v2.4.0): Overview and Subscriptions pages; per-account alert line, monthly budget and alert switch; quiet hours; key test and duplicate refusal; exponential backoff; backup and restore.
- The widget contract is v3: `platforms[]` carries `account_id`, `account_name` and each account's own `today_spend`, and an account can be hidden from the panel. The Rust 2.x `dsmon2-widget` reads this build directly.
- DeepSeek service status is parsed from a dual source: the official status page `status.deepseek.com` first, falling back to FlashDuty's backend host; this also fixes a long-standing bug where an outage was never reported.
- Balance and statistics semantics (Python v2.4.0): negative buckets clamp to 0 and the total is derived from the clamped buckets; consumption rate and estimated-hours read the total column and clamp the base at 0.
- Hardening and performance (Python v2.4.0): the local status endpoint is no longer open to browsers, a second launch is refused, an unreadable config is backed up as `config.json.corrupt`, export paths expand `~`/`%VAR%`, quota percentages clamp to 0–100, and the main window no longer stalls on first open.
- Custom icon themes, paginated history viewer with CSV export, HTTP proxy, demo mode (`--demo`), and encrypted key storage (Fernet + SQLite on Py-Win, Keychain on Py-Mac).

</details>

## Features

- **Tray icon with balance** — Balance shown as a number on a coloured rounded rectangle. Teal (OK), red (low balance), warm gray (API service degraded), gray (no data yet). 5 customisable themes + custom hex colours.
- **Low balance notification** — Three modes: never, always, or once per drop (default). The icon turns red regardless.
- **Balance details** — Left-click the icon to see balance (emoji-prefixed), consumption rate, API service status, and relative last-check time.
- **History viewer** — Paginated table of all balance records with interactive trend chart and consumption rate analysis. CSV export.
- **Settings** — API key (Fernet + SQLite encrypted storage), check interval, alert threshold, alert mode, icon theme, proxy, and more.
- **10 families, 23 platforms** — DeepSeek, OpenCode Go, Command Code, Huawei CodeArts, GLM (Coding / Balance), Kimi (Balance / For Coding), MiniMax (Token / Coding), StepFun (Balance / Step Plan), Xiaomi MiMo (Balance / Token Plan), OpenRouter.
- **Demo mode** — `--demo` flag for testing without an API key, with a developer tools panel.
- **Desktop widget** — Windows uses the Rust 2.x `dsmon2-widget` (see the version note above).
- **Community ports** — Py-Mac (Keychain-secured, WebView settings UI).

### Notification Previews

**Normal balance view:**

> DeepSeek Balance:  
> 💰 12.34 CNY (Topped 10.00, Granted 2.34)  
> 📊 Busy: 0.06/hr  |  Est. 28d 4h remaining  
> 📡 DeepSeek API Status: 🟢 All Systems Operational  
> 🕐 Last Check: 5 min ago

**Low balance alert:**

> ⚠ DeepSeek Low Balance  
> Balance is only 0.50, below your alert threshold of 1.00.  
> Please top up!

## Getting Started

### Direct Download

Grab the latest files from [Releases](https://github.com/SrtaEstrella/DeepSeekBalanceMonitor/releases). Python builds use `DeepSeekBalanceMonitor.exe`. Release builds do not require Python.

For a Rust build (Windows / Linux), use **Rust 2.x**: <https://github.com/wenyinos/DeepSeekBalanceMonitor/releases/latest>.

### Desktop Widget (Windows)

The Python build serves the widget contract on `127.0.0.1:18964` (version 3). The Windows desktop widget is a separate program: download `deepseek-balance-monitor-widget-2.5.1-windows-x64.msi` (or the `arm64` package) from <https://github.com/wenyinos/DeepSeekBalanceMonitor/releases/latest>, install it and start `dsmon2-widget`; it reads this build directly (card order can be drag-reordered on the Manage page).

**Compatibility:** only the 2.4.0 widget (and later) speaks contract v3. The older Rust widget (2.3 and earlier) speaks v2 and refuses a v3 payload, so it cannot be paired with this Python build.

### Requirements

Direct downloads (`.exe`, `.tar.gz`, `.dmg`) require no additional runtimes.

- Py-Win: Windows 10+
- Py-Mac: MacOS 10.14+

Building from source additionally requires Python 3.10+ (Py-Win, Py-Mac).

### Run from Source (Python)

Requires Python 3.10+.

```bash
pip install -r requirements.txt
python main.py
```

### Build from Source

**Python (PyInstaller):**

```bash
pip install pyinstaller
scripts\build_exe.bat
```

Builds `dist\DeepSeekBalanceMonitor.exe`. GitHub Actions auto-builds and attaches the EXE to each release.

**MacOS (`src/mac/`):**

```bash
cd src/mac
pip install -r requirements.txt
bash ../scripts/build_mac.sh
```

### Python builds

| | Python Windows | Python MacOS |
|---|---|---|
| Runtime | Python + pystray + Tkinter | Python + rumps + webview |
| Min OS | Windows 10+ | MacOS 10.14+ |
| First launch (no key) | Opens settings dialog | Opens settings window |
| Auto-start | Registry Run key | Login items |
| API key storage | Fernet + SQLite | MacOS Keychain |

## Project Structure

```
DeepSeekBalance/
├── src/                       # Application package
│   ├── config.py
│   ├── api_client.py
│   ├── icon_renderer.py
│   ├── app_state.py
│   ├── settings_dialog.py
│   ├── tray_app.py
│   ├── credential_store.py
│   ├── secure_settings.py
│   └── storage.py
├── src/mac/                    # Native MacOS port
│   ├── main.py
│   ├── settings.py
│   └── keystore.py
├── scripts/                    # Build & utility scripts
│   ├── build_exe.bat
│   ├── build_mac.sh
│   ├── setup.bat
│   ├── run_silent.vbs
│   └── demo.vbs
├── assets/                     # Icons, previews, fonts
│   ├── app.ico
│   ├── AppIcon.icns / .png
│   ├── preview.png / preview_zh.png
│   └── font/
├── main.py
├── requirements.txt
└── README.md
```

## Configuration

Windows builds store settings in `%APPDATA%\DeepSeek Balance Monitor\config.json`:

```json
{
  "interval_minutes": 10,
  "threshold_yuan": 1.0,
  "language": "zh",
  "alert_mode": "once",
  "api_alert_enabled": true,
  "retention_days": 30,
  "theme": "default",
  "icon_stroke": false,
  "http_proxy": "",
  "auto_start": false
}
```

API keys are never written to this file. Python Windows uses Fernet + SQLite encryption, Python MacOS uses Keychain.

Windows logs are written to `%APPDATA%\DeepSeek Balance Monitor\app.log`.

Balance history is stored in a local SQLite database and uses the same `retention_days` setting as log cleanup. The History page supports days/currency filters, trend summary, chart, and CSV export.

## Tray Menu

| Action | Trigger |
|---|---|
| View Balance | Left-click the icon, or Right-click → View Balance |
| Check Now | Right-click → Check Now |
| Top Up | Right-click → Top Up |
| History | Right-click → History |
| Settings | Right-click → Settings |
| Quit | Right-click → Quit |

## Icon Colours

| Colour | Meaning |
|---|---|
| Teal | Balance is above the alert threshold |
| Red | Balance is below threshold, or an API error occurred |
| Warm gray | API service is degraded (balance data may be stale) |
| Gray | First check not yet completed, or no API key configured |

Colours are customisable via 5 presets or custom hex values in the settings dialog.

## Changelog

[CHANGELOG.md](CHANGELOG.md)

## License

MIT
