# Bambu Watch

**Download:** [bambu_watch_multi_kit.zip](https://github.com/dimarik664422/bambu-watch/releases/latest)

Monitor multiple Bambu Lab printers over the local network and send print progress + camera frames to Telegram.

## Features

- Multiple printers in one config/watcher; one thread per printer.
- Reports per print: start + N intermediate frames + finish, evenly spaced (default 12 total).
- Pause / resume / failure notifications, per-printer state survives PC restarts.
- Camera:
  - X2D / X1 / H2 / P2S: RTSPS on port 322 (uses ffmpeg).
  - P1S / P1P / A1: JPEG over TLS on port 6000 (built in, no ffmpeg needed).
- Telegram delivery modes: direct, VPN, local HTTP proxy, or Cloudflare relay.
- Windows kit: `install.bat` bootstraps Python, installs dependencies and ffmpeg, checks every printer, and registers autostart. Runs silently via `pythonw` + `start_hidden.vbs`.
- Installer and reports support English and Russian.

## Camera examples

| Telegram report (X2D) | Camera frame (P1S) |
|---|---|
| ![Telegram report](docs/telegram_report.jpg) | ![P1S camera](docs/p1s_camera.jpg) |

## Requirements

- Windows 10/11 (Linux/macOS work too; configure autostart manually).
- Bambu Lab printer(s) in LAN Only mode with Developer Mode enabled.
- Camera: LAN Only Liveview enabled where applicable (X2D/X1/H2/P2S).
- Windows: Python is installed automatically by `install.bat` if missing.
- Printer LAN Access Code; serial for P1S/P1P/A1 (needed for `pushall` while idle).

## Install

1. Extract the archive into a folder without spaces or Cyrillic, e.g. `C:\bambu_watch`.
2. Run `install.bat`.
3. Choose language.
4. Choose Telegram mode:
   1. Direct
   2. VPN (connect VPN first, then enter token/chat id)
   3. Local HTTP proxy
   4. Cloudflare relay (bot token stays in Worker secrets; only relay URL + chat id are stored locally)
5. Enter printer details; answer `y`/`n` to "Add another printer?".
6. The installer verifies Telegram, status and a camera frame for each printer and registers autostart.

## Telegram relay (for networks blocking api.telegram.org)

Deploy `relay_worker.js` on Cloudflare Workers:

1. Create a Worker and paste the file contents.
2. Add secrets: `BOT_TOKEN` (your bot token) and `RELAY_TOKEN` (any long random string).
3. Copy the Worker URL, e.g. `https://tg-relay.username.workers.dev`.
4. In the installer choose mode 4 and paste `https://...workers.dev/?token=RELAY_TOKEN`.

## Commands

```text
python bambu_watch.py                 # run watcher
python bambu_watch.py --test          # send Telegram test message
python bambu_watch.py --status        # status of all printers
python bambu_watch.py --status --printer=p1
python bambu_watch.py --snap          # one frame from each printer
python bambu_watch.py --plan          # report schedule for current print
python bambu_watch.py --diag          # Telegram connectivity diagnostics
```

## config.json

`config.json` is created by the installer and is **not** part of the repository. See `config.example.json` for the schema. Do not commit real tokens, access codes, serials or chat IDs.

## License

MIT — see `LICENSE`. Author: [dimarik664422](https://github.com/dimarik664422).
