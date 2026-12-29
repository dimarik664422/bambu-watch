# Bambu Watch

**Download:** [bambu_watch_multi_kit.zip](https://github.com/dimarik664422/bambu-watch/releases/latest)

**Language / Язык:** [EN](#en) | [RU](#ru) · **Router / Роутер:** [EN](README_ROUTER.md) | [RU](README_ROUTER_RU.md)

## EN

Monitor multiple Bambu Lab printers over the local network and send print progress + camera frames to Telegram.

### Features

- Multiple printers in one config/watcher; one thread per printer.
- Reports per print: start + N intermediate frames + finish, evenly spaced (default 12 total).
- **Plate thumbnail preview at print start:** the 3MF plate image is sent as a separate full-width Telegram photo (transparent margins cropped and placed on a black background), followed by the text report. If no thumbnail is available, the camera frame is used instead.
- Pause / resume / failure notifications, per-printer state survives PC restarts.
- Camera:
  - X2D / X1 / H2 / P2S: RTSPS on port 322 (uses ffmpeg).
  - P1S / P1P / A1: JPEG over TLS on port 6000 (built in, no ffmpeg needed).
- Telegram delivery modes: direct, VPN, local HTTP proxy, or Cloudflare relay.
- Windows kit: `install.bat` bootstraps Python, installs dependencies and ffmpeg, checks every printer, and registers autostart. Runs silently via `pythonw` + `start_hidden.vbs`.
- Installer and reports support English and Russian.

### Camera examples

| Telegram report (X2D) | Camera frame (P1S) |
|---|---|
| ![Telegram report](docs/telegram_report.jpg) | ![P1S camera](docs/p1s_camera.jpg) |

### Requirements

- Windows 10/11 (Linux/macOS work too; configure autostart manually).
- Bambu Lab printer(s) in LAN Only mode with Developer Mode enabled.
- Camera: LAN Only Liveview enabled where applicable (X2D/X1/H2/P2S).
- Windows: Python is installed automatically by `install.bat` if missing.
- Printer LAN Access Code; serial for P1S/P1P/A1 (needed for `pushall` while idle).

### Install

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

### Uninstall (Windows)

Run `uninstall.bat` from the program folder: it stops the watcher, removes the `BambuWatch` autostart entry and deletes `config.json`, watch state, frames and the log. Program files stay in the folder.

### Telegram relay (for networks blocking api.telegram.org)

Deploy `relay_worker.js` on Cloudflare Workers:

1. Create a Worker and paste the file contents.
2. Add secrets: `BOT_TOKEN` (your bot token) and `RELAY_TOKEN` (any long random string).
3. Copy the Worker URL, e.g. `https://tg-relay.username.workers.dev`.
4. In the installer choose mode 4 and paste `https://...workers.dev/?token=RELAY_TOKEN`.

### Commands

```text
python bambu_watch.py                 # run watcher
python bambu_watch.py --test          # send Telegram test message
python bambu_watch.py --status        # status of all printers
python bambu_watch.py --status --printer=p1
python bambu_watch.py --snap          # one frame from each printer
python bambu_watch.py --plan          # report schedule for current print
python bambu_watch.py --diag          # Telegram connectivity diagnostics
```

### config.json

`config.json` is created by the installer and is **not** part of the repository. See `config.example.json` for the schema. Do not commit real tokens, access codes, serials or chat IDs.

Thumbnail options (optional): `"send_thumbnail": true` — send the plate preview at print start; `"thumbnail_black_bg": true` — crop transparent margins and use a black background (requires `ffmpeg`).

### License

MIT — see `LICENSE`. Author: [dimarik664422](https://github.com/dimarik664422).

## Router (always-on)

You can run the watcher on an OpenWrt router so notifications keep coming when the PC is off. Full guide: [README_ROUTER.md](README_ROUTER.md).

## RU

Следит за несколькими принтерами Bambu Lab по локальной сети и присылает в Telegram статус печати и кадры с камеры.

### Возможности

- Несколько принтеров в одном `config.json` и одном вотчере; отдельный поток на каждый принтер.
- Отчёты по печати: старт + N промежуточных кадров + финиш, равномерно (по умолчанию 12 отчётов всего).
- **Превью детали в начале печати:** картинка пластины из 3MF отправляется отдельным полноширинным фото в Telegram (прозрачные поля обрезаются, фон чёрный), а следом идёт текстовый отчёт. Если превью недоступно — отправляется кадр с камеры.
- Уведомления о паузе, возобновлении и ошибке; состояние каждого принтера сохраняется при перезапуске ПК.
- Камера:
  - X2D / X1 / H2 / P2S: RTSPS на порту 322 (нужен ffmpeg).
  - P1S / P1P / A1: JPEG по TLS на порту 6000 (встроено, ffmpeg не нужен).
- Доставка в Telegram: напрямую, через VPN, локальный HTTP-прокси или Cloudflare-релей.
- Набор для Windows: `install.bat` сам ставит Python, зависимости и ffmpeg, проверяет каждый принтер и включает автозапуск. Работает незаметно в фоне через `pythonw` + `start_hidden.vbs`.
- Установщик и отчёты поддерживают русский и английский языки.

### Примеры кадров

| Отчёт в Telegram (X2D) | Кадр с камеры (P1S) |
|---|---|
| ![Отчёт в Telegram](docs/telegram_report.jpg) | ![Камера P1S](docs/p1s_camera.jpg) |

### Требования

- Windows 10/11 (Linux/macOS тоже работают, но автозапуск настройте вручную).
- Принтер(ы) Bambu Lab в режиме LAN Only с включённым Developer Mode.
- Камера: включён LAN Only Liveview, где это требуется (X2D/X1/H2/P2S).
- Windows: если Python не установлен, `install.bat` поставит его сам.
- LAN Access Code принтера; для P1S/P1P/A1 также нужен серийный номер (для `pushall`, когда принтер спит).

### Установка

1. Распакуйте архив в папку без пробелов и кириллицы, например `C:\bambu_watch`.
2. Запустите `install.bat`.
3. Выберите язык.
4. Выберите режим Telegram:
   1. Напрямую
   2. Через VPN (сначала поднимите VPN, потом введите токен и chat id)
   3. Через локальный HTTP-прокси
   4. Через Cloudflare-релей (токен бота хранится в секретах Worker; локально сохраняются только адрес релея и chat id)
5. Введите данные принтера; на вопрос «Есть ещё принтер?» отвечайте `y`/`n`.
6. Установщик проверит Telegram, статус и кадр с камеры каждого принтера и зарегистрирует автозапуск.

### Удаление (Windows)

Запустите `uninstall.bat` в папке программы: он остановит вотчер, уберёт автозапуск `BambuWatch` и удалит `config.json`, состояние, кадры и лог. Файлы программы останутся в папке.

### Telegram-релей (если сеть блокирует api.telegram.org)

Разверните `relay_worker.js` на Cloudflare Workers:

1. Создайте Worker и вставьте содержимое файла.
2. Добавьте секреты: `BOT_TOKEN` (токен бота) и `RELAY_TOKEN` (любая длинная случайная строка).
3. Скопируйте адрес Worker, например `https://tg-relay.username.workers.dev`.
4. В установщике выберите режим 4 и вставьте `https://...workers.dev/?token=RELAY_TOKEN`.

### Команды

```text
python bambu_watch.py                 # запустить вотчер
python bambu_watch.py --test          # отправить тестовое сообщение в Telegram
python bambu_watch.py --status        # статус всех принтеров
python bambu_watch.py --status --printer=p1
python bambu_watch.py --snap          # по одному кадру с каждого принтера
python bambu_watch.py --plan          # расписание отчётов для текущей печати
python bambu_watch.py --diag          # диагностика связи с Telegram
```

### config.json

`config.json` создаёт установщик; в репозиторий он **не входит**. Схема — в `config.example.json`. Не публикуйте реальные токены, коды доступа, серийники и chat id.

### Лицензия

MIT — см. `LICENSE`. Автор: [dimarik664422](https://github.com/dimarik664422).

### Запуск на роутере (always-on)

Вотчер можно запустить на OpenWrt-роутере, чтобы уведомления приходили и при выключенном ПК. Полная инструкция: [README_ROUTER_RU.md](README_ROUTER_RU.md).

Сначала на ПК делаем `config.json`, потом переносим его и `bambu_watch.py` на роутер, ставим пакеты и включаем сервис. На ПК после этого запускаем `uninstall.bat`.
