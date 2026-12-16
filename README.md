<div align="center">

# 🎭 Mr. Parodist v2.0

**Глобальное обновление: 100% локальный RVC + Seed-VC (44.1 кГц) + Silero TTS v5.6 + AI-каверы в одном Docker-контейнере**

[![Release](https://img.shields.io/badge/release-v2.0.0-blueviolet?style=flat-square)](https://github.com/daswer123/RVC-telegram-bot/releases/tag/v2.0.0)
[![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10-3776AB?style=flat-square&logo=python&logoColor=white)](#)
[![Docker](https://img.shields.io/badge/docker-NVIDIA%20GPU%20%7C%20CPU-2496ED?style=flat-square&logo=docker&logoColor=white)](#быстрый-старт-за-60-секунд)
[![Local Only](https://img.shields.io/badge/100%25-local%20%26%20free-success?style=flat-square)](#)

*Помнишь строчку в старом README «Готовится большое обновление (наверное)»? Оно вышло.*<br/>
Кинь голосовое, видео, кружок, песню или ссылку на YouTube — получи голос любого из 250+ персонажей (**RVC**) или скопируй любой тембр с 10-секундного референса без обучения (**Seed-VC 44.1 кГц**).<br/>
**Ноль подписок. Ноль облачных ключей. Ноль `.bat`-костылей.**

</div>

---

| | | |
|---|---|---|
| **✨ [Seed-VC Zero-Shot 44.1 кГц](#главные-суперсилы-v20)**<br/>Скинь 5–20 сек референс — пой и говори любым голосом без обучения | **🎭 [250+ голосов RVC](#пак-голосов-и-мгновенный-reload)**<br/>Кинь папку в `MODELS/` и нажми `/reload` без перезапуска | **🎵 [AI-каверы в один клик](#главные-суперсилы-v20)**<br/>Отправь песню или YouTube-ссылку — вокал отделится и сведётся сам |
| **🧠 [Умный VRAM-менеджер](#главные-суперсилы-v20)**<br/>RVC и Seed-VC не сидят в GPU одновременно — живёт на 8–12 ГБ VRAM | **🗣 [Silero TTS v5.6](#главные-суперсилы-v20)**<br/>Свежая локальная озвучка с автоударениями + перенос тембра | **🐳 [Один `docker compose up`](#быстрый-старт-за-60-секунд)**<br/>Готовые профили NVIDIA CUDA 12.4 и CPU + автозагрузка весов |

---

## Было (v1) → Стало (v2.0)

Это не косметический патч, а полный переезд с зоопарка Windows-скриптов на чистый современный стек:

| Что болело в v1.0 | Как работает в v2.0 |
|---|---|
| 4 процесса разом (Node.js бот + Express + Silero-сервер + запуск Python на каждый запрос) | **Один асинхронный процесс** (`Python 3.10` + `aiogram 3`) внутри Docker |
| На каждый запрос заново грузились PyTorch, HuBERT и RMVPE | В теории: старт конвертации **`8–12 с → 1–2 с`** за счёт горячего кэша в памяти |
| Только RVC — чтобы спеть новым голосом, нужно было обучать `.pth`-модель | **Два движка на выбор:** классический **RVC** + **Seed-VC 44.1 кГц** по короткому референсу |
| Вшитый «франкенштейн» из скопированных форков RVC и UVR5 в исходниках | **Чистые библиотеки:** [`rvc-python`](https://github.com/daswer123/rvc-python), [`seed-vc`](https://github.com/Plachtaa/seed-vc) и [`audio-separator`](https://github.com/karaokenerds/python-audio-separator) |
| Старый Silero v3.1 + платные ключи Яндекс/Сбер TTS | **Актуальный Silero TTS v5.6 RU** (и v3 EN) — 100% локально и бесплатно |
| Ручной запуск `create characters config.bat` после каждого нового голоса | **Автосканер `MODELS/` + горячий `/reload`** на лету и живой поиск |
| Подписки, оплаты, токены, админка монетизации, только Windows | **Чистый self-hosted Open Source** — Linux / Windows / macOS, опциональный `ALLOWED_USER_IDS` |

---

## Главные суперсилы v2.0

### ✨ Seed-VC 44.1 кГц — Zero-Shot пение и голос без обучения
Больше не нужно собирать датасет и часами обучать модель, чтобы услышать любимый голос в песне. Переключи движок на **Seed-VC** прямо в `/menu`, отправь 5–20 секунд чистой речи или вокала — и этот референс сразу работает в **AI-каверах**, голосовых, видео, кружках и озвучке текста.

Под капотом — официальный singing-чекпоинт **44.1 кГц** (`seed-uvit-whisper-base` F0-conditioned + BigVGAN), который держит ноты, вибрато и подачу. В меню доступны пресеты шагов диффузии (**15 быстро / 30 баланс / 50 студия**), авто-подгонка высоты (`auto_f0_adjust`), ручной сдвиг полутонов и `CFG Rate`.

### 🧠 Умный VRAM-менеджер: два движка на 8–12 ГБ видеокарте
Боишься, что RVC и Seed-VC съедят всю видеопамять? Они **никогда не сидят в GPU одновременно**. Как только ты переключаешься с RVC на Seed-VC (или обратно), бот автоматически выгружает неактивную нейросеть и чистит кэш видеопамяти. А если нужен только классический RVC — просто поставь `ENABLE_SEED_VC=false`.

### 🎭 Классический RVC (v1 & v2) поверх `rvc-python`
Любишь проверенные обученные голоса? Вся коллекция из 250+ моделей работает из коробки с автоопределением версии (`v1`/`v2`), методами `RMVPE`, `Crepe`, `Harvest`, `PM` и точной подстройкой `pitch`, `index_rate`, `protect`, `rms_mix_rate` и `filter_radius`.

### 🎵 AI-каверы и разделение треков (UVR5)
Включи режим **AI-кавер** и отправь любую песню — или просто скинь **ссылку на YouTube**. Бот сам скачает аудио, отделит вокал от минуса (`Kim_Vocal_2.onnx` + опциональный `DeReverb`), перенесёт вокал выбранным движком (**RVC** или **Seed-VC 44.1 кГц**) и сведёт обратно с регулировкой громкости вокала и инструментала в dB. Нужны просто чистые дорожки? Команда `/separate` вернёт `Vocals` и `Instrumental`.

### 🗣 Локальная озвучка текста (Silero TTS v5.6)
Напиши текст — свежий **Silero TTS v5.6** сам расставит ударения и «ё», прочитает числа словами (ручные ударения работают через `+`, например `з+амок`), а следом RVC или Seed-VC перенесёт речь в голос твоего персонажа или референса.

---

### Всё, что ты любишь (да, это тоже есть)

| | | | |
|---|---|---|---|
| 🎛 Эффекты Spotify Pedalboard | 💾 Личные пресеты в SQLite | 🔍 Живой поиск голосов | 🔄 Hot-reload `/reload` |
| ✂️ Обрезка аудио (FFmpeg) | ⏩ Ускорение / замедление | 🗜 Сжатие в MP3 64k | 🚦 Очередь и лимиты |
| 🎬 Видео и Telegram-кружки | 🎙 Библиотека референсов | 📥 Загрузка с YouTube | 🔒 Белый список юзеров |

---

## Демо в действии (включи звук 🔊)

https://github.com/daswer123/RVC-telegram-bot/assets/22278673/ce3895d2-3208-470c-85f8-f59496cd8185

---

## Быстрый старт за 60 секунд

### Что понадобится
- **Docker** + **Docker Compose v2**
- Для GPU: видеокарта **NVIDIA** (от 8 ГБ VRAM для обоих движков, от 4 ГБ только для RVC) + [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)
- Токен бота от [@BotFather](https://t.me/BotFather)

### Шаг 1. Клонируй и настрой `.env`

```bash
git clone https://github.com/daswer123/RVC-telegram-bot.git
cd RVC-telegram-bot
cp .env.example .env
```

Открой `.env` и впиши свой `BOT_TOKEN` (при желании добавь свой Telegram ID в `ALLOWED_USER_IDS`, чтобы ботом пользовался только ты).

### Шаг 2. Скачай базовые веса и запускай

```bash
# 1) Скачать базовые веса (RVC HuBERT/RMVPE, Silero v5.6, UVR5 Kim_Vocal_2, Seed-VC 44.1k)
docker compose --profile bootstrap run --rm bootstrap

# 2) Запуск на NVIDIA GPU (рекомендуется)
docker compose up -d --build bot
```

> **Лайфхак:** даже если пропустить шаг `bootstrap`, при включённом `AUTO_BOOTSTRAP=true` бот сам докачает недостающие базовые веса при первом старте.

<details>
<summary>💻 Нет видеокарты? Запуск на CPU</summary>

```bash
docker compose --profile cpu up -d --build bot-cpu
```

</details>

<details>
<summary>🐍 Локальный запуск без Docker (Linux / macOS / Windows)</summary>

Требуется **Python 3.10** и установленный `ffmpeg`:

```bash
python3.10 -m venv .venv
source .venv/bin/activate
# Поставь PyTorch 2.4.1 под свою CUDA или CPU с https://pytorch.org
pip install -r requirements.txt
pip install --no-deps seed-vc==0.4.3
pip install onnxruntime-gpu  # или onnxruntime для CPU

python scripts/bootstrap.py
PYTHONPATH=src python -m parodist.main
```

</details>

---

## Пак голосов и мгновенный `/reload`

Для движка **Seed-VC** вообще не нужны `.pth`-модели — просто загрузи 5–20 сек голосовое прямо в Telegram.

Для **RVC** формат папки `MODELS/` на **100% совместим** с v1.0 и авторским паком на 250 голосов:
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

Добавил нового персонажа? Просто скопируй папку в `MODELS/` и нажми **«🔄 Обновить список моделей»** в боте (или `/reload`) — перезапускать контейнер не нужно. Подробнее — в [MODELS/README.md](MODELS/README.md).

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

- `/menu` — главное меню (переключатель RVC ↔ Seed-VC, голоса, референсы, настройки, эффекты, пресеты, инструменты)
- `/separate` — разделить аудио или YouTube-ссылку на `Vocals` и `Instrumental`
- `/reload` — пересканировать папку `MODELS/` на лету
- `/status` — устройство (CUDA/CPU), активный движок в VRAM, число моделей и очередь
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
