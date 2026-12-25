#!/usr/bin/env python3
"""Bambu Watch installer (multi-printer) — RU / EN.

Installs paho-mqtt and ffmpeg, asks for Telegram mode + credentials, then
collects any number of printers in a loop and writes config.json.

Run from install.bat (Windows); works on Linux/macOS too (no registry autostart).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
CONFIG = BASE / "config.json"
FFMPEG_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
IS_WIN = os.name == "nt"
LANG = "en"


def L(ru: str, en: str) -> str:
    return ru if LANG == "ru" else en


def say(msg: str = "") -> None:
    print(msg, flush=True)


def console_utf8() -> None:
    if os.name == "nt":
        try:
            os.system("chcp 65001 > nul")
        except Exception:  # noqa: BLE001
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass


def head(msg: str) -> None:
    say()
    say("=" * 62)
    say(msg)
    say("=" * 62)


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    kw.setdefault("encoding", "utf-8")
    kw.setdefault("errors", "replace")
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def out_text(res: subprocess.CompletedProcess) -> str:
    parts = [res.stdout or "", res.stderr or ""]
    return "\n".join(p.strip() for p in parts if p and p.strip()).strip()


def choose_language() -> str:
    say("Select language / Выберите язык:")
    say("  1) English")
    say("  2) Русский")
    while True:
        val = input("Language / Язык [1/2]: ").strip()
        if val in ("1", "en", "english"):
            return "en"
        if val in ("2", "ru", "рус", "русский"):
            return "ru"
        say("  Enter 1 or 2 / Введите 1 или 2")


# ------------------------------------------------------------------ ffmpeg ---

def install_ffmpeg() -> bool:
    if (BASE / "ffmpeg.exe").exists() or shutil.which("ffmpeg"):
        say(L("ffmpeg: уже есть", "ffmpeg: already present"))
        return True
    say(L("ffmpeg: скачиваю (~30 МБ)...", "ffmpeg: downloading (~30 MB)..."))
    tmp = Path(tempfile.gettempdir()) / "ffmpeg_essentials.zip"
    try:
        req = urllib.request.Request(FFMPEG_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as fh:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while chunk := resp.read(1 << 20):
                fh.write(chunk)
                done += len(chunk)
                if total:
                    print(f"\r  {done * 100 // total}% ({done // 1048576} MB)", end="", flush=True)
        say()
    except Exception as exc:  # noqa: BLE001
        say(L(f"  не удалось скачать: {exc}", f"  download failed: {exc}"))
        return False

    say(L("ffmpeg: распаковываю...", "ffmpeg: extracting..."))
    try:
        with zipfile.ZipFile(tmp) as z:
            member = next((n for n in z.namelist()
                           if n.endswith("bin/ffmpeg.exe") or n.endswith("bin/ffmpeg")), None)
            if not member:
                say(L("  в архиве нет ffmpeg.exe", "  ffmpeg.exe not found in archive"))
                return False
            with z.open(member) as src, open(BASE / Path(member).name, "wb") as dst:
                shutil.copyfileobj(src, dst)
        say(L(f"ffmpeg: готов ({Path(member).name})", f"ffmpeg: ready ({Path(member).name})"))
        return True
    except Exception as exc:  # noqa: BLE001
        say(L(f"  ошибка распаковки: {exc}", f"  extraction error: {exc}"))
        return False
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------- paho-mqtt ---

def install_paho() -> bool:
    try:
        import paho.mqtt.client  # noqa: F401
        say(L("paho-mqtt: уже есть", "paho-mqtt: already present"))
        return True
    except ImportError:
        pass
    say(L("paho-mqtt: устанавливаю...", "paho-mqtt: installing..."))
    res = run([sys.executable, "-m", "pip", "install", "--upgrade", "--quiet", "paho-mqtt"])
    if res.returncode != 0:
        say(res.stdout[-800:])
        say(res.stderr[-800:])
        return False
    say(L("paho-mqtt: готов", "paho-mqtt: ready"))
    return True


# -------------------------------------------------------------------- input ---

def ask(label: str, default: str = "", validate=None, allow_empty: bool = False) -> str:
    while True:
        suffix = f" [{default}]" if default else ""
        val = input(f"{label}{suffix}: ").strip() or default
        if not val:
            if allow_empty:
                return ""
            say(L("  нужно значение", "  a value is required"))
            continue
        if validate:
            err = validate(val)
            if err:
                say(f"  {err}")
                continue
        return val


def ask_yes_no(label: str, default: bool = True) -> bool:
    """y/n in any keyboard layout (Russian layout: y=н, n=т)."""
    d = "y" if default else "n"
    while True:
        val = input(f"{label} [y/n, Enter={d}]: ").strip().lower()
        if not val:
            return default
        if val in ("y", "yes", "1", "н", "да"):
            return True
        if val in ("n", "no", "0", "т", "нет"):
            return False
        say(L("  введи y или n", "  please answer y or n"))


def v_ip(v: str) -> str | None:
    parts = v.split(".")
    if len(parts) != 4 or not all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
        return L("похоже на неверный IP (пример: 192.168.1.50)",
                 "that does not look like an IP (example: 192.168.1.50)")
    return None


def v_serial(v: str) -> str | None:
    if not re.fullmatch(r"[A-Za-z0-9]{10,20}", v):
        return L("серийник — 10-20 букв/цифр без пробелов (пример: 01S00A123456789). Можно просто Enter — определится сам",
                 "serial is 10-20 letters/digits (example: 01S00A123456789). Press Enter to auto-detect")
    return None


def v_code(v: str) -> str | None:
    if not re.fullmatch(r"[A-Za-z0-9]{8}", v):
        return L("LAN Access Code — ровно 8 символов", "LAN Access Code must be exactly 8 characters")
    return None


def v_bot_token(v: str) -> str | None:
    if not re.fullmatch(r"\d{6,12}:[A-Za-z0-9_-]{30,}", v):
        return L("токен бота выглядит как 1234567890:AA... (получить у @BotFather)",
                 "bot token looks like 1234567890:AA... (get it from @BotFather)")
    return None


def v_chat_id(v: str) -> str | None:
    if not re.fullmatch(r"-?\d{5,}", v):
        return L("chat_id — число (например 123456789; у групп минус в начале)",
                 "chat_id must be a number (e.g. 123456789; groups start with -)")
    return None


def v_url(v: str, what: str = "URL") -> str | None:
    if not re.match(r"https?://", v):
        return L(f"{what} должен начинаться с http:// или https://",
                 f"{what} must start with http:// or https://")
    return None


def detect_telegram_mode(cfg: dict) -> str:
    if (cfg.get("relay") or "").strip():
        return "relay"
    if (cfg.get("proxy") or "").strip():
        return "proxy"
    if cfg.get("bot_token") and cfg.get("chat_id"):
        return "direct"
    return ""


def configure_telegram(cfg: dict) -> None:
    head(L("TELEGRAM (один раз для всех принтеров)", "TELEGRAM (once for all printers)"))
    mode = detect_telegram_mode(cfg)
    names = {
        "direct": L("напрямую", "direct"),
        "proxy": L("через локальный прокси", "through a local proxy"),
        "relay": L("через Cloudflare-релей", "through a Cloudflare relay"),
        "vpn": L("через VPN", "through VPN"),
    }
    if mode:
        chat = f", chat_id {cfg.get('chat_id')}" if cfg.get("chat_id") else ""
        say(L(f"Сейчас: {names.get(mode, mode)}{chat}",
              f"Current: {names.get(mode, mode)}{chat}"))
        if not ask_yes_no(L("Изменить настройки Telegram?", "Change Telegram settings?"), default=False):
            cfg.setdefault("telegram_mode", mode)
            return
    else:
        say(L("Telegram ещё не настроен.", "Telegram is not configured yet."))

    say("")
    say(L("Как отправлять отчёты?", "How should reports be sent?"))
    say(L("  1) Напрямую — Telegram открывается без VPN",
          "  1) Direct — api.telegram.org works without VPN"))
    say(L("  2) Через VPN — сначала подними VPN/обход, потом введи токен бота и chat_id",
          "  2) Through VPN — connect VPN first, then enter bot token and chat_id"))
    say(L("  3) Через локальный прокси — укажи http://... и токен бота",
          "  3) Local HTTP proxy — enter http://... plus bot token"))
    say(L("  4) Через Cloudflare-релей — токен бота лежит в секрете Worker, локально не нужен",
          "  4) Cloudflare relay — bot token stays in the Worker secret, not stored locally"))
    default_choice = {"relay": "4", "proxy": "3", "direct": "1"}.get(mode, "1")
    choice = ask(L("Режим [1-4]", "Mode [1-4]"), default_choice)
    while choice not in ("1", "2", "3", "4"):
        say(L("  введи 1, 2, 3 или 4", "  enter 1, 2, 3 or 4"))
        choice = ask(L("Режим [1-4]", "Mode [1-4]"), default_choice)

    cfg["telegram_mode"] = {"1": "direct", "2": "vpn", "3": "proxy", "4": "relay"}[choice]
    cfg["proxy"] = ""
    cfg["relay"] = ""
    cfg["language"] = LANG

    if choice in ("1", "2"):
        if choice == "2":
            say("")
            say(L("Подними VPN/обход на этом ПК (или на роутере), затем продолжим.",
                  "Connect your VPN/tunnel on this PC (or router), then continue."))
            input(L("Когда VPN/обход уже работает — нажми Enter... ",
                    "Press Enter once the VPN/tunnel is up... "))
        cfg["bot_token"] = ask(L("Bot token (токен бота)", "Bot token"), cfg.get("bot_token", ""), v_bot_token)
        cfg["chat_id"] = ask("Chat ID", str(cfg.get("chat_id", "")), v_chat_id)
    elif choice == "3":
        cfg["proxy"] = ask(L("Прокси (http://хост:порт)", "Proxy (http://host:port)"), cfg.get("proxy", ""),
                           lambda v: v_url(v, L("прокси", "proxy")))
        cfg["bot_token"] = ask(L("Bot token (токен бота)", "Bot token"), cfg.get("bot_token", ""), v_bot_token)
        cfg["chat_id"] = ask("Chat ID", str(cfg.get("chat_id", "")), v_chat_id)
    else:
        say("")
        say(L("Сначала разверни relay_worker.js на Cloudflare (инструкция в начале файла),",
              "Deploy relay_worker.js on Cloudflare first (instructions at the top of the file),"))
        say(L("добавь секреты BOT_TOKEN и RELAY_TOKEN, потом вставь адрес воркера с ?token=...",
              "add secrets BOT_TOKEN and RELAY_TOKEN, then paste the Worker URL with ?token=..."))
        cfg["relay"] = ask("Relay URL", cfg.get("relay", ""), lambda v: v_url(v, "relay URL"))
        cfg["chat_id"] = ask("Chat ID", str(cfg.get("chat_id", "")), v_chat_id)
        cfg["bot_token"] = ""            # in relay mode the bot token lives in Cloudflare
    say(L(f"Telegram: режим {names.get(cfg['telegram_mode'], cfg['telegram_mode'])}.",
          f"Telegram: mode {names.get(cfg['telegram_mode'], cfg['telegram_mode'])}."))


# ------------------------------------------------------------- autostart ---

def enable_autostart() -> None:
    script = BASE / "bambu_watch.py"
    if not IS_WIN:
        say(L("Автозапуск: на этой ОС настрой вручную (systemd/launchd) — пропускаю.",
              "Autostart: set it up manually on this OS (systemd/launchd) — skipping."))
        return
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = pyw if pyw.exists() else Path(sys.executable)
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                             winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, "BambuWatch", 0, winreg.REG_SZ, f'"{exe}" "{script}"')
        winreg.CloseKey(key)
        say(L(f"Автозапуск: включён ({exe.name})", f"Autostart: enabled ({exe.name})"))
    except Exception as exc:  # noqa: BLE001
        say(L(f"Автозапуск не включился ({exc}). Можно вручную: положи start_bambu_watch.bat в shell:startup",
              f"Autostart failed ({exc}). Manually: put a shortcut to start_bambu_watch.bat in shell:startup"))


# --------------------------------------------------------------------- main ---

def main() -> None:
    global LANG
    console_utf8()
    LANG = choose_language()
    head(L("УСТАНОВКА: Bambu Watch (несколько принтеров) -> Telegram",
           "SETUP: Bambu Watch (multiple printers) -> Telegram"))
    say(L(f"Папка: {BASE}", f"Folder: {BASE}"))

    cfg = {}
    if CONFIG.exists():
        try:
            cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            cfg = {}

    configure_telegram(cfg)

    install_paho()
    ff = install_ffmpeg()

    # Drafts from an old config.json: new "printers" list or one legacy printer.
    drafts = [dict(x) for x in (cfg.get("printers") or []) if isinstance(x, dict) and x.get("printer_ip")]
    if not drafts and cfg.get("printer_ip"):
        drafts = [{
            "printer_ip": cfg.get("printer_ip"),
            "serial": cfg.get("serial", ""),
            "access_code": cfg.get("access_code", ""),
            "mqtt_port": cfg.get("mqtt_port", 8883),
            "camera_port": cfg.get("camera_port", 322),
            "name": "",
        }]

    head(L("ДАННЫЕ ПРИНТЕРОВ (экран принтера: Settings -> Network)",
           "PRINTERS (printer screen: Settings -> Network)"))
    say(L("IP и код доступа обязательны.",
          "IP and LAN Access Code are required."))
    say(L("Серийник: для X2D можно оставить пустым (скрипт узнает сам),",
          "Serial: for X2D you may leave it empty (auto-detected),"))
    say(L("для P1S/X1 серийник ОБЯЗАТЕЛЕН — иначе спящий принтер не ответит.",
          "for P1S/X1 the serial is REQUIRED — otherwise an idle printer will not respond."))
    say(L("После каждого принтера можно добавить следующий.\n",
          "After each printer you can add another one.\n"))

    printers: list[dict] = []
    idx = 0
    while True:
        idx += 1
        say(L(f"--- Принтер {idx} ---", f"--- Printer {idx} ---"))
        draft = drafts[idx - 1] if idx - 1 < len(drafts) else {}
        ip = ask(L("IP принтера", "Printer IP"), draft.get("printer_ip", ""), v_ip)
        known = next((d for d in drafts if d.get("printer_ip") == ip), {})
        serial = ask(L("Серийный номер", "Serial number"),
                     (known or draft).get("serial", ""), v_serial, allow_empty=True)
        code = ask("LAN Access Code", (known or draft).get("access_code", ""), v_code)
        name_default = (known or draft).get("name") or L(f"Принтер {idx}", f"Printer {idx}")
        name = ask(L("Название принтера", "Printer name"), name_default)
        printers.append({
            "id": f"p{idx}",
            "name": name,
            "printer_ip": ip,
            "serial": serial,
            "access_code": code,
            "mqtt_port": int(known.get("mqtt_port", cfg.get("mqtt_port", 8883))),
            "camera_port": int(known.get("camera_port", cfg.get("camera_port", 322))),
        })
        say("")
        if not ask_yes_no(L("Есть ещё принтер?", "Add another printer?")):
            break

    common = {k: v for k, v in cfg.items()
              if k not in ("printer_ip", "serial", "access_code", "printers")}
    common.update({
        "printers": printers,
        "ffmpeg": str(BASE / "ffmpeg.exe") if (BASE / "ffmpeg.exe").exists() else common.get("ffmpeg", ""),
        "language": LANG,
    })
    common.setdefault("mqtt_port", 8883)
    common.setdefault("camera_port", 322)
    common.setdefault("reports_per_print", 10)
    common.setdefault("min_gap_min", 1)
    common.setdefault("default_total_min", 120)
    common.setdefault("save_frames", True)
    CONFIG.write_text(json.dumps(common, ensure_ascii=False, indent=2), encoding="utf-8")
    say(L(f"\nconfig.json записан. Принтеров: {len(printers)}",
          f"\nconfig.json written. Printers: {len(printers)}"))

    head(L("ПРОВЕРКИ", "CHECKS"))
    say(L("1) Telegram...", "1) Telegram..."))
    try:
        res = run([sys.executable, str(BASE / "bambu_watch.py"), "--test"], timeout=60)
        say(out_text(res) or L("нет вывода", "no output"))
    except Exception as exc:  # noqa: BLE001
        say(L(f"проверка Telegram не удалась: {exc}", f"Telegram check failed: {exc}"))

    for i, p in enumerate(printers, start=1):
        say(L(f"\n{i}) Статус {p['name']} ({p['printer_ip']}) — до 15 секунд...",
              f"\n{i}) Status of {p['name']} ({p['printer_ip']}) — up to 15 seconds..."))
        say(L(f"   серийник: {p.get('serial') or 'НЕ ЗАДАН'}",
              f"   serial: {p.get('serial') or 'NOT SET'}"))
        try:
            res = run([sys.executable, str(BASE / "bambu_watch.py"), "--status",
                       f"--printer={p['id']}"], timeout=40)
            out = out_text(res)
        except Exception as exc:  # noqa: BLE001
            out = L(f"ошибка запуска: {exc}", f"launch error: {exc}")
        say(out or L("нет вывода", "no output"))
        low = out.lower()
        ok = bool(out) and not any(x in low for x in
                                   ("не ответил", "no response", "ошибка", "error", "traceback"))
        if not ok and not p.get("serial"):
            say(L("   ⚠ серийник не задан. Для P1S он обязателен (см. Settings -> Device); X2D может быть пустым.",
                  "   ⚠ serial is not set. For P1S it is required (Settings -> Device); X2D may be empty."))
        if ok and ff:
            say(L(f"   Кадр с камеры {p['name']}...", f"   Camera frame {p['name']}..."))
            try:
                res = run([sys.executable, str(BASE / "bambu_watch.py"), "--snap",
                           f"--printer={p['id']}"], timeout=90)
                say(out_text(res) or L("нет вывода", "no output"))
            except Exception as exc:  # noqa: BLE001
                say(L(f"   кадр не получен: {exc}", f"   frame failed: {exc}"))

    enable_autostart()

    head(L("ГОТОВО", "DONE"))
    say(L("Вотчер запущен как автозапуск: перезагрузи ПК или запусти start_bambu_watch.bat.",
          "Watcher is registered for autostart: reboot or run start_bambu_watch.bat."))
    say(L("Во время печати кадры будут приходить в Telegram с подписью [имя принтера].",
          "During a print, camera frames will arrive in Telegram tagged with [printer name]."))
    say(L("\nЕсли какой-то принтер не ответил — проверь:",
          "\nIf a printer did not respond, check:"))
    say(L("  • IP на экране принтера не изменился",
          "  • IP on the printer screen has not changed"))
    say(L("  • LAN Access Code актуальный (он может меняться при смене LAN Only / Developer Mode)",
          "  • the LAN Access Code is current (it can change after toggling LAN Only / Developer Mode)"))
    say(L("  • включён LAN Only Liveview (для камеры) и Developer Mode (для статуса)",
          "  • LAN Only Liveview (camera) and Developer Mode (status) are enabled"))
    say(L("  • ПК и принтер в одной сети (не в гостевом Wi-Fi)",
          "  • PC and printer are on the same network (not a guest Wi-Fi)"))
    say(L("Лог: bambu_watch.log рядом со скриптом", "Log: bambu_watch.log next to the script"))
    say(L("\nМожно закрывать окно.", "\nYou can close this window."))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        say(L("\nОтменено.", "\nCancelled."))
