from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from parodist.storage.db import EffectSettings, UserSettings, VoiceReference
from parodist.storage.models_catalog import CharacterModel

PAGE_SIZE = 8


def main_menu_kb(
    settings: UserSettings,
    char: CharacterModel | None,
    ref: VoiceReference | None = None,
    seed_vc_enabled: bool = True,
) -> InlineKeyboardMarkup:
    is_seed = seed_vc_enabled and settings.engine == "seed_vc"
    cover_badge = "ВКЛ 🎵" if settings.cover_mode else "ВЫКЛ"
    b = InlineKeyboardBuilder()

    if seed_vc_enabled:
        engine_label = (
            "✨ Движок: Seed-VC (Zero-Shot 44k)" if is_seed else "🧠 Движок: RVC (.pth модели)"
        )
        b.row(InlineKeyboardButton(text=engine_label, callback_data="seed:toggle_engine"))

    if is_seed:
        ref_label = ref.name if ref else "Не выбран (загрузи 5–20с)"
        b.row(InlineKeyboardButton(text=f"🎙 Референс: {ref_label}", callback_data="seed:refs"))
    else:
        char_label = char.name if char else "Не выбран"
        b.row(InlineKeyboardButton(text=f"🎭 Голос RVC: {char_label}", callback_data="chars:cats:0"))

    if is_seed:
        b.row(
            InlineKeyboardButton(text="➕ Добавить референс", callback_data="seed:ref_add"),
            InlineKeyboardButton(text="🗣 Озвучить текст", callback_data="tts:menu"),
        )
    else:
        b.row(
            InlineKeyboardButton(text="🔍 Поиск голоса", callback_data="chars:search"),
            InlineKeyboardButton(text="🗣 Озвучить текст", callback_data="tts:menu"),
        )

    b.row(
        InlineKeyboardButton(text=f"🎵 AI-кавер: {cover_badge}", callback_data="cover:menu"),
        InlineKeyboardButton(text="🎼 Разделить трек", callback_data="cover:separate"),
    )

    if is_seed:
        b.row(
            InlineKeyboardButton(text="✨ Настройки Seed-VC", callback_data="seed:settings"),
            InlineKeyboardButton(text="🎛 Эффекты", callback_data="fx:menu"),
        )
    else:
        b.row(
            InlineKeyboardButton(text="⚙️ Настройки RVC", callback_data="cfg:menu"),
            InlineKeyboardButton(text="🎛 Эффекты", callback_data="fx:menu"),
        )

    b.row(
        InlineKeyboardButton(text="🛠 Аудио-инструменты", callback_data="tools:menu"),
        InlineKeyboardButton(text="💾 Пресеты", callback_data="presets:menu"),
    )
    if not is_seed:
        b.row(InlineKeyboardButton(text="🔄 Обновить список моделей", callback_data="sys:reload"))
    return b.as_markup()


def references_kb(
    refs: list[VoiceReference], selected_id: int | None
) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="➕ Загрузить новый референс (5–20 сек)", callback_data="seed:ref_add"))
    for ref in refs:
        mark = "✅ " if ref.id == selected_id else ""
        dur = f" ({ref.duration_sec:.0f}с)" if ref.duration_sec > 0 else ""
        b.row(
            InlineKeyboardButton(text=f"{mark}🎙 {ref.name}{dur}", callback_data=f"seed:ref_pick:{ref.id}"),
            InlineKeyboardButton(text="🗑", callback_data=f"seed:ref_del:{ref.id}"),
        )
    b.row(
        InlineKeyboardButton(text="✨ Настройки Seed-VC", callback_data="seed:settings"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="menu:home"),
    )
    return b.as_markup()


def seed_vc_settings_kb(s: UserSettings) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    step_btns = []
    for st, label in ((15, "15 (быстро)"), (30, "30 (баланс)"), (50, "50 (студия)")):
        mark = "✅ " if s.seed_diffusion_steps == st else ""
        step_btns.append(
            InlineKeyboardButton(text=f"{mark}{label}", callback_data=f"seed:steps:{st}")
        )
    b.row(*step_btns)
    b.row(
        InlineKeyboardButton(
            text=f"🎯 Авто-питч (F0): {'ВКЛ ✅' if s.seed_auto_f0_adjust else 'ВЫКЛ'}",
            callback_data="seed:toggle:auto_f0",
        )
    )
    b.row(
        InlineKeyboardButton(
            text=f"🎚 Сдвиг тона: {s.seed_semi_tone_shift:+d} ст.",
            callback_data="cfg:ask:seed_semi_tone_shift",
        ),
        InlineKeyboardButton(
            text=f"🎛 CFG Rate: {s.seed_cfg_rate:.2f}",
            callback_data="cfg:ask:seed_cfg_rate",
        ),
    )
    b.row(
        InlineKeyboardButton(
            text=f"📤 Ответ: {'Голосовое' if s.output_format == 'voice' else 'MP3'}",
            callback_data="seed:toggle:output_format",
        ),
        InlineKeyboardButton(text="🎙 Референсы", callback_data="seed:refs"),
    )
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data="menu:home"))
    return b.as_markup()


def categories_kb(categories: list[str], page: int = 0) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    total_pages = max(1, (len(categories) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    chunk = categories[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]

    for idx, cat in enumerate(chunk, start=page * PAGE_SIZE):
        b.row(InlineKeyboardButton(text=f"📁 {cat}", callback_data=f"chars:cat:{idx}:0"))

    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"chars:cats:{page - 1}"))
    if total_pages > 1:
        nav.append(InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="noop"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"chars:cats:{page + 1}"))
    if nav:
        b.row(*nav)

    b.row(
        InlineKeyboardButton(text="🔍 Поиск", callback_data="chars:search"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="menu:home"),
    )
    return b.as_markup()


def characters_in_category_kb(
    cat_idx: int,
    models: list[CharacterModel],
    selected_id: str | None,
    page: int = 0,
) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    total_pages = max(1, (len(models) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    chunk = models[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]

    for idx, model in enumerate(chunk, start=page * PAGE_SIZE):
        mark = "✅ " if model.id == selected_id else ""
        b.row(
            InlineKeyboardButton(
                text=f"{mark}{model.name}",
                callback_data=f"chars:pick:{cat_idx}:{idx}",
            )
        )

    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(
            InlineKeyboardButton(text="⬅️", callback_data=f"chars:cat:{cat_idx}:{page - 1}")
        )
    if total_pages > 1:
        nav.append(InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="noop"))
    if page < total_pages - 1:
        nav.append(
            InlineKeyboardButton(text="➡️", callback_data=f"chars:cat:{cat_idx}:{page + 1}")
        )
    if nav:
        b.row(*nav)

    b.row(
        InlineKeyboardButton(text="📁 Категории", callback_data="chars:cats:0"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="menu:home"),
    )
    return b.as_markup()


def search_results_kb(
    models: list[CharacterModel], all_categories: list[str], selected_id: str | None
) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for model in models:
        try:
            cat_idx = all_categories.index(model.category)
        except ValueError:
            continue
        mark = "✅ " if model.id == selected_id else ""
        b.row(
            InlineKeyboardButton(
                text=f"{mark}{model.name} ({model.category})",
                callback_data=f"chars:selid:{cat_idx}:{model.pth_path.parent.name[:40]}",
            )
        )
    b.row(
        InlineKeyboardButton(text="🔍 Новый поиск", callback_data="chars:search"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="menu:home"),
    )
    return b.as_markup()


def rvc_settings_kb(s: UserSettings) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(text=f"🎚 Pitch: {s.pitch:+d}", callback_data="cfg:ask:pitch"),
        InlineKeyboardButton(text=f"🧠 Метод: {s.f0_method}", callback_data="cfg:cycle:f0_method"),
    )
    b.row(
        InlineKeyboardButton(
            text=f"🎯 Index: {s.index_rate:.2f}", callback_data="cfg:ask:index_rate"
        ),
        InlineKeyboardButton(
            text=f"🛡 Protect: {s.protect:.2f}", callback_data="cfg:ask:protect"
        ),
    )
    b.row(
        InlineKeyboardButton(
            text=f"📊 RMS Mix: {s.rms_mix_rate:.2f}", callback_data="cfg:ask:rms_mix_rate"
        ),
        InlineKeyboardButton(
            text=f"🏃 Скорость: {s.speech_speed:.2f}x", callback_data="cfg:ask:speech_speed"
        ),
    )
    b.row(
        InlineKeyboardButton(
            text=f"🎚 Filter Radius: {s.filter_radius}",
            callback_data="cfg:ask:filter_radius",
        ),
        InlineKeyboardButton(
            text=f"📤 Ответ: {'Голосовое' if s.output_format == 'voice' else 'MP3'}",
            callback_data="cfg:toggle:output_format",
        ),
    )
    b.row(
        InlineKeyboardButton(text="♻️ Сбросить", callback_data="cfg:reset"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="menu:home"),
    )
    return b.as_markup()


def cover_menu_kb(s: UserSettings) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(
            text=f"🎵 Режим AI-кавера: {'ВКЛ ✅' if s.cover_mode else 'ВЫКЛ'}",
            callback_data="cover:toggle:mode",
        )
    )
    b.row(
        InlineKeyboardButton(
            text=f"🎤 Вокал: {s.vocal_volume_db:+.1f} dB",
            callback_data="cfg:ask:vocal_volume_db",
        ),
        InlineKeyboardButton(
            text=f"🎸 Минус: {s.instrumental_volume_db:+.1f} dB",
            callback_data="cfg:ask:instrumental_volume_db",
        ),
    )
    b.row(
        InlineKeyboardButton(
            text=f"🔇 DeReverb вокала: {'ВКЛ ✅' if s.de_reverb else 'ВЫКЛ'}",
            callback_data="cover:toggle:dereverb",
        )
    )
    b.row(
        InlineKeyboardButton(text="🎼 Просто разделить трек", callback_data="cover:separate"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="menu:home"),
    )
    return b.as_markup()


def effects_menu_kb(fx: EffectSettings) -> InlineKeyboardMarkup:
    def _st(flag: bool) -> str:
        return "✅" if flag else "▫️"

    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(
            text=f"{_st(fx.reverb_on)} Реверб ({fx.reverb_wet_level:.2f})",
            callback_data="fx:toggle:reverb_on",
        ),
        InlineKeyboardButton(
            text=f"{_st(fx.delay_on)} Эхо ({fx.delay_seconds:.2f}s)",
            callback_data="fx:toggle:delay_on",
        ),
    )
    b.row(
        InlineKeyboardButton(
            text=f"{_st(fx.chorus_on)} Хорус",
            callback_data="fx:toggle:chorus_on",
        ),
        InlineKeyboardButton(
            text=f"{_st(fx.compressor_on)} Компрессор",
            callback_data="fx:toggle:compressor_on",
        ),
    )
    b.row(
        InlineKeyboardButton(
            text=f"{_st(fx.highpass_on)} HighPass ({int(fx.highpass_cutoff)}Hz)",
            callback_data="fx:toggle:highpass_on",
        ),
        InlineKeyboardButton(
            text=f"{_st(fx.lowpass_on)} LowPass ({int(fx.lowpass_cutoff)}Hz)",
            callback_data="fx:toggle:lowpass_on",
        ),
    )
    b.row(
        InlineKeyboardButton(
            text=f"{_st(fx.noise_gate_on)} Noise Gate",
            callback_data="fx:toggle:noise_gate_on",
        ),
        InlineKeyboardButton(
            text=f"{_st(fx.pitch_shift_on)} PitchShift ({fx.pitch_shift_semitones:+.1f})",
            callback_data="fx:toggle:pitch_shift_on",
        ),
    )
    b.row(
        InlineKeyboardButton(text="🚫 Выключить все", callback_data="fx:clear"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="menu:home"),
    )
    return b.as_markup()


def tts_menu_kb(s: UserSettings, speakers: list[str]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="✍️ Ввести текст для озвучки", callback_data="tts:input"))
    b.row(
        InlineKeyboardButton(
            text=f"🌐 Язык Silero: {'Русский (v5.6)' if s.silero_language == 'ru' else 'English (v3)'}",
            callback_data="tts:toggle_lang",
        )
    )
    row: list[InlineKeyboardButton] = []
    for sp in speakers:
        mark = "✅ " if sp == s.silero_speaker else ""
        row.append(InlineKeyboardButton(text=f"{mark}{sp}", callback_data=f"tts:speaker:{sp}"))
        if len(row) == 3:
            b.row(*row)
            row = []
    if row:
        b.row(*row)
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data="menu:home"))
    return b.as_markup()


def presets_menu_kb(presets: list[str]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="➕ Сохранить текущие настройки", callback_data="presets:new"))
    for idx, name in enumerate(presets):
        b.row(
            InlineKeyboardButton(text=f"📂 {name}", callback_data=f"presets:load:{idx}"),
            InlineKeyboardButton(text="🗑", callback_data=f"presets:del:{idx}"),
        )
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data="menu:home"))
    return b.as_markup()


def tools_menu_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(text="✂️ Обрезать аудио", callback_data="tools:pick:trim"),
        InlineKeyboardButton(text="⏩ Изменить скорость", callback_data="tools:pick:speed"),
    )
    b.row(
        InlineKeyboardButton(text="🗜 Сжать в MP3 (64k)", callback_data="tools:pick:compress"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="menu:home"),
    )
    return b.as_markup()
