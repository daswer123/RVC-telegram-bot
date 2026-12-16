<div align="center">

# 🎭 Mr. Parodist v2.0

**Твой 100% локальный open-source RVC + Seed-VC + Silero TTS + AI-Cover Telegram-бот в одном Docker-контейнере**

[![Version](https://img.shields.io/badge/version-2.0.0-blueviolet?style=flat-square)](#)
[![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10-3776AB?style=flat-square&logo=python&logoColor=white)](#)
[![Docker](https://img.shields.io/badge/docker-GPU%20%7C%20CPU-2496ED?style=flat-square&logo=docker&logoColor=white)](#быстрый-старт-за-60-секунд)
[![Local Only](https://img.shields.io/badge/cloud%20APIs-0%25%20local-success?style=flat-square)](#)

Кинь голосовое, видео, трек или ссылку на YouTube — получи голос любого из 250+ персонажей (**RVC**) или скопируй любой голос с 10-секундного референса без обучения (**Seed-VC 44.1 кГц**).<br/>
**Ноль подписок. Ноль облачных ключей. Ноль `.bat`-костылей.**

</div>

---

| | | |
|---|---|---|
| **🎭 [250+ голосов RVC](#пак-голосов-и-hot-reload)**<br/>Просто кинь папку в `MODELS/` и нажми `/reload` | **✨ [Seed-VC Zero-Shot 44.1k](#что-умеет-бот)**<br/>Скинь 5–20 сек референс — и пой/говори любым голосом без обучения | **🎵 [AI-каверы в один клик](#что-умеет-бот)**<br/>Отправь песню или YouTube-ссылку — вокал отделится и сведётся сам |
| **🧠 [Умный VRAM-менеджер](#что-умеет-бот)**<br/>RVC и Seed-VC не сидят в GPU одновременно — живёт на 8–12 ГБ VRAM | **🐳 [Один `docker compose up`](#быстрый-старт-за-60-секунд)**<br/>Готовые профили для NVIDIA GPU (CUDA 12.4) и CPU | **🔓 [Честный Open Source](#было-v1--стало-v2)**<br/>Вырезаны оплаты, подписки, Яндекс/Сбер TTS и вшитый «франкенштейн» `libs/` |

---

## Было (v1) → Стало (v2)

Ремейк v2.0 — это не косметический патч, а полный переезд с зоопарка Windows-скриптов на чистый современный стек:

| Что болело в v1.0 | Как работает в v2.0 |
|---|---|
| 4 процесса одновременно (Node.js бот + Express + Silero-сервер + спавн Python на каждый запрос) | **Один асинхронный процесс** (`Python 3.10` + `aiogram 3`) в Docker |
| На каждый запрос заново грузились PyTorch, HuBERT и RMVPE (~8–12 сек простоя) | **Горячий кэш в памяти** — в теории: старт конвертации `8–12 с → 1–2 с` на GPU |
| Вшитый «франкенштейн» из скопированных форков RVC и UVR5 в `libs/` | **Чистые библиотеки:** [`rvc-python`](https://github.com/daswer123/rvc-python) + [`audio-separator`](https://github.com/karaokenerds/python-audio-separator) |
| Старый Silero v3.1 + облачные Яндекс/Сбер TTS с ключами и биллингом | **Актуальный Silero TTS v5.6 RU** (и v3 EN) — полностью локально, с автоударениями |
| Ручной запуск `create characters config.bat` после каждого нового голоса | **Автосканер `MODELS/` + горячий `/reload`** без перезапуска бота + живой поиск |
| Подписки, токены, оплаты, админка монетизации, Windows `.bat` | **Чистый бесплатный self-hosted** — опциональный белый список `ALLOWED_USER_IDS` |

---

## Что умеет бот

### ✨ Zero-Shot пение и голос (`Seed-VC 44.1 кГц` + BigVGAN)
Не хочешь обучать `.pth`-модель? Переключи движок на **Seed-VC** прямо в `/menu`, загрузи 5–20 секунд чистого голоса — и используй этот референс для **AI-каверов**, голосовых, видео и озвучки текста. Официальный singing-чекпоинт `seed-uvit-whisper-base` (44.1 кГц, F0-conditioned + BigVGAN) отлично держит ноты, вибрато и подачу, а при переключении между RVC и Seed-VC бот автоматически выгружает неактивную модель и чистит VRAM.

### 🎭 Конвертация голоса (`rvc-python`, RVC v1 & v2)
Принимает **голосовые сообщения, аудиофайлы, обычные видео и Telegram-кружки**. Работает поверх чистой библиотеки [`daswer123/rvc-python`](https://github.com/daswer123/rvc-python) — поддерживает `RMVPE`, `Crepe`, `Harvest` и `PM`, автоопределение версии модели (v1/v2) и тонкую настройку `pitch`, `index_rate`, `protect`, `rms_mix_rate`.

### 🎵 AI-каверы и разделение треков (UVR5)
Включи режим **AI-кавер** в меню (или просто скинь **ссылку на YouTube**): бот сам скачает аудио через `yt-dlp`, отделит вокал от минуса (`Kim_Vocal_2.onnx`, опционально `DeReverb`), прогонит вокал через выбранного персонажа и сведёт обратно с регулировкой громкости в dB. Нужны только дорожки? Команда `/separate` вернёт чистые `Vocals` и `Instrumental`.

### 🗣 Локальная озвучка текста (Silero TTS v5.6)
Напиши любой текст — Silero TTS v5.6 автоматически расставит ударения и букву «ё», проговорит числа словами (поддерживаются ручные ударения через `+`, например `з+амок`), а RVC мгновенно перенесёт речь в голос твоего персонажа.

### Всё, что ты любишь (да, это тоже есть)

| | | | |
|---|---|---|---|
| 🎛 Эффекты Spotify Pedalboard | 💾 Личные пресеты в SQLite | 🔍 Живой поиск голосов | 🔄 Hot-reload `/reload` |
| ✂️ Обрезка аудио (FFmpeg) | ⏩ Ускорение / замедление | 🗜 Сжатие в MP3 64k | 🚦 Очередь и лимиты |

---

## Быстрый старт за 60 секунд

### Требования
- **Docker** + **Docker Compose v2**
- Для GPU-режима: видеокарта **NVIDIA** (от 4 ГБ VRAM) + [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)
- Токен бота от [@BotFather](https://t.me/BotFather)

### Шаг 1. Клонируй и настрой `.env`

```bash
git clone -b v2 https://github.com/daswer123/RVC-telegram-bot.git
cd RVC-telegram-bot
cp .env.example .env
```

Открой `.env` и вставь свой `BOT_TOKEN` (при желании укажи свой Telegram ID в `ALLOWED_USER_IDS`, чтобы ботом пользовался только ты).

### Шаг 2. Положи хотя бы одну голосовую модель в `MODELS/`

См. [пак на 250 голосов](#пак-голосов-и-hot-reload) ниже или [MODELS/README.md](MODELS/README.md).

### Шаг 3. Скачай базовые веса и запусти

```bash
# 1) Скачать базовые веса (ContentVec, RMVPE, Silero v5.6, UVR5 Kim_Vocal_2)
docker compose --profile bootstrap run --rm bootstrap

# 2) Запуск на NVIDIA GPU (рекомендуется)
docker compose up -d --build bot
```

<details>
<summary>💻 Нет видеокарты? Запуск на CPU</summary>

```bash
docker compose --profile cpu up -d --build bot-cpu
```

</details>

<details>
<summary>🐍 Локальный запуск без Docker (Linux / macOS / Windows)</summary>

Требуется Python 3.10 и установленный `ffmpeg`:

```bash
python3.10 -m venv .venv
source .venv/bin/activate
# Поставь PyTorch 2.4.1 под свою CUDA или CPU с https://pytorch.org
pip install -r requirements.txt
pip install onnxruntime-gpu  # или onnxruntime для CPU

python scripts/bootstrap.py
PYTHONPATH=src python -m parodist.main
```

</details>

> **Совет:** по умолчанию включён `AUTO_BOOTSTRAP=true` — даже если пропустить шаг `bootstrap`, бот сам скачает недостающие базовые веса при первом старте.

---

## Пак голосов и Hot-Reload

Формат папки `MODELS/` на **100% совместим** с v1.0 и авторским паком на 250 голосов:
👉 [**Daswer123/rvc_big_voice_pack**](https://huggingface.co/Daswer123/rvc_big_voice_pack)

```text
MODELS/
├── Игры/
│   └── Геральт/
│       ├── geralt.pth       # обязательно
│       ├── geralt.index     # опционально
│       ├── cover.jpg        # опционально
│       ├── info.txt         # опционально (имя / описание / пол)
│       └── sample.mp3       # опционально
└── ...
```

Добавил нового персонажа? Просто скопируй папку в `MODELS/` и нажми **«🔄 Обновить список моделей»** в боте (или `/reload`) — перезагружать контейнер не нужно.

---

## Основные настройки `.env`

| Переменная | По умолчанию | Описание |
|---|---|---|
| `BOT_TOKEN` | — | Токен Telegram-бота от `@BotFather` (обязательно) |
| `ALLOWED_USER_IDS` | *(пусто)* | Список Telegram ID через запятую (пусто = открыто для всех) |
| `ADMIN_USER_IDS` | *(пусто)* | Кому разрешён `/reload` (пусто = всем допущенным) |
| `DEVICE` | `auto` | `auto` \| `cuda` \| `cpu` |
| `IS_HALF` | `true` | FP16 на GPU (быстрее и меньше VRAM) |
| `ENABLE_SEED_VC` | `true` | Включить второй движок Seed-VC (Zero-Shot) рядом с RVC |
| `SEED_VC_MODEL` | `singing_44k` | `singing_44k` (44.1 кГц F0 + BigVGAN) или `speech_22k` |
| `MAX_CONCURRENT_JOBS` | `2` | Сколько задач обрабатываются одновременно |
| `MAX_USER_QUEUE` | `3` | Максимум задач в очереди от одного пользователя |
| `SILERO_RU_MODEL` | `v5_6_ru` | Модель Silero (`v5_6_ru` или `v4_ru`) |

---

## Команды бота

- `/menu` — главное меню (голоса, режимы, настройки, эффекты, пресеты, инструменты)
- `/separate` — разделить аудио или YouTube-ссылку на `Vocals` и `Instrumental`
- `/reload` — пересканировать папку `MODELS/` на лету
- `/status` — устройство (CUDA/CPU), число моделей и текущая очередь
- `/reset` — сбросить персональные настройки к значениям по умолчанию

---

## Благодарности

- [rvc-python](https://github.com/daswer123/rvc-python) — чистый Python-движок RVC v1/v2 от автора проекта
- [Seed-VC](https://github.com/Plachtaa/seed-vc) — zero-shot voice & singing conversion (44.1 кГц + BigVGAN)
- [Silero Models](https://github.com/snakers4/silero-models) — локальный TTS v5.6
- [python-audio-separator](https://github.com/karaokenerds/python-audio-separator) — разделение вокала и минуса
- [Spotify Pedalboard](https://github.com/spotify/pedalboard) — студийные аудио-эффекты
- [aiogram](https://github.com/aiogram/aiogram) — асинхронный Telegram Bot API фреймворк

---

<div align="center">
  <sub>MIT License · Сделано с любовью к локальному AI</sub>
</div>
