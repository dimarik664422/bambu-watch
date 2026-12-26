# Bambu Watch on an OpenWrt router (always-on)

Use case: your PC is often off, but the router has internet and the printer is printing — the router sends the notifications. Tested on OpenWrt 25.12.7 (RAX3000M, aarch64).

Flow:

1. On a **PC**, run the installer and create `config.json` (or reuse the working one).
2. Copy `config.json` and `bambu_watch.py` to the **router**.
3. Install the OpenWrt packages and an ffmpeg build with H.264.
4. Enable the `bambu-watch` service (starts on boot).
5. Disable the PC copy (`uninstall.bat`) to avoid duplicates.

## 1. Create the config on a PC

- Run `install.bat`, pick the language and the Telegram mode (for a router usually **4 — Cloudflare relay**), enter the printers.
- `C:\bambu_watch\config.json` is the file to transfer.
- For relay mode the file needs `relay` (Worker URL with `?token=...`) and `chat_id`; the bot token stays in the Worker.
- For direct/proxy mode it stores `bot_token`, `chat_id`, `proxy` — everything is already in the file.

The router must reach Telegram. If the ISP blocks `api.telegram.org`, use mode 4 (relay on `workers.dev`, usually reachable).

## 2. Packages on the router (OpenWrt 25.12.x)

```sh
apk update
apk add python3-light python3-openssl python3-urllib python3-logging python3-uuid python3-codecs python3-email python3-idna
apk add mosquitto-nossl socat xz
```

Install paho-mqtt manually (not in the OpenWrt feed):

```sh
mkdir -p /usr/local/lib/bambu_watch
cd /usr/local/lib/bambu_watch
curl -sSL -o paho.tar.gz https://files.pythonhosted.org/packages/source/p/paho-mqtt/paho-mqtt-2.2.0.tar.gz
tar -xzf paho.tar.gz
cp -r paho-mqtt-2.2.0/src/paho /usr/local/lib/bambu_watch/
```

Check:

```sh
PYTHONPATH=/usr/local/lib/bambu_watch python3 -c 'import paho.mqtt.client as m; print("paho ok")'
```

## 3. ffmpeg with H.264 for X2D/X1/H2/P2S cameras

The OpenWrt `ffmpeg` package has no H.264 decoder, so use a static build (only needed for X2D and similar; P1S/P1P/A1 use port 6000 without ffmpeg):

```sh
cd /usr/local/lib/bambu_watch
curl -sSL -o ffmpeg.tar.xz https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-arm64-static.tar.xz
xz -dk ffmpeg.tar.xz && tar -xf ffmpeg.tar
cp ffmpeg-*-arm64-static/ffmpeg /usr/local/lib/bambu_watch/ffmpeg
chmod +x /usr/local/lib/bambu_watch/ffmpeg
/usr/local/lib/bambu_watch/ffmpeg -version | head -1
```

In `config.json`:

```json
"ffmpeg": "/usr/local/lib/bambu_watch/ffmpeg"
```

For other CPUs use the matching build (`ffmpeg-release-arm-static` for ARMv7, etc.).

## 4. Copy the files and enable the service

From the PC via WinSCP (router key file) or `scp`:

```sh
scp bambu_watch.py config.json root@192.168.1.1:/usr/local/lib/bambu_watch/
```

On the router:

```sh
chmod 755 /usr/local/lib/bambu_watch/bambu_watch.py
chmod 600 /usr/local/lib/bambu_watch/config.json

cat > /etc/init.d/bambu-watch <<'EOF'
#!/bin/sh /etc/rc.common
START=98
STOP=10
USE_PROCD=1

start_service() {
	procd_open_instance
	procd_set_param command /usr/bin/python3 /usr/local/lib/bambu_watch/bambu_watch.py
	procd_set_param env PYTHONPATH=/usr/local/lib/bambu_watch
	procd_set_param respawn 3600 5 0
	procd_set_param stdout 0
	procd_set_param stderr 0
	procd_close_instance
}
EOF
chmod 755 /etc/init.d/bambu-watch
/etc/init.d/bambu-watch enable
/etc/init.d/bambu-watch restart
```

Check:

```sh
ps w | grep bambu_watch
tail -20 /usr/local/lib/bambu_watch/bambu_watch.log
PYTHONPATH=/usr/local/lib/bambu_watch python3 /usr/local/lib/bambu_watch/bambu_watch.py --status
```

Manual one-shots need the same `PYTHONPATH`:

```sh
PYTHONPATH=/usr/local/lib/bambu_watch python3 /usr/local/lib/bambu_watch/bambu_watch.py --snap
```

If paho lives elsewhere (e.g. `/usr/local/lib/smalltv`), point `PYTHONPATH` and `procd_set_param env` there.

## 5. Turn off the PC copy

Run `uninstall.bat` on the PC: it stops the watcher, removes autostart and deletes the local `config.json`, state, frames and log.

## Troubleshooting

- **`Network unreachable`/timeout to `api.telegram.org`** — the ISP blocks Telegram. Check `curl -sI https://api.telegram.org` on the router; if blocked use mode 4 — Cloudflare relay (`workers.dev` is usually reachable).
- **X2D: "ffmpeg не получил кадр: Option not found"** — an older command with `-tls_verify 0`; the current `bambu_watch.py` does not pass that flag. Update the script on the router.
- **X2D: "получен не JPEG"** — port 6000 on X2D is not JPEG; X2D needs RTSPS (322) and ffmpeg with H.264.
- **P1S: no frame** — TCP 6000 must be open; ffmpeg is not needed.
- **MQTT silence / sleeping printer** — P1S/P1P/A1 need `serial` in the config (for `pushall`).
- **Duplicate notifications** — disable the PC autostart (`uninstall.bat`).
