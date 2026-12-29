# Changelog

All notable changes to DeepSeek Balance Monitor are documented here.

## Python v2.5.1 (2026-12-29)

Syncs upstream Python `v2.4.2` and ports all Python-side improvements from Rust 2.x `v2.4.2` through `v2.5.1` (`rust-windows/`, `rust-linux/` and Rainmeter remain retired; keeps `v2.4.2`'s design of folding Subscriptions into Overview cards).

### Added

- **New platform families (10 families, 23 selectable entries)**:
  - **Xiaomi MiMo**: pay-as-you-go balance (`mimo`, `sk-` key, `total_available - frozen_balance`) and Token Plan (`mimo_token_plan`, `tp-` key, `quota` credit pool and UTC `period.end_at`).
  - **Kimi For Coding**: `kimi_coding_cn` / `kimi_coding_global` (legacy counter windows first, `usages.*_ratio` filling `monthly` and `monthly_code`).
  - **StepFun Step Plan**: `stepfun_plan_cn` / `stepfun_plan_global` (supports both `coding` and `token` plan families).
  - **GLM Balance**: `glm_payg_cn` / `glm_payg_global` (prefers `availableBalance`).
  - `command_code_goat` is retained as a hidden compatibility alias routing to the 4-step query.
- **Desktop widget card drag-reorder**: the Manage page adds a "Desktop widget card order" panel supporting drag-handle reordering and up/down arrow buttons across balance and subscription cards, persisted in `widget_order` and served over 18964.
- **Billing-cycle charts and manual reset day (`billing_day`) inside Overview**: keeps `v2.4.2`'s "Subscriptions folded into Overview" layout — every plan card on the 2-column Overview grid (odd trailing card stays in the left column, top-aligned) unifies returned quota windows, an independent monthly reset day (1–31, blank = infer from API), and an embedded `Canvas` bar chart toggling between current cycle and all cycles (interactive controls skip card navigation).
- **Iconized main window and quick-setup guide**: adds `src/ui/icons.py` (Pillow-rendered icons to avoid missing-glyph boxes), a 3-step setup guide when no accounts exist, direct official console links, and a compact 2-column Overview refresh bar and header.

### Fixed & Hardened

- **Merged upstream Python `v2.4.2`**: removes Rainmeter (`rainmeter-widget/`, 17654 server, packaging scripts & CI), adds the "Custom alert line" switch, applies monthly budget alerts to the preferred account too, hides monthly budget for plan accounts, sizes the API dialog from its content with localized billing-period labels and wrapped hints, darkens the default "fast" tray colour, and stops retrying failed tab builders in the background.
- **All platform clients aligned with `cc-switch`**: DeepSeek drops empty zero-balance wallets when another currency is funded; GLM Coding classifies windows by `unit` and sends bare key first with `Bearer` retry on 401; MiniMax handles `current_weekly_status == 3/2`, skips media models, prefers `api.` for Coding Plan, and returns unknown on unreadable status pages; Command Code upgrades to the 4-step `/alpha` flow; OpenCode Go falls back to `/inference/go/v1/usage` then `/zen/go/v1/usage` and drops placeholder resets at 0%; OpenRouter falls back to `/api/v1/key` on 403; CodeArts reports `used`/`cap`.
- **HTTP hardening**: `src/platforms/_http.py` adds `clean_header_token`, 1 MiB / 4 MiB body caps, `sanitize_message` (including `tp-` tokens), `json_f64`, `parse_reset_seconds`, and request-local openers.
- **Storage, config & backup hardening**: atomic temp-file + `fsync` + `os.replace` config saves (with retries); 2 MiB log rotation with newline escaping and redaction; atomic temp-dir backups and restore validation blocking active-dir or invalid keyfiles; backwards-compatible `package_history` columns (`monthly_code_percent`, `monthly_code_reset`, `primary_used`, `primary_cap`) with `PRAGMA user_version=2` (negative-bucket normalization preserved); 120 s write deduplication; `total`-based currency-isolated daily spend; `primary_window` auto-fallback for package daily usage; inline duplicate-key validation in the account dialog.
- **18964 widget server hardening**: provider version `2.5.1`, `HEATMAP_DAYS = 36`, `window_monthly_code`, `widget_order` ordering, compatibility top-level `today_spend` picking the first account with spend, loopback-only `Host` check (403), 8 KiB request limit, 5 s `/check` cooldown, and revision-keyed payload cache.
- **Overview plan card polish**: hides unreturned windows uniformly; auto-sizes countdown labels so long countdowns never clip; formats USD pools as `$x.xx` and credit pools as integers.

## Python v2.4.2 (2026-12-20)

### Changed

- **Rainmeter support removed.** The 17654 interface, its skins, build scripts and CI are gone; the desktop widget is only the Rust 2.x `dsmon2-widget`.
- **Subscriptions folded into Overview.** The separate Subscriptions tab is gone; a plan account's quota windows and today's use now expand on its Overview card.
- **Per-account alert line is now a "Custom alert line" switch** (off by default). When on, the account is judged by its own line; when off, no account line is set — no more "enter 0 for the global line".

### Fixed

- **Monthly budget**: the preferred account's budget now triggers the over-budget notification too.
- UI details: the API edit/add dialog now sizes to its content (fixes right-edge clipping and a blank tail at high DPI), plan accounts no longer show the monthly-budget field, hint wording and wrapping were tidied, and the default "fast" tray colour is slightly darker.

## Python v2.4.1 (2026-12-11)

### Added

- **Huawei Cloud CodeArts credits.** An account enters an AK and an SK on the
  Manage page (colon-separated). The request is signed locally with Huawei's
  `SDK-HMAC-SHA256` and sent straight to
  `/snap-manager/v1/statistics/plugin`, with no local proxy, environment
  variable or separate login. The subscription page shows the total, basic,
  on-demand and bonus credit buckets; the total bucket takes part in the
  package low-line alert, and the widget payload carries the same four windows.

### Changed

- **OpenCode Go's quota is read exactly.** The client first asks the Console's
  Go status endpoint (`/console/api/go/status`) for `usedMicroCents` and
  `limitMicroCents`, so its percentages keep the decimal part instead of being
  rounded to the public endpoint's integers. If that internal endpoint is
  unavailable it falls back to `/zen/go/v1/usage` unchanged. The old local
  interpolation no longer applies to OpenCode Go; Command Code GOAT keeps its
  pool model.

## Python v2.4.0 (2026-11-12)

The Python build catches up with the Rust 2.4 account-usability release while
keeping its own model: `apis[]`, a preferred account, one-hot fetching and the
Rainmeter 17654 interface stay as they were.

### Added

- **Overview page**: totals per currency and one row per account, risk first;
  a row opens the account in Manage.
- **Subscriptions page**: one card per plan account with its windows,
  remaining share and reset countdown.
- **Account-level lines and budgets**: each account can carry its own alert
  line (amount for PAYG, remaining percent for a plan), a monthly budget and an
  alert switch; the preferred account's own line overrides the global one.
- **Quiet hours**: every notification is silent inside the window (23 → 7
  crosses midnight); the judgement is skipped rather than consumed, so nothing
  is replayed afterwards.
- **Key test and duplicate check**: the account form tests a key before it is
  saved and refuses a key already stored under another account.
- **Failure handling**: consecutive failures are counted, announced once at
  three, and retried with exponential backoff capped at one hour; a manual
  refresh clears the gates.
- **Backup and restore**: one click copies the configuration, the encrypted key
  store, its key file and the history database into `backups/<stamp>/`; a
  restore is applied on the next start and keeps the replaced files as
  `.before-restore-*`.
- **Widget payload v3**: `platforms[]` carries `account_id` and
  `account_name`, each balance account carries its own `today_spend`, and an
  account with `show_in_widget: false` is left out. Rust `dsmon2-widget` reads
  this build directly. The old Rainmeter interface on 17654 is retired.

### Changed

- **The version is 2.4.0**, aligned with the Rust line.
- **The tray tooltip lists every balance account** and every plan's remaining
  share, not only the preferred one.
- **Rust 1.x (Windows/Linux) and Rainmeter are no longer maintained.** Use
  Rust 2.x for the Rust build: <https://github.com/wenyinos/DeepSeekBalanceMonitor/releases/latest>.

### Notes

- Existing behaviour is kept: `apis[]`/`api_id`, the preferred account,
  parallel/one-hot fetching, the global threshold and the daily-spend lines.
  The Rainmeter 17654 payload is retired.

## Python v2.0.3 Dev (2026-10-02)

### Added

- **GLM Coding Plan and OpenRouter platforms**: the former uses a semi-public monitoring endpoint (falling back to a bare key on 401), the latter requires a Management Key; the registry grows to 15 platforms.
- **Parallel / one-hot fetch modes** (`config.fetch_mode`): one-hot queries only the preferred API and must re-arm the poll schedule before any early return, otherwise automatic polling stops.
- **OCGo balance interpolation model**: integer weekly/monthly remaining is refined into continuous fractions (pool-ratio advance with a round-band clamp), and the dashboard chart and axis ticks follow; window labels become 周余量 / 月余量 and interpolated values display one decimal.

### Fixed

- **Balance semantics**: a negative bucket no longer counts as usable balance — `topped -0.10 + granted 6.00` now reads **6.00** instead of the API's raw sum of 5.90. The total is derived from the clamped buckets, and rows already stored with a negative bucket are normalised idempotently when the database is opened (only `topped<0 OR granted<0` is touched, so OpenRouter's cumulative top-up column is left alone).
- **Statistics**: the consumption rate and the "estimated hours left" figure read the `topped` column, so a constant top-up made the rate 0 and could even produce a negative estimate (rendered as "预计可用忙时 -0.1 小时"). Both now read `total`, so the granted balance participates, and the estimate base is clamped at 0.
- **The DeepSeek service status always reported "operational"**: the old source `status.flashcat.cloud/deepseek` is FlashDuty's OWN status page (it 302s to the root and contains no DeepSeek data), and both the component matching and the nested-incident parsing disagreed with the real page — the feature could only ever output "operational" or "unknown", never an incident. Now: dual source (the canonical `status.deepseek.com` first, FlashDuty's backend host `cn.statuspage.flashduty.com/deepseek` as fallback), a page-identity guard that reports "unknown" rather than a false "operational", proper RSC chunk decoding with bracket-matched incident extraction, API-component-only semantics, and the `docs/INTERFACES.md` section 7.4 indicator mapping (`degraded_performance` → minor, `major_outage` → critical).
- **Rate sample floor**: the shortest interval allowed to contribute to the weighted rate is now derived from the poll interval (`max(60s, half of it)`) instead of the 0.01h (36 second) magic number — a single 46-second interval carrying a 0.08 drop used to own the whole average and extrapolate to 6.26/h.
- **Automatic polling no longer stops silently after saving settings**: the balance-check cycle re-arms the next run in a `finally` block, and saving settings uses `restart_polling()` to cancel and restart atomically.
- **The refined OCGo remaining now uses round-band semantics** (`|refined − raw| ≤ 0.5`, consistent with the API's rounded integer) instead of the previous floor band, which pinned the estimate above the observed integer (864 of 1258 points drifted more than 0.5).
- **Command Code's monthly quota is derived from the window caps** (the API stopped returning `planId`), so the standard entry shows a monthly window too, the `command_code_goat` entry gains `window_pools` (14/35/70) for refining, and bonus credits no longer produce negative values.
- **The local status interface is no longer open to browsers**: the Rainmeter HTTP endpoint no longer sends `Access-Control-Allow-Origin: *` — any page open in a browser could read the local balance/subscription data and call `/check` to trigger a query (Rainmeter's WebParser does not need CORS).
- **An unreadable config is backed up first**: a `config.json` that fails to parse is now copied to `config.json.corrupt` before falling back to defaults — previously only a log line was written and any later save overwrote the original file (this happened for real on 2026-08-21).
- **Export paths expand variables**: `~` and `%VAR%` are expanded; `%USERPROFILE%\balance.csv` used to create a directory literally named `%USERPROFILE%`.
- **Quota percentages are clamped to 0–100**: `usage_percent` and `percent_remaining` for OCGo / GLM / MiniMax are clamped (aligned with `docs/INTERFACES.md` §7.3); Command Code's documented "remaining can exceed 100%" behaviour is unchanged.
- **A second launch is refused**: a single-instance lock (Windows named mutex, flock elsewhere) shows a self-closing notice and exits — two instances used to fight over the SQLite file and the tray icon image.
- **The first open of the main window no longer stalls (start-up warm-ups)**: the first `ttk.Button` whose label carries an emoji costs 0.6–0.9 s on Windows (emoji font fallback, once per process) and is now paid during start-up; an invisible `-alpha 0` window is mapped there too, moving the one-time "first Toplevel paint" cost (measured 327 ms) off the open path.
- **The dashboard no longer draws repeatedly or excessively on first open**: a canvas `<Configure>` fires once *before* the geometry manager gives it its real size, and the build's own redraw runs as well — the first open drew every chart **9 times**, 6 of them into a 1×1 canvas (creating a full set of items that were then discarded). Unsized canvases are now skipped, so only the real-size redraw draws. The balance line also drew one dot per data point (**729 canvas items** for a 30-day series, 98% of that block, while hover hit-testing reads an in-memory list and never needs them) — now evenly sampled (≤48). The three chart blocks are created one per idle tick, and the main window is mapped before its tab is built. Measured: total draw time 106 → 59 ms, line items 745 → 65, real-window first open 461 → 322 ms.

### Changed

- **SQLite uses WAL and carries indexes**: the `(api_id, timestamp)` and `timestamp` query shapes are indexed, reducing write-lock contention (the polling thread, Rainmeter, the history window and the macOS side share one file).

## Rust v1.5.0 (2026-09-16)

### Changed

- Windows settings window reworked: the four tabs (Account / General / History / Subscriptions) are now a left-hand navigation beside card pages. Four buttons pick the page and the current one is bold; each page groups its controls into bordered cards (Account: credentials, OpenCode Go, Command Code — each card title is the platform's key label; General: query and proxy cards in the left column, general and icon-appearance cards in the right). The controls, the settings they read and write, and the save/cancel behaviour are unchanged; the window is 760×680 instead of 520×720 to fit the navigation column.

### Note

- The Linux build carries no changes in this release; its version follows the shared `rust-v*` tag so the release holds both packages under one number.

## Rust v1.4.3 (2026-09-12)

### Fixed

- Both Rust implementations: Command Code monthly usage disappeared from the CLI, the Plasma widget, the Windows settings window and the Rainmeter `cc_monthly_*` fields once the API stopped returning `credits.planId`; the plan tier (and its monthly credit pool) is now inferred from the rolling window caps (5h/weekly), which identify the plan uniquely — Go 10 / GOAT 70 / Pro 80 / Max 10× 150 / Max 20× 300 / Team Pro 40 credits
- Both Rust implementations: monthly usage is `pool − credits.monthlyCredits`, clamped to the pool, so bonus credits can no longer produce a negative usage; plans whose window caps match no known tier (pay-as-you-go has no rolling windows) keep the monthly window unavailable

### Changed

- Command Code: `credits.planId` parsing and the fixed GOAT 70-credit constant are gone; the monthly window no longer requires the account to be identified as a GOAT plan

## Rust v1.4.2 (2026-09-06)

### Fixed

- Rust Linux: an unrecognized service-status component ranked highest in `status_rank`, masking real `critical` outages — the CLI/widget showed "Status Unknown" instead of "Critical Outage"; unknown now ranks lowest, matching rust-windows
- Both Rust implementations: the busy-hour consumption-rate algorithm hardcoded a 10-minute check interval when deciding whether a gap is idle; it now uses the configured `interval_minutes`, so larger intervals (e.g. 60 min) no longer have their normal polling gaps sliced as idle time, which underestimated the rate
- Rust Windows: balance history rows are deduplicated with the same 120-second window as Rust Linux; previously every check inserted a row even with an unchanged balance, bloating the database (up to ~1440 rows/day per currency at a 1-minute interval)
- Rust Windows: a corrupted `config.json` no longer silently resets all settings — the file is backed up as `config.json.corrupt` and the failure is logged
- Rust Windows: the settings dialog validates all fields before persisting any API key; previously a new DeepSeek key was written to secure storage even when interval/threshold validation failed afterwards
- Rust Windows: export paths starting with `%USERPROFILE%` are expanded; the placeholder suggested it but the raw string was used, creating a literal `%USERPROFILE%` directory
- Both Rust implementations: OpenCode Go usage percent is clamped to 0–100 (the Linux CLI could print values above 100%)
- Both Rust implementations: balance display and the low-balance threshold prefer the CNY balance when multiple currencies exist, instead of the alphabetically-first currency (a USD balance could be compared against the CNY threshold)

### Changed

- Both Rust implementations: the SQLite database now runs in WAL journal mode with a 5-second busy timeout and indexes on `timestamp` and (`currency`, `timestamp`); concurrent access (Windows UI thread vs. balance-check / OpenCode Go / Command Code / Rainmeter threads, Linux daemon vs. widget-status) no longer fails with "database is locked", and history queries use the indexes
- Rust Windows: the tray icon font is loaded once per process (thread-local cache) instead of re-reading the font file on every tray refresh; unused `ensure_config_file` removed

### Security

- Rust Windows: launching a second copy is now blocked by a named mutex — the duplicate logs the failure, shows a native message box, and exits instead of running two tray icons racing on the same icon file and database
- Rust Windows: the local Rainmeter HTTP server no longer sends `Access-Control-Allow-Origin: *`, so web pages open in the user's browser can no longer read balance/subscription data or trigger checks via CORS (Rainmeter's WebParser does not rely on CORS)

## Python v2.0.2 (2026-09-02)

### Added

- **Command Code platform** (`src/platforms/command_code.py`): `whoami` (org id, failure tolerated) then `billing/credits`, showing 5h / weekly / monthly quota; the monthly window used the plan identifier returned by the API (`credits.planId`).
- The registry, tray, Rainmeter endpoint and settings window follow (platform entry, default billing window, quota display).

### Changed

- `CONTRIBUTING.md` rewritten for the v2.0.2 Python-Windows architecture, with the version recorded as 2.0.2.

## Rust v1.4.1 (2026-09-01)

### Changed

- Linux install split by scope: the `dsmon` binary and systemd user service stay system-level (`/usr/local/bin/dsmon`, `/etc/systemd/user/dsmon.service`, installed with sudo), while the Plasma widget and its icon install under the user directory (`~/.local/share/`) so widget updates never need sudo
- The Plasma widget calls `dsmon` by its absolute path `/usr/local/bin/dsmon` so it works from the Plasma `executable` engine regardless of the session PATH
- The installer runs `systemctl --user enable --now dsmon.service` after installation (for the sudo user), so the daemon is set to auto-start on login and starts immediately
- On non-systemd distributions (e.g. OpenRC), the installer skips the systemd service file and instead writes a desktop autostart entry (`~/.config/autostart/deepseek-balance-monitor.desktop`) that starts the daemon at desktop login
- The installer detects leftover user-level files from the earlier user-only install (1.4.1-rc: `~/.local/bin/dsmon`, `~/.config/systemd/user/dsmon.service`) and offers to remove them

## Rust v1.4.0 (2026-09-01)

### Added

- Command Code quota display (Rust Windows and Rust Linux): queries `api.commandcode.ai/alpha/billing/credits` (with `orgId` from `alpha/whoami`) and reports 5h / weekly / monthly usage. Monthly is derived for GOAT plans (70 credits) and left unavailable for other plans
- Windows: the settings dialog gains a "Subscriptions" tab holding both OpenCode Go and Command Code quota groups (each with three usage progress bars and a refresh button); all API keys (DeepSeek, OpenCode Go, Command Code) are entered on the Account tab
- Linux: new `dsmon command-code` (query quota), `dsmon command-code set-key <api_key>` (store the API key), and `dsmon command-code json` (JSON output) CLI commands
- Linux: the Plasma 6 widget gains a "Subscriptions" settings page showing OpenCode Go and Command Code quota, with credentials kept on the Account page; the widget main view adds a Command Code section with three usage progress bars
- Command Code API key is stored encrypted in the `secure_settings` table under the `command_code_api_key` key, never written to config.json
- Rust Windows: the local Rainmeter `/widget-status` interface now also exposes Command Code quota fields (`cc_configured`, `cc_error`, `cc_5h/weekly/monthly_percent` and `_line`), refreshed every 10 minutes by a background thread with last-good retention on failure — an interface reserve for the upcoming Rainmeter skin integration; the contract is documented in `rainmeter-widget/PYTHON_RAINMETER_INTEGRATION.md`

## Rust v1.3.3 (2026-08-30)

### Changed

- Rust Windows migrated from native-tls (Schannel) to rustls with embedded webpki-roots, matching rust-linux: no OS certificate store is consulted, Windows 7/8.1 installs validate out of the box, and TLS 1.3 is now available on old systems; TLS-inspecting proxies or security software will fail certificate validation since only the embedded root store is trusted
- Removed `scripts/update_windows_root_certs.bat`, unnecessary after the embedded-root migration (Py-Win requires Windows 10+ anyway); README TLS sections and directory trees updated accordingly

### Fixed

- Settings window font rendering: bold group titles no longer hardcode Segoe UI, whose missing CJK glyphs caused font fallback or tofu on the Chinese UI — the heading font now follows the unified UI family with real font enumeration (Microsoft YaHei UI, falling back to Microsoft YaHei / SimSun), and a stray 9-pixel size that rendered titles smaller than body text was dropped

## Python v2.0.1 (2026-08-25)

### Added

- **Kimi (CN / Global) and StepFun (CN / Global) pay-as-you-go platforms**, mapped onto the app's three-field balance model (topped-up / granted / usable), with the currency following the platform region (CNY / USD).

### Changed

- **Package restructure**: `src/` split into `core/` (infrastructure), `platforms/` (registry and per-platform API clients), `ui/` (all tkinter UI) and `integrations/` (Rainmeter interface); shared HTTP layer `platforms/_http.py` added; `api_client.py` and `settings_dialog.py` dissolved into the new layout; `credential_store.py` replaced by `core/secure_settings.py`.
- Circular dependencies resolved: `core/paths.py` acts as a leaf to break config ↔ secure_settings/storage; `tray_app` ↔ `ui.main_window` keep a two-way lazy import.
- Audit fixes (credential reads and writes, proxy installation, logging leaf).

## Python v2.0.0 (2026-08-21)

### Added

- **Multi-platform, multi-account**: the configuration becomes an `apis[]` list plus a preferred API, with credentials encrypted per API — replacing the single-key, single-account model.
- **Unified main window** (`ui/main_window.py`): lazily built tabs, each page created on first selection, the rest pre-built one per tick; tab order is Dashboard / Manage / Settings / (developer demo).
- **Manage page** (`ui/manage_frame.py`): merges API management with the ledger table and adds a "set as preferred" button that runs the tray's full switch chain (icon, cache, main window sync).
- **Dashboard** (`ui/history_dialog.py`): balance trend line, daily-consumption heatmap / bar and hour-of-day distribution blocks, with hover tooltips and an API selector.
- **MiniMax package quota** support.

### Changed

- Architecture decoupled: circular imports broken, lazy imports promoted, i18n consolidated into the `_T` dictionary in `core/config.py`, code hygiene.
- macOS keystore / settings slimmed down to reuse the same core modules.

## Rust v1.3.2 (2026-08-14)

### Changed

- Plasma 6 widget settings redesigned to match rust-windows: a new "Account" page holds both API keys (DeepSeek and OpenCode Go) plus the OpenCode quota bars; the General page is organised into Query / General / Proxy / Icon Appearance groups; the separate "OpenCode Go" settings page is merged into Account
- Plasma widget main view redesigned: the DeepSeek section follows a four-line layout (balance, last check, API status, estimated availability) with the refresh button moved to the top-right corner refreshing DeepSeek and OpenCode together; the OpenCode section shows three usage progress bars with larger type and bars
- Font hierarchy and spacing adjusted across both sections for a clearer visual order
- Rust Windows: the local Rainmeter `/widget-status` interface now includes OpenCode Go quota fields (`og_configured`, `og_error`, `og_rolling/weekly/monthly_percent` and `_line`), refreshed every 10 minutes by a background thread with last-good retention on failure; the interface contract and Python-port guidance are documented in `rainmeter-widget/PYTHON_RAINMETER_INTEGRATION.md`

## Rust v1.3.1 (2026-08-14)

### Changed

- Windows settings window redesigned: a new "Account" tab groups the DeepSeek and OpenCode Go API keys; the Settings tab is organised into Query / General / Proxy / Icon Appearance groups with bold titles and separator lines; all controls are aligned to a consistent grid with unified label and input columns

## Rust v1.3.0 (2026-08-14)

### Changed

- OpenCode Go quota now uses the official API (`opencode.ai/zen/go/v1/usage`) with a Bearer API key, replacing the workspace-dashboard scraper (workspace ID + auth cookie)
- Credentials simplified to a single API key, stored encrypted in the `secure_settings` table under `opencode_go_api_key`, never written to config.json
- Windows: the "OpenCode Go" settings tab now takes an API key instead of workspace ID / auth cookie
- Linux: `dsmon opencode-go set-key <api_key>` stores the API key; without an argument it reads from stdin, matching `dsmon set-key`
- Plasma: the "OpenCode Go" settings page gains API key input with save (same pattern as the DeepSeek key), and the quota progress bars use `QtControls.ProgressBar` for reliable rendering

## Rust v1.2.10 (2026-08-02)

### Added

- OpenCode Go quota display (Rust Windows and Rust Linux): queries the official `opencode.ai/zen/go/v1/usage` API with a Bearer API key and reports rolling (~5h), weekly, and monthly usage as used/remaining percentages with reset time
- Windows: the settings dialog gains an "OpenCode Go" tab with an API key input and a manual refresh button
- Linux: new `dsmon opencode-go` (query quota), `dsmon opencode-go set-key <api_key>` (store the API key), and `dsmon opencode-go json` (JSON output) CLI commands
- Linux: the Plasma 6 widget adds a dedicated "OpenCode Go" settings page showing quota, read directly from `dsmon opencode-go json`
- OpenCode Go API key is stored encrypted in the `secure_settings` table under the `opencode_go_api_key` key, never written to config.json

## Rust v1.2.6 (2026-06-08)

### Changed

- Consumption rate algorithm upgraded to busy-hour slicing (ported from Python v1.2.7): filters long idle gaps and flat periods; returns hourly rate instead of daily average
- Unified display format across all platforms:
  - Chinese: `📊 忙时消耗 0.06/小时 | 预计可用 28 天 4 小时`
  - English: `📊 Busy: 0.06/hr | Est. 28d 4h remaining`
- Updated `ConsumptionRate` struct: `daily_rate` → `hourly_rate`, `hours_left` → `busy_hours_left`
- Updated demo mode to use new rate fields
- Plasma widget updated to display hourly consumption rate

### Platform-Specific

- **Rust Windows**: Added `estimated_line` field to Rainmeter widget-status interface
- **Rust Linux**: Removed `estimated_line` (not needed for Plasma widget; uses `consumption_rate` field directly)

## Python v1.2.7 (2026-05-28)

### Fixed

- Fixed tkinter+pystray dual event-loop deadlock freezing the tray icon when settings/history dialogs were open

### Changed

- Consumption rate switched to busy-hour slicing algorithm: long idle gaps and flat periods are filtered out; displayed as hourly rate instead of daily average

## Python v1.2.6 (2026-05-13)

### Fixed

- Fixed connection refused and exit failure when system proxy (Clash etc.) goes down: empty `ProxyHandler` blocks system proxy, `socket.setdefaulttimeout` global fallback
- Fixed DNS resolution timeout blocking on network loss: global socket timeout + exit flag checks
- Fixed potential `cancel_timer` deadlock preventing `icon.stop()`: `icon.stop()` now runs before cleanup
- Removed API key `demo` trigger for dev mode: Python uses `--demo` CLI flag only

## Python v1.2.5 (2026-05-13)

### Added

- Developer Demo mode update: mock history data generated on startup; developer panel gains custom consumption rate & estimated hours display
- Custom icon colour live preview with hex validation on save
- History date filter with `YYYYMMDD` format query

### Changed

- History viewer extracted to `src/history_dialog.py`
- Tray notification and history page rate/time/prefix bilingual strings fully extracted to i18n keys

### Fixed

- Fixed settings "Enable proxy" off calling `install_proxy("")` with empty `ProxyHandler` overriding system proxy

## Rust v1.2.5 (2026-05-12)

### Added

- Standalone Plasma widget release asset: `deepseek-balance-monitor-*-plasmoid.plasmoid`
- Linux release tarballs now include the same Plasma widget package under `plasmoid/`
- Linux release assets include `checksums.txt` for tarball verification

### Changed

- Plasma widget display now follows the Rainmeter layout: balance line, relative last-check time, API service status, and estimated remaining time
- Plasma widget language settings now sync `cfg_language` back to `ui_language`, so English/Chinese selection survives Plasma restarts
- Low-balance display colour now takes priority over API-degraded colour, matching Rainmeter accent rules
- Rust Linux and Rust Windows service-status checks now use the FlashDuty-backed DeepSeek status page
- Consumption estimates use topped-balance history over a 7-day window, with retention-period fallback when needed
- Proxy settings now include an explicit enable toggle while preserving the proxy address when disabled

### Fixed

- Fixed Linux Plasma language changes appearing to reset after restarting `plasmashell`
- Fixed removed DeepSeek status REST API usage in Rust ports
- Fixed Windows settings title/footer behaviour to match the v1.2 settings design

## Python v1.2.2 (2026-05-12)

### Fixed

- Emergency migration of API service status monitoring to FlashDuty endpoint after DeepSeek replaced the underlying status page

## Python v1.2.1 (2026-05-12)

### Added

- Rainmeter local HTTP status interface on `127.0.0.1:17654`, auto-starts with the app, toggleable in settings
- Rainmeter `.rmskin` packaging script; CI auto-builds alongside EXE
- Rainmeter 2x high-DPI skin variants (ZH/EN)

### Changed

- API key storage unified to Fernet + SQLite, with legacy fallback; save_config() clears plaintext automatically
- Proxy now a checkbox toggle + address input; address is preserved when disabled
- Settings title simplified to `⚙️ Settings`, footer balance/last-check rows removed, version & contributor info shown
- Consumption rate restored to topped-balance with 7-day window and weighted average, plus retention fallback

## Rust v1.2 (2026-05-11)

### Added

- Rust Windows and Rust Linux versioned as `1.2.0`
- SQLite `secure_settings` encrypted API key storage (Rust Windows / Linux)
- Auto-migration from legacy plaintext `config.json.api_key` to encrypted storage
- Rust demo mode: save `demo` as the API key, data stored in isolated `demo_mode_balance` table
- Rust Linux `dsmon set-key` command for encrypted API key updates
- Rust Linux `dsmon set <field> <value>` command for single-field config updates
- Rust Linux installer prompts for API key on first launch when none is configured
- Rust Linux `uninstall.sh` script (preserves Plasma widget)
- Plasma 6 widget liquid-glass view with balance, last check, service status, estimated availability, refresh control, and emoji status text
- Rainmeter desktop widget via local `127.0.0.1:17654` interface; Rust Windows currently provides the interface
- GitHub Actions `.rmskin` packaging via `rmskin-builder`

### Changed

- Rust Linux daemon reloads config on each poll cycle; CLI changes take effect immediately
- Rust Linux CLI output is English-only, no desktop notifications
- Rust Windows opens settings dialog on first launch when no API key is configured
- Rust Windows/Linux separate `ui_language` (GUI) from `language` (CLI, fixed English)
- Rust CSV exports default to user home directory with date-suffixed filenames
- Rust demo data stays out of the real `balance_history` table
- Plasma widget settings use `dsmon set` command

## Python v1.2 (2026-05-11)

### Added

- Custom icon themes: 5 presets (Default / High Contrast / Bright / Dark Mode / Monochrome) + custom hex colours + icon stroke toggle
- History viewer: paginated table + trend chart + consumption rate analysis, with CSV export
- Consumption rate estimation: topped-balance weighted average, shown in balance notification and history viewer
- Demo mode: `--demo` flag with developer tools panel
- HTTP proxy support
- API key stored in Windows Credential Manager, config.json relegated to migration fallback
- MacOS WebView settings UI
- Unit test coverage for core API parsing and state transitions

### Changed

- Balance notification: emoji-prefixed lines, relative last-check time, service status repositioned
- API service status recorded alongside each balance history entry
- Settings, history, and dev tools share one Tk root window; history and dev tools support singleton raise-to-front
- Settings footer shows version, contributor credits, and project link
- MacOS build script adds DMG packaging

## Rust v1.1 (2026-05-10)

### Added

- Rust Windows native tray app, Win7+ support
- Rust Linux CLI + KDE Plasma 6 widget
- Rust history features: chart, days/currency filters, CSV export, `dsmon history` CLI
- Plasma widget daemon start/stop with command-error notifications
- Windows 7/8.1 root certificate update helper script

### Fixed

- Repaired Plasma widget configuration pages
- Added app icon to Rust Windows builds

## Python v1.1 (2026-05-10)

### Added

- API service status polling (`status.deepseek.com`); warm gray tray icon when degraded, independent status-change notifications
- "Top Up" tray menu item linking to `platform.deepseek.com/top_up`
- SQLite balance history storage with configurable log/record retention (default 30 days)
- Community port: Python MacOS app with Keychain encryption
- CONTRIBUTING.md for community porters
- GitHub Actions auto-build and attach EXE to releases

### Changed

- Low balance alerts: three modes (never / always / once per drop), default once
- Balance notification redesign: fixed title, inline breakdown, always-visible service status
- Settings validates numeric input ranges on save and warns on invalid values
- Replaced `requests` with stdlib `urllib.request`

## Rust v1.0.1 (2026-05-09)

Internal dev versions: Windows v0.1.0/v0.1.1, Linux v0.2.0

### Added

- Initial Rust Windows native build
- GitHub Actions Rust Windows release artifact workflow
- Rust Windows build documentation
- Merged Rust Windows port with upstream Python main
- Initial Rust Linux `dsmon` release build
- Linux packaging groundwork for command-line balance checks

### Fixed

- Hardened Rust Windows startup build behaviour
- Rust workflow tag trigger changed to `rust-v*` to avoid collision with Python tags
- Updated Rust port sync documentation

## Python v1.0.1 (2026-05-09)

### Changed

- Reorganized repository into `src/` and `scripts/`
- Deprecated currency selection (each account maps to a single fixed currency)
- Settings dialog behaviour improvements
- API key character encoding hardening
- Icon colour and alert toggle refinements
- README updates: direct download as recommended path, optimized preview images
- Code audit and formatting cleanup

## Python v1.0.0 (2026-05-06)

### Added

- Initial public Python Windows tray app release
- Periodic DeepSeek balance checks
- Low-balance alerts
- Settings dialog (API key, interval, threshold, language, auto-start)
- Tray icon rendering
- Windows executable build scripts
