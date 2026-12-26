# Bambu Watch на OpenWrt-роутере (always-on)

Сценарий: ПК бывает выключен, но роутер с интернетом и принтер печатают — тогда уведомления шлёт роутер. На OpenWrt 25.12.7 (RAX3000M, aarch64) проверено.

Схема:

1. На **ПК** запускаем установщик и создаём `config.json` (или берём уже рабочий).
2. Копируем `config.json` и `bambu_watch.py` на **роутер**.
3. Ставим на роутере пакеты и ffmpeg с H.264.
4. Включаем сервис `bambu-watch` (автозапуск при загрузке).
5. На ПК отключаем автозапуск (`uninstall.bat`), чтобы не было дублей.

## 1. Создать конфиг на ПК

- На ПК запусти `install.bat`, выбери язык, режим Telegram (для роутера обычно **4 — Cloudflare-релей**), введи принтеры.
- Появится `C:\bambu_watch\config.json` — это тот файл, который переносим.
- Для relay-режима в файле нужны `relay` (URL воркера с `?token=...`) и `chat_id`; токен бота локально не хранится.
- Для direct/proxy-режима пригодятся `bot_token`, `chat_id`, `proxy` — все нужные поля уже в файле.

Роутер должен видеть Telegram. Если сеть блокирует `api.telegram.org`, используй режим 4 (релей на `workers.dev`, он обычно доступен).

## 2. Пакеты на роутере (OpenWrt 25.12.x)

```sh
apk update
apk add python3-light python3-openssl python3-urllib python3-logging python3-uuid python3-codecs python3-email python3-idna
apk add mosquitto-nossl socat xz
```

paho-mqtt ставим вручную (в репозитории OpenWrt его нет):

```sh
mkdir -p /usr/local/lib/bambu_watch
cd /usr/local/lib/bambu_watch
curl -sSL -o paho.tar.gz https://files.pythonhosted.org/packages/source/p/paho-mqtt/paho-mqtt-2.2.0.tar.gz
tar -xzf paho.tar.gz
cp -r paho-mqtt-2.2.0/src/paho /usr/local/lib/bambu_watch/
```

Проверка:

```sh
PYTHONPATH=/usr/local/lib/bambu_watch python3 -c 'import paho.mqtt.client as m; print("paho ok")'
```

## 3. ffmpeg с H.264 для камеры X2D/X1/H2/P2S

В пакете OpenWrt `ffmpeg` нет H.264-декодера, поэтому нужен статический сборный бинарник (нужен только для X2D и подобных; P1S/P1P/A1 работают через порт 6000 без ffmpeg):

```sh
cd /usr/local/lib/bambu_watch
curl -sSL -o ffmpeg.tar.xz https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-arm64-static.tar.xz
xz -dk ffmpeg.tar.xz && tar -xf ffmpeg.tar
cp ffmpeg-*-arm64-static/ffmpeg /usr/local/lib/bambu_watch/ffmpeg
chmod +x /usr/local/lib/bambu_watch/ffmpeg
/usr/local/lib/bambu_watch/ffmpeg -version | head -1
```

В `config.json` пропиши путь:

```json
"ffmpeg": "/usr/local/lib/bambu_watch/ffmpeg"
```

Для другого CPU бери сборку под свою архитектуру (`ffmpeg-release-arm-static` для ARMv7 и т.п.).

## 4. Скопировать файлы и включить сервис

С ПК (Windows) через Winghty (ключ-файл роутера) или `scp`:

```sh
scp bambu_watch.py config.json root@192.168.1.1:/usr/local/lib/bambu_watch/
```

На роутере:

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

Проверка:

```sh
ps w | grep bambu_watch
tail -20 /usr/local/lib/bambu_watch/bambu_watch.log
PYTHONPATH=/usr/local/lib/bambu_watch python3 /usr/local/lib/bambu_watch/bambu_watch.py --status
```

`--status` и `--snap` используют тот же `PYTHONPATH`, поэтому запускай так:

```sh
PYTHONPATH=/usr/local/lib/bambu_watch python3 /usr/local/lib/bambu_watch/bambu_watch.py --snap
```

Если paho лежит в другом каталоге (например, `/usr/local/lib/smalltv`), укажи его в `PYTHONPATH` и в `procd_set_param env`.

## 5. Отключить верхнюю копию на ПК

Чтобы уведомления не дублировались, запусти на ПК `uninstall.bat` (рядом с программой):
он остановит вотчер, уберёт автозапуск и удалит локальный `config.json`, состояния, кадры и лог.

## Частые проблемы

- **`Network unreachable`/таймаут до `api.telegram.org`** — сеть резала Telegram. Проверь `curl -sI https://api.telegram.org` на роутере; при недоступности используй режим 4 — Cloudflare-релей (`workers.dev` обычно открыт).
- **X2D: «ffmpeg не получил кадр: Option not found»** — старая команда с `-tls_verify 0`; в актуальном `bambu_watch.py` этот флаг убран. Обнови скрипт на роутере.
- **X2D: «получен не JPEG»** — порт 6000 у X2D отдаёт не JPEG; для X2D нужен RTSPS (322) и ffmpeg с H.264.
- **P1S: кадр не получен** — должен быть открыт TCP 6000; ffmpeg не нужен.
- **Долгие паузы MQTT / спящий принтер** — для P1S/P1P/A1 в конфиге обязателен `serial` (для `pushall`).
- **Дубли уведомлений** — выключи автозапуск на ПК (`uninstall.bat`).
