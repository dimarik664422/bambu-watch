#!/usr/bin/env python3
"""Bambu Watch — несколько принтеров Bambu Lab -> Telegram.

Один поток на каждый принтер из config.json ("printers": [...]).
Для каждой печати: старт + N промежуточных кадров + финиш; пауза, возобновление,
ошибка. Состояние каждого принтера лежит в watch_state_<id>.json, поэтому
перезапуск ПК посредством печати не сбивает.

Обратная совместимость: если в config.json нет "printers", но есть старые поля
printer_ip/access_code — они считаются одним принтером.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parent
CONFIG_PATH = BASE / "config.json"
LOG_PATH = BASE / "bambu_watch.log"

log = logging.getLogger("bambu_watch")

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def mqtt_module():
    try:
        import paho.mqtt.client as mqtt_client
        return mqtt_client
    except ImportError:
        print("Нет paho-mqtt. Установи:  pip install paho-mqtt")
        sys.exit(1)


def setup_logging() -> None:
    handlers = [logging.FileHandler(LOG_PATH, encoding="utf-8")]
    if sys.stdout is not None:
        handlers.insert(0, logging.StreamHandler(sys.stdout))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=handlers,
    )


def console_utf8() -> None:
    if os.name == "nt":
        try:
            subprocess.run(["chcp", "65001"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=NO_WINDOW, check=False)
        except Exception:  # noqa: BLE001
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- config ---

def load_config() -> dict:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if not cfg.get("printers") and cfg.get("printer_ip"):
        cfg["printers"] = [{
            "id": "p1",
            "name": "Принтер 1",
            "printer_ip": cfg.get("printer_ip"),
            "serial": cfg.get("serial", ""),
            "access_code": cfg.get("access_code"),
            "mqtt_port": cfg.get("mqtt_port", 8883),
            "camera_port": cfg.get("camera_port", 322),
        }]
    printers = []
    seen = set()
    for i, p in enumerate(cfg.get("printers") or [], start=1):
        if not isinstance(p, dict) or not p.get("printer_ip") or not p.get("access_code"):
            continue
        pid = str(p.get("id") or f"p{i}")
        while pid in seen:
            pid += f"_{i}"
        seen.add(pid)
        p = dict(p)
        p["id"] = pid
        p.setdefault("name", f"Принтер {i}")
        printers.append(p)
    cfg["printers"] = printers
    return cfg


def save_config(cfg: dict) -> bool:
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("не смог записать config.json: %s", exc)
        return False


def state_path(p: dict) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", p["id"])
    return BASE / f"watch_state_{safe}.json"


def load_state(p: dict) -> dict:
    try:
        return json.loads(state_path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_state(p: dict, data: dict) -> None:
    try:
        state_path(p).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        log.warning("не смог записать %s: %s", state_path(p).name, exc)


# --------------------------------------------------------------- Telegram ---

def _opener(cfg: dict):
    handlers = []
    proxy = (cfg.get("proxy") or os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "").strip()
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)
    opener.addheaders = [("User-Agent", UA), ("Accept", "*/*")]
    return opener


def tg_send(cfg: dict, method: str, fields: dict, photo: str | None = None) -> bool:
    relay = (cfg.get("relay") or "").strip()
    if relay:
        url = f"{relay}{'&' if '?' in relay else '?'}method={method}"
    else:
        url = f"https://api.telegram.org/bot{cfg['bot_token']}/{method}"
    boundary = "----bambu" + uuid.uuid4().hex
    body = bytearray()
    for k, v in fields.items():
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    if photo:
        with open(photo, "rb") as fh:
            data = fh.read()
        mime = mimetypes.guess_type(photo)[0] or "image/jpeg"
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; "
                 f"filename=\"{Path(photo).name}\"\r\nContent-Type: {mime}\r\n\r\n").encode()
        body += data + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(url, data=bytes(body), headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "User-Agent": UA,
        "Accept": "*/*"})
    try:
        with _opener(cfg).open(req, timeout=60) as resp:
            ok = resp.status == 200
            if not ok:
                log.error("Telegram %s -> %s", method, resp.status)
            return ok
    except urllib.error.HTTPError as exc:
        log.error("Telegram %s HTTP %s: %s", method, exc.code, exc.read()[:300])
    except Exception as exc:  # noqa: BLE001
        log.error("Telegram %s failed: %s", method, exc)
    return False


def tg_message(cfg: dict, text: str) -> bool:
    return tg_send(cfg, "sendMessage", {"chat_id": cfg["chat_id"], "text": text})


def tg_photo(cfg: dict, path: str, caption: str = "") -> bool:
    fields = {"chat_id": cfg["chat_id"]}
    if caption:
        fields["caption"] = caption[:1000]
    return tg_send(cfg, "sendPhoto", fields, photo=path)


# ----------------------------------------------------------------- Camera ---

def _port_open(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:  # noqa: BLE001
        return False


def _recv_exact(sock, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError(f"EOF после {len(buf)} из {n} байт")
        buf.extend(chunk)
    return bytes(buf)


def grab_frame_p1(p: dict, timeout: int = 20) -> str | None:
    """P1S/P1P/A1: JPEG по TLS на порту 6000 (без ffmpeg).

    Протокол OpenBambuAPI: 80-байтный auth-пакет (bblp + код),
    затем 16-байтный заголовок (size LE) + JPEG (FF D8 ... FF D9).
    """
    out = Path(tempfile.gettempdir()) / f"bambu_{p['id']}_{int(time.time())}.jpg"
    sock = None
    try:
        raw = socket.create_connection((p["printer_ip"], 6000), timeout=timeout)
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        sock = ctx.wrap_socket(raw, server_hostname=p["printer_ip"])
        sock.settimeout(timeout)
        auth = bytearray(80)
        struct.pack_into("<IIII", auth, 0, 0x40, 0x3000, 0, 0)
        user = b"bblp"
        code = p["access_code"].encode("ascii", "ignore")
        auth[16:16 + len(user)] = user
        auth[48:48 + len(code)] = code[:32]
        sock.sendall(auth)
        hdr = _recv_exact(sock, 16)
        size = struct.unpack_from("<I", hdr, 0)[0]
        if size <= 0 or size > 5_000_000:
            log.error("%s P1-камера: странный размер кадра %s", p.get("name") or p.get("id"), size)
            return None
        data = _recv_exact(sock, size)
        if not (data[:2] == b"\xff\xd8" and data[-2:] == b"\xff\xd9"):
            log.error("%s P1-камера: получен не JPEG (%s...)", p.get("name") or p.get("id"), data[:2].hex())
            return None
        out.write_bytes(data)
        return str(out)
    except Exception as exc:  # noqa: BLE001
        log.error("%s P1-камера: %s", p.get("name") or p.get("id"), exc)
        return None
    finally:
        try:
            if sock is not None:
                sock.close()
        except Exception:  # noqa: BLE001
            pass


def grab_frame(cfg: dict, p: dict, timeout: int = 30) -> str | None:
    mode = str(p.get("camera") or "auto").lower()
    model = str(p.get("model") or p.get("name") or "").lower()
    p1_family = any(x in model for x in ("p1", "a1"))
    use_p1 = mode in ("p1", "6000", "tcp") or (mode == "auto" and p1_family)
    if mode == "auto" and not p1_family:
        # X2D/X1/H2/P2S: RTSPS на 322; P1S: 322 закрыт, открыт 6000.
        if not _port_open(p["printer_ip"], int(p.get("camera_port", 322))):
            if _port_open(p["printer_ip"], 6000):
                use_p1 = True
    if use_p1:
        return grab_frame_p1(p, timeout=timeout)

    """Снять один кадр с RTSPS-камеры X2D (нужен LAN Only Liveview)."""
    ffmpeg = cfg.get("ffmpeg") or (str(BASE / "ffmpeg.exe") if (BASE / "ffmpeg.exe").exists() else "ffmpeg")
    url = f"rtsps://bblp:{p['access_code']}@{p['printer_ip']}:{p.get('camera_port', 322)}/streaming/live/1"
    out = Path(tempfile.gettempdir()) / f"bambu_{p['id']}_{int(time.time())}.jpg"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
           "-rtsp_transport", "tcp", "-tls_verify", "0",
           "-i", url, "-frames:v", "1", "-q:v", "3", str(out)]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    except FileNotFoundError:
        log.error("ffmpeg не найден (положи ffmpeg.exe рядом со скриптом или в PATH)")
        return None
    except subprocess.TimeoutExpired:
        log.error("ffmpeg: таймаут при получении кадра")
        return None
    if out.exists() and out.stat().st_size > 5000:
        return str(out)
    err = (res.stderr or b"").decode("utf-8", "ignore").strip().splitlines()
    log.error("ffmpeg не получил кадр: %s", err[-1] if err else "нет вывода")
    return None


# --------------------------------------------------------------------- MQTT ---

STATE_RU = {"IDLE": "готов", "RUNNING": "печатает", "PAUSE": "пауза",
            "FINISH": "завершено", "FAILED": "ошибка", "PREPARE": "подготовка",
            "SLICING": "слайсинг"}
STATE_EN = {"IDLE": "idle", "RUNNING": "printing", "PAUSE": "paused",
            "FINISH": "finished", "FAILED": "failed", "PREPARE": "preparing",
            "SLICING": "slicing"}


def T(cfg: dict, ru: str, en: str) -> str:
    return en if str(cfg.get("language", "ru")).lower().startswith("en") else ru


def describe(p: dict, lang: str = "ru") -> str:
    ru = not str(lang).lower().startswith("en")
    table = STATE_RU if ru else STATE_EN
    state = table.get((p.get("gcode_state") or "").upper(), p.get("gcode_state") or "?")
    parts = [state]
    if p.get("mc_percent") is not None:
        parts.append(f"{int(p['mc_percent'])}%")
    layer, total = p.get("layer_num"), p.get("total_layer_num")
    if layer and total:
        parts.append(f"слой {layer}/{total}" if ru else f"layer {layer}/{total}")
    mins = p.get("mc_remaining_time")
    if isinstance(mins, (int, float)) and mins > 0:
        if ru:
            parts.append(f"осталось {int(mins) // 60}ч {int(mins) % 60:02d}м")
        else:
            parts.append(f"{int(mins) // 60}h {int(mins) % 60:02d}m left")
    if p.get("nozzle_temper") is not None:
        parts.append(f"сопло {int(p['nozzle_temper'])}°C" if ru else f"nozzle {int(p['nozzle_temper'])}°C")
    if p.get("bed_temper") is not None:
        parts.append(f"стол {int(p['bed_temper'])}°C" if ru else f"bed {int(p['bed_temper'])}°C")
    name = p.get("subtask_name")
    if name:
        parts.append(f"«{name}»" if ru else f"\"{name}\"")
    return " · ".join(parts)


def report_topic(serial: str) -> str:
    return f"device/{serial}/report" if serial else "device/#"


def request_pushall(client, serial: str) -> None:
    """Попросить принтер прислать полный отчёт сразу (P1S в покое сам молчит)."""
    if not serial:
        return
    try:
        client.publish(f"device/{serial}/request",
                       json.dumps({"pushing": {"sequence_id": "0", "command": "pushall"}}),
                       qos=0)
    except Exception:  # noqa: BLE001
        pass


def persist_serial_value(p: dict, serial: str) -> None:
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        for item in cfg.get("printers", []):
            if str(item.get("id")) == str(p.get("id")):
                item["serial"] = serial
                break
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def serial_from_topic(topic: str) -> str:
    parts = (topic or "").split("/")
    if len(parts) >= 3 and parts[0] == "device" and parts[2] == "report":
        return parts[1]
    return ""


def fmt_clock(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


class Watcher(threading.Thread):
    """Следит за одним принтером и шлёт отчёты в Telegram."""

    def __init__(self, cfg: dict, p: dict):
        super().__init__(name=f"watch-{p['id']}", daemon=True)
        self.cfg = cfg
        self.p = p
        self.pid = p["id"]
        self.print: dict = {}
        self.last_state = None
        self.started_at = None
        self.job = ""
        self.plan: list[float] = []
        self.total = 0.0
        self.step = 0.0
        self.sent = 0
        self.report_total = 0
        self.want = max(1, int(p.get("reports_per_print", cfg.get("reports_per_print", 10))))
        self.min_gap = max(30.0, float(p.get("min_gap_min", cfg.get("min_gap_min", 1))) * 60)
        self.paused_at = None
        self.restored = False
        self.client = None
        self.lang = "en" if str(cfg.get("language", "ru")).lower().startswith("en") else "ru"

    def tr(self, ru: str, en: str) -> str:
        return en if self.lang == "en" else ru

    # ---- helpers ---------------------------------------------------------
    def label(self) -> str:
        return f"[{self.p.get('name') or self.pid}]"

    def persist_serial(self, serial: str) -> None:
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            for item in cfg.get("printers", []):
                if str(item.get("id")) == self.pid:
                    item["serial"] = serial
                    break
            CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            log.warning("%s не смог записать серийник: %s", self.label(), exc)

    def job_key(self) -> str:
        return f"{self.print.get('subtask_name') or ''}|{self.print.get('total_layer_num') or ''}"

    def save(self) -> None:
        save_state(self.p, {
            "job": self.job, "started_at": self.started_at, "plan": self.plan,
            "total": self.total, "step": self.step, "sent": self.sent,
            "report_total": self.report_total,
        })

    def clear_state(self) -> None:
        self.plan, self.total, self.step, self.sent = [], 0.0, 0.0, 0
        self.report_total = 0
        self.started_at, self.job, self.paused_at = None, "", None
        save_state(self.p, {})

    # ---- planning --------------------------------------------------------
    def estimate_total(self) -> float | None:
        rem = self.print.get("mc_remaining_time")
        if isinstance(rem, (int, float)) and rem > 0:
            return float(rem) * 60
        return None

    def build_plan(self, total: float) -> None:
        parts = self.want + 1
        if total / parts < self.min_gap:
            parts = max(2, int(total // self.min_gap))
        self.step = total / parts
        now = time.time()
        self.plan = [now + self.step * i for i in range(1, parts)]
        self.total = total
        self.sent = 1
        self.report_total = len(self.plan) + 2

    def restore(self) -> bool:
        st = load_state(self.p)
        if not st or st.get("job") != self.job_key() or not st.get("plan"):
            return False
        now = time.time()
        plan = [p for p in st["plan"] if p > now - 60]
        if not plan or plan[0] > now + 24 * 3600:
            return False
        self.plan = plan
        self.total = float(st.get("total") or 0)
        self.step = float(st.get("step") or 0)
        self.sent = int(st.get("sent") or 1)
        self.report_total = int(st.get("report_total") or (self.sent + len(self.plan) + 1))
        self.started_at = st.get("started_at")
        log.info("%s план восстановлен: осталось %d отчётов, шаг %d мин",
                 self.label(), len(self.plan), max(1, round(self.step / 60)))
        return True

    # ---- MQTT callbacks ---------------------------------------------------
    def on_connect(self, client, userdata, flags, rc, props=None):
        log.info("%s MQTT подключён (rc=%s)", self.label(), rc)
        serial = self.p.get("serial", "")
        client.subscribe(report_topic(serial), qos=0)
        request_pushall(client, serial)

    def on_disconnect(self, client, userdata, *args):
        log.warning("%s MQTT отключён, переподключаюсь", self.label())

    def on_message(self, client, userdata, msg):
        serial = self.p.get("serial", "")
        if not serial:
            found = serial_from_topic(msg.topic)
            if found:
                self.p["serial"] = found
                log.info("%s серийник принтера определён: %s", self.label(), found)
                self.persist_serial(found)
                request_pushall(client, found)
        elif msg.topic and not msg.topic.startswith(f"device/{serial}/"):
            return
        try:
            payload = json.loads(msg.payload.decode("utf-8", "ignore"))
        except Exception:  # noqa: BLE001
            return
        p = payload.get("print")
        if isinstance(p, dict):
            self.print.update(p)
            self.handle()

    # ---- state machine ----------------------------------------------------
    def handle(self) -> None:
        state = (self.print.get("gcode_state") or "").upper()
        now = time.time()

        if state == self.last_state:
            if state == "RUNNING":
                self.tick(now)
            return

        prev, self.last_state = self.last_state, state
        log.info("%s Статус: %s -> %s (%s)", self.label(), prev, state, describe(self.print, self.lang))

        if state == "RUNNING":
            if prev == "PAUSE":
                if self.paused_at:
                    shift = now - self.paused_at
                    self.plan = [p + shift for p in self.plan]
                    self.paused_at = None
                    self.save()
                self.send(self.tr("▶️ Печать возобновлена\n", "▶️ Print resumed\n"))
                return
            self.start_print(now)
        elif state == "PAUSE":
            self.paused_at = now
            self.send(self.tr("⏸ Пауза\n", "⏸ Paused\n"))
        elif state == "FINISH":
            dur = ""
            if self.started_at:
                mins = int((now - self.started_at) / 60)
                dur = (f"Длительность: {mins // 60}ч {mins % 60:02d}м\n" if self.lang == "ru"
                       else f"Duration: {mins // 60}h {mins % 60:02d}m\n")
            self.send(self.tr("✅ Печать завершена\n", "✅ Print finished\n") + dur, final=True)
            self.clear_state()
        elif state == "FAILED":
            self.send(self.tr("❌ Ошибка печати\n", "❌ Print failed\n"))
            self.clear_state()

    def start_print(self, now: float) -> None:
        self.job = self.job_key()
        self.started_at = now
        total = self.estimate_total()

        if self.restore():
            self.restored = True
            self.send(self.tr("🖨 Печать идёт\n", "🖨 Print in progress\n"))
            return
        if total is None:
            total = float(self.p.get("default_total_min", self.cfg.get("default_total_min", 120))) * 60
            log.info("%s принтер не отдал остаток времени — беру запасные %d мин",
                     self.label(), total // 60)
        self.build_plan(total)
        self.save()
        n = len(self.plan) + 2
        if self.lang == "ru":
            self.send(f"🖨 Печать началась — будет {n} отчётов, "
                      f"каждые {max(1, round(self.step / 60))} мин\n")
        else:
            self.send(f"🖨 Print started — {n} reports, "
                      f"every {max(1, round(self.step / 60))} min\n")

    def tick(self, now: float) -> None:
        if not self.plan or now < self.plan[0]:
            return
        skipped = 0
        while self.plan and now >= self.plan[0]:
            self.plan.pop(0)
            skipped += 1
        if skipped > 1:
            log.info("%s пропущено точек по расписанию: %d (ПК спал?)",
                     self.label(), skipped - 1)
        self.sent += 1
        self.shoot()
        self.save()

    # ---- sending ----------------------------------------------------------
    def save_frame(self, path: str) -> None:
        if not self.cfg.get("save_frames", True):
            return
        try:
            out_dir = BASE / "frames"
            out_dir.mkdir(exist_ok=True)
            stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
            safe = re.sub(r"[^A-Za-z0-9_-]", "_", self.pid)
            shutil.copyfile(path, out_dir / f"{safe}_{stamp}.jpg")
            old = sorted(out_dir.glob(f"{safe}_*.jpg"))
            for f in old[:-200]:
                f.unlink(missing_ok=True)
        except Exception as exc:  # noqa: BLE001
            log.warning("%s не смог сохранить кадр локально: %s", self.label(), exc)

    def send(self, prefix: str, final: bool = False) -> None:
        cap = self.label() + " " + prefix + describe(self.print, self.lang)
        if self.step and self.report_total:
            if final:
                total_reports = self.report_total
                idx = total_reports
            else:
                total_reports = self.report_total
                idx = self.sent
            if self.lang == "ru":
                cap += f"\nотчёт {idx} из {total_reports}"
            else:
                cap += f"\nreport {idx} of {total_reports}"
        frame = grab_frame(self.cfg, self.p)
        if frame:
            self.save_frame(frame)
            tg_photo(self.cfg, frame, cap)
            try:
                os.unlink(frame)
            except OSError:
                pass
        else:
            note = ("\n(кадр не получен — включён ли LAN Only Liveview?)" if self.lang == "ru"
                    else "\n(frame not received — is LAN Only Liveview enabled?)")
            tg_message(self.cfg, cap + note)

    def shoot(self) -> None:
        self.send("📸 ")

    # ---- thread body ------------------------------------------------------
    def run(self) -> None:
        mqtt = mqtt_module()
        while True:
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                 client_id=f"hermes-watch-{self.pid}-{uuid.uuid4().hex[:6]}")
            client.username_pw_set("bblp", self.p["access_code"])
            client.tls_set(cert_reqs=ssl.CERT_NONE)
            client.tls_insecure_set(True)
            client.on_connect = self.on_connect
            client.on_message = self.on_message
            client.on_disconnect = self.on_disconnect
            client.reconnect_delay_set(min_delay=2, max_delay=60)
            self.client = client
            try:
                client.connect(self.p["printer_ip"], int(self.p.get("mqtt_port", 8883)), keepalive=30)
                client.loop_forever(retry_first_connection=True)
            except Exception as exc:  # noqa: BLE001
                log.error("%s MQTT: %s — повтор через 15 с", self.label(), exc)
                time.sleep(15)


def one_shot(cfg: dict, p: dict) -> dict:
    mqtt = mqtt_module()
    got: dict = {}
    serial_box = [p.get("serial", "")]

    def on_connect(c, u, f, rc, props=None):
        c.subscribe(report_topic(serial_box[0]), qos=0)
        request_pushall(c, serial_box[0])

    def on_message(c, u, msg):
        if not serial_box[0]:
            found = serial_from_topic(msg.topic)
            if found:
                serial_box[0] = found
                p["serial"] = found
                persist_serial_value(p, found)
                request_pushall(c, found)
        try:
            payload = json.loads(msg.payload.decode("utf-8", "ignore")).get("print")
            if isinstance(payload, dict):
                got.update(payload)
        except Exception:  # noqa: BLE001
            pass

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"hermes-probe-{uuid.uuid4().hex[:6]}")
    client.username_pw_set("bblp", p["access_code"])
    client.tls_set(cert_reqs=ssl.CERT_NONE)
    client.tls_insecure_set(True)
    client.on_connect = on_connect
    client.on_message = on_message
    data = {}
    try:
        client.connect(p["printer_ip"], int(p.get("mqtt_port", 8883)), keepalive=20)
    except Exception as exc:  # noqa: BLE001
        log.error("%s MQTT: %s", p.get("name") or p.get("id"), exc)
        return {}
    client.loop_start()
    deadline = time.time() + 12
    while time.time() < deadline and not got:
        time.sleep(0.3)
    client.loop_stop()
    client.disconnect()
    return got


def selected_printers(cfg: dict) -> list[dict]:
    printers = cfg.get("printers") or []
    arg = None
    for a in sys.argv[1:]:
        if a.startswith("--printer="):
            arg = a.split("=", 1)[1]
    if arg:
        printers = [p for p in printers if p["id"] == arg or p.get("name") == arg]
    return printers


def show_plan(cfg: dict) -> None:
    for p in selected_printers(cfg):
        print(f"=== {p.get('name')} ({p['printer_ip']}) ===")
        data = one_shot(cfg, p)
        if not data:
            print(T(cfg, "принтер не ответил (проверь IP/код доступа и что ПК в той же сети)",
                    "no response (check IP/access code and that the PC is on the same network)"))
            continue
        w = Watcher(cfg, p)
        w.print = data
        print(describe(data, w.lang))
        total = w.estimate_total()
        if not total:
            print(T(cfg, "принтер не отдал остаток времени — в работе возьмётся default_total_min",
                    "printer did not report remaining time — default_total_min will be used"))
            total = float(p.get("default_total_min", cfg.get("default_total_min", 120))) * 60
        w.build_plan(total)
        n = len(w.plan) + 2
        if w.lang == "ru":
            print(f"полное время: {int(total // 3600)}ч {int(total % 3600 // 60):02d}м")
            print(f"отчётов: {n} (старт + {len(w.plan)} + финиш), шаг {w.step / 60:.0f} мин")
        else:
            print(f"total time: {int(total // 3600)}h {int(total % 3600 // 60):02d}m")
            print(f"reports: {n} (start + {len(w.plan)} + finish), every {w.step / 60:.0f} min")
        t0 = time.time()
        for i, t in enumerate(w.plan, start=2):
            if w.lang == "ru":
                print(f"  {i:2d}. через {int((t - t0) // 60):4d} мин  (~{fmt_clock(t)})")
            else:
                print(f"  {i:2d}. in {int((t - t0) // 60):4d} min  (~{fmt_clock(t)})")


def diag(cfg: dict) -> None:
    host = "api.telegram.org"
    print("1) DNS", host)
    ips: list[str] = []
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        ips = sorted({i[4][0] for i in infos})
        print("   OK:", ", ".join(ips[:4]))
    except Exception as exc:  # noqa: BLE001
        print("   FAIL:", exc)

    print("2) TCP 443")
    reachable = False
    for ip in ips[:4]:
        try:
            with socket.create_connection((ip, 443), timeout=6):
                print(f"   OK: {ip}:443")
                reachable = True
                break
        except Exception as exc:  # noqa: BLE001
            print(f"   FAIL: {ip}:443 -> {exc}")

    proxy = (cfg.get("proxy") or "").strip()
    relay = (cfg.get("relay") or "").strip()
    if relay:
        print(T(cfg, "3) Релей:", "3) Relay:"), relay.split("?")[0])
        try:
            with _opener(cfg).open(relay, timeout=25) as r:
                print("   OK:", r.read(80).decode("utf-8", "ignore").strip())
        except Exception as exc:  # noqa: BLE001
            print("   FAIL:", exc)
        return

    print(T(cfg, f"3) HTTPS getMe{' через прокси ' + proxy if proxy else ''}",
            f"3) HTTPS getMe{' via proxy ' + proxy if proxy else ''}"))
    try:
        with _opener(cfg).open(f"https://api.telegram.org/bot{cfg['bot_token']}/getMe", timeout=25) as r:
            data = json.loads(r.read().decode("utf-8", "ignore"))
            print(T(cfg, "   OK, бот:", "   OK, bot:"), (data.get("result") or {}).get("username"))
    except Exception as exc:  # noqa: BLE001
        print("   FAIL:", exc)

    if not reachable:
        print(T(cfg, "\nИТОГ: сеть не пускает на api.telegram.org. Нужен прокси.",
                "\nRESULT: this network cannot reach api.telegram.org. Use a proxy/relay."))
        print(T(cfg, 'Добавь в config.json строку:  "proxy": "http://логин:***@сервер:порт"',
                'Add to config.json:  "proxy": "http://user:***@host:port"'))
        print(T(cfg, "и запусти: python bambu_watch.py --diag",
                "then run: python bambu_watch.py --diag"))


def main() -> None:
    console_utf8()
    setup_logging()
    cfg = load_config()

    if "--diag" in sys.argv:
        diag(cfg)
        return

    if "--test" in sys.argv:
        msg = T(cfg,
                f"✅ Bambu-вотчер на связи. Принтеров в настройках: {len(cfg['printers'])}.",
                f"✅ Bambu Watch is online. Printers configured: {len(cfg['printers'])}.")
        ok = tg_message(cfg, msg)
        print("Telegram:", "OK" if ok else T(cfg, "ОШИБКА", "ERROR"))
        return

    if "--snap" in sys.argv:
        for p in selected_printers(cfg):
            frame = grab_frame(cfg, p)
            if frame:
                cap = T(cfg, f"📸 Тестовый кадр — {p.get('name')}", f"📸 Test frame — {p.get('name')}")
                print(T(cfg, f"{p.get('name')}: отправлено:", f"{p.get('name')}: sent:"), tg_photo(cfg, frame, cap))
            else:
                print(T(cfg, f"{p.get('name')}: кадр не получен — проверь LAN Only Liveview и ffmpeg",
                        f"{p.get('name')}: frame not received — check LAN Only Liveview / ffmpeg"))
        return

    if "--status" in sys.argv:
        for p in selected_printers(cfg):
            data = one_shot(cfg, p)
            print(f"=== {p.get('name')} ({p['printer_ip']}) ===")
            if data:
                print(describe(data, cfg.get("language", "ru")))
                if p.get("serial"):
                    print(T(cfg, "серийник:", "serial:"), p["serial"])
            else:
                print(T(cfg, "принтер не ответил (проверь IP/код доступа и что ПК в той же сети)",
                        "no response (check IP/access code and that the PC is on the same network)"))
        return

    if "--plan" in sys.argv:
        show_plan(cfg)
        return

    if not cfg["printers"]:
        print(T(cfg, "В config.json нет принтеров. Запусти install.bat ещё раз.",
                "No printers in config.json. Run install.bat again."))
        return

    while True:
        try:
            threads = [Watcher(cfg, p) for p in cfg["printers"]]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            return
        except KeyboardInterrupt:
            return
        except Exception as exc:  # noqa: BLE001
            log.exception("вотчер упал: %s — перезапуск через 20 с", exc)
            time.sleep(20)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException:
        import datetime as _dt
        import traceback as _tb
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as _fh:
                _fh.write(f"\n{_dt.datetime.now():%Y-%m-%d %H:%M:%S} FATAL при старте\n{_tb.format_exc()}\n")
        except Exception:  # noqa: BLE001
            pass
        raise
