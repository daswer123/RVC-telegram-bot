from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from parodist.bot.context import AppContext
from parodist.bot.keyboards import (
    cover_menu_kb,
    effects_menu_kb,
    presets_menu_kb,
    rvc_settings_kb,
)
from parodist.bot.states import BotStates
from parodist.storage.db import EffectSettings, UserSettings

router = Router(name="settings")

F0_METHODS = ["rmvpe", "harvest", "crepe", "pm"]

PARAM_SPECS: dict[str, tuple[str, float, float, type]] = {
    "pitch": ("Сдвиг тона (полутоны, от -24 до +24, напр. 0 или +12)", -24, 24, int),
    "index_rate": ("Index Rate — влияние акцента модели (от 0.0 до 1.0)", 0.0, 1.0, float),
    "protect": ("Protect Voiceless — защита согласных (от 0.0 до 0.5)", 0.0, 0.5, float),
    "rms_mix_rate": ("RMS Mix Rate — баланс громкости (от 0.0 до 1.0)", 0.0, 1.0, float),
    "filter_radius": ("Filter Radius — медианный фильтр F0 (целое от 0 до 7)", 0, 7, int),
    "speech_speed": ("Скорость речи (от 0.5 до 2.0, по умолчанию 1.0)", 0.5, 2.0, float),
    "vocal_volume_db": ("Громкость вокала в AI-кавере (dB, от -15 до +15)", -15.0, 15.0, float),
    "instrumental_volume_db": ("Громкость минуса в AI-кавере (dB, от -15 до +15)", -15.0, 15.0, float),
    "seed_semi_tone_shift": ("Seed-VC сдвиг тона (полутоны, от -24 до +24, напр. 0 или +2)", -24, 24, int),
    "seed_cfg_rate": ("Seed-VC CFG Rate — похожесть на референс (от 0.0 до 1.0, обычно 0.7)", 0.0, 1.0, float),
}


def _rvc_settings_text(s: UserSettings) -> str:
    return (
        "⚙️ <b>Настройки RVC</b>\n\n"
        f"• <b>Pitch:</b> <code>{s.pitch:+d}</code> (муж→жен обычно +12, жен→муж -12)\n"
        f"• <b>Метод F0:</b> <code>{s.f0_method}</code> (рекомендуется rmvpe)\n"
        f"• <b>Index Rate:</b> <code>{s.index_rate:.2f}</code>\n"
        f"• <b>Protect:</b> <code>{s.protect:.2f}</code>\n"
        f"• <b>RMS Mix:</b> <code>{s.rms_mix_rate:.2f}</code>\n"
        f"• <b>Скорость речи:</b> <code>{s.speech_speed:.2f}x</code>\n"
        f"• <b>Filter Radius:</b> <code>{s.filter_radius}</code>\n"
        f"• <b>Формат ответа:</b> {'голосовое (OGG)' if s.output_format == 'voice' else 'аудио (MP3)'}"
    )


def _cover_menu_text(s: UserSettings) -> str:
    return (
        "🎵 <b>AI-кавер и разделение трека</b>\n\n"
        "Когда режим AI-кавера <b>включён</b>, любой отправленный трек или ссылка на YouTube "
        "автоматически разделится на вокал и инструментал (UVR5), вокал заменится на голос "
        "выбранного персонажа и сведётся обратно с минусом.\n\n"
        f"• Режим AI-кавера: <b>{'ВКЛ' if s.cover_mode else 'ВЫКЛ'}</b>\n"
        f"• Громкость вокала: <code>{s.vocal_volume_db:+.1f} dB</code>\n"
        f"• Громкость минуса: <code>{s.instrumental_volume_db:+.1f} dB</code>\n"
        f"• DeReverb вокала: <b>{'ВКЛ' if s.de_reverb else 'ВЫКЛ'}</b>"
    )


@router.callback_query(F.data == "cfg:menu")
async def cb_cfg_menu(cb: CallbackQuery, app: AppContext) -> None:
    s = await app.db.get_settings(cb.from_user.id)
    await cb.answer()
    if cb.message:
        await cb.message.edit_text(_rvc_settings_text(s), reply_markup=rvc_settings_kb(s))


@router.callback_query(F.data == "cfg:cycle:f0_method")
async def cb_cycle_f0(cb: CallbackQuery, app: AppContext) -> None:
    s = await app.db.get_settings(cb.from_user.id)
    idx = F0_METHODS.index(s.f0_method) if s.f0_method in F0_METHODS else 0
    s.f0_method = F0_METHODS[(idx + 1) % len(F0_METHODS)]
    await app.db.save_settings(cb.from_user.id, s)
    await cb.answer(f"Метод: {s.f0_method}")
    if cb.message:
        await cb.message.edit_text(_rvc_settings_text(s), reply_markup=rvc_settings_kb(s))


@router.callback_query(F.data.startswith("cfg:toggle:"))
async def cb_cfg_toggle(cb: CallbackQuery, app: AppContext) -> None:
    field_name = cb.data.split(":")[2]
    s = await app.db.get_settings(cb.from_user.id)
    if field_name == "autotune":
        s.autotune = not s.autotune
    elif field_name == "output_format":
        s.output_format = "audio" if s.output_format == "voice" else "voice"
    await app.db.save_settings(cb.from_user.id, s)
    await cb.answer("Сохранено")
    if cb.message:
        await cb.message.edit_text(_rvc_settings_text(s), reply_markup=rvc_settings_kb(s))


@router.callback_query(F.data == "cfg:reset")
async def cb_cfg_reset(cb: CallbackQuery, app: AppContext) -> None:
    s = await app.db.reset_settings(cb.from_user.id)
    await cb.answer("Настройки сброшены")
    if cb.message:
        await cb.message.edit_text(_rvc_settings_text(s), reply_markup=rvc_settings_kb(s))


@router.callback_query(F.data.startswith("cfg:ask:"))
async def cb_cfg_ask(cb: CallbackQuery, state: FSMContext) -> None:
    param = cb.data.split(":")[2]
    spec = PARAM_SPECS.get(param)
    if not spec:
        await cb.answer("Неизвестный параметр", show_alert=True)
        return
    await state.set_state(BotStates.waiting_param_value)
    await state.update_data(param_name=param)
    await cb.answer()
    if cb.message:
        await cb.message.answer(f"✏️ Введи значение для <b>{param}</b>:\n{spec[0]}")


@router.message(BotStates.waiting_param_value, F.text)
async def msg_param_value(message: Message, state: FSMContext, app: AppContext) -> None:
    assert message.from_user is not None
    data = await state.get_data()
    param = data.get("param_name")
    spec = PARAM_SPECS.get(param or "")
    if not spec:
        await state.clear()
        return

    _, low, high, cast_type = spec
    raw = (message.text or "").strip().replace(",", ".")
    try:
        val = cast_type(float(raw)) if cast_type is int else float(raw)
        if not (low <= val <= high):
            raise ValueError()
    except ValueError:
        await message.answer(f"⚠️ Введи число в диапазоне от <code>{low}</code> до <code>{high}</code>.")
        return

    await state.clear()
    s = await app.db.get_settings(message.from_user.id)
    setattr(s, param, val)
    await app.db.save_settings(message.from_user.id, s)

    if param in ("vocal_volume_db", "instrumental_volume_db"):
        await message.answer(
            f"✅ Сохранено: <b>{param}</b> = <code>{val}</code>\n\n" + _cover_menu_text(s),
            reply_markup=cover_menu_kb(s),
        )
    elif param in ("seed_semi_tone_shift", "seed_cfg_rate"):
        from parodist.bot.handlers.seed_vc import render_seed_settings_text
        from parodist.bot.keyboards import seed_vc_settings_kb

        await message.answer(
            f"✅ Сохранено: <b>{param}</b> = <code>{val}</code>\n\n"
            + render_seed_settings_text(s, app.settings.seed_vc_model),
            reply_markup=seed_vc_settings_kb(s),
        )
    else:
        await message.answer(
            f"✅ Сохранено: <b>{param}</b> = <code>{val}</code>\n\n" + _rvc_settings_text(s),
            reply_markup=rvc_settings_kb(s),
        )


# --- AI Cover menu ---


@router.callback_query(F.data == "cover:menu")
async def cb_cover_menu(cb: CallbackQuery, app: AppContext) -> None:
    s = await app.db.get_settings(cb.from_user.id)
    await cb.answer()
    if cb.message:
        await cb.message.edit_text(_cover_menu_text(s), reply_markup=cover_menu_kb(s))


@router.callback_query(F.data.startswith("cover:toggle:"))
async def cb_cover_toggle(cb: CallbackQuery, app: AppContext) -> None:
    what = cb.data.split(":")[2]
    s = await app.db.get_settings(cb.from_user.id)
    if what == "mode":
        s.cover_mode = not s.cover_mode
    elif what == "dereverb":
        s.de_reverb = not s.de_reverb
    await app.db.save_settings(cb.from_user.id, s)
    await cb.answer("Обновлено")
    if cb.message:
        await cb.message.edit_text(_cover_menu_text(s), reply_markup=cover_menu_kb(s))


# --- Effects menu ---


@router.callback_query(F.data == "fx:menu")
async def cb_fx_menu(cb: CallbackQuery, app: AppContext) -> None:
    s = await app.db.get_settings(cb.from_user.id)
    await cb.answer()
    if cb.message:
        await cb.message.edit_text(
            "🎛 <b>Пост-эффекты (Spotify Pedalboard)</b>\n\n"
            "Нажми на эффект, чтобы включить или выключить его в цепочке обработки:",
            reply_markup=effects_menu_kb(s.effects),
        )


@router.callback_query(F.data.startswith("fx:toggle:"))
async def cb_fx_toggle(cb: CallbackQuery, app: AppContext) -> None:
    attr = cb.data.split(":")[2]
    s = await app.db.get_settings(cb.from_user.id)
    if hasattr(s.effects, attr):
        setattr(s.effects, attr, not getattr(s.effects, attr))
        await app.db.save_settings(cb.from_user.id, s)
    await cb.answer("Обновлено")
    if cb.message:
        await cb.message.edit_reply_markup(reply_markup=effects_menu_kb(s.effects))


@router.callback_query(F.data == "fx:clear")
async def cb_fx_clear(cb: CallbackQuery, app: AppContext) -> None:
    s = await app.db.get_settings(cb.from_user.id)
    s.effects = EffectSettings()
    await app.db.save_settings(cb.from_user.id, s)
    await cb.answer("Все эффекты выключены")
    if cb.message:
        await cb.message.edit_reply_markup(reply_markup=effects_menu_kb(s.effects))


# --- Presets ---


@router.callback_query(F.data == "presets:menu")
async def cb_presets_menu(cb: CallbackQuery, app: AppContext) -> None:
    presets = await app.db.list_presets(cb.from_user.id)
    await cb.answer()
    if cb.message:
        await cb.message.edit_text(
            "💾 <b>Мои пресеты</b>\n\n"
            "Сохраняй удачные связки голоса, пича, RVC-параметров и эффектов в один клик:",
            reply_markup=presets_menu_kb(presets),
        )


@router.callback_query(F.data == "presets:new")
async def cb_preset_new(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(BotStates.waiting_preset_name)
    await cb.answer()
    if cb.message:
        await cb.message.answer("💾 Введи название для нового пресета (до 32 символов):")


@router.message(BotStates.waiting_preset_name, F.text)
async def msg_preset_name(message: Message, state: FSMContext, app: AppContext) -> None:
    assert message.from_user is not None
    name = (message.text or "").strip()[:32]
    if not name:
        await message.answer("Название не может быть пустым.")
        return
    await state.clear()
    s = await app.db.get_settings(message.from_user.id)
    await app.db.save_preset(message.from_user.id, name, s)
    presets = await app.db.list_presets(message.from_user.id)
    await message.answer(
        f"✅ Пресет «<b>{name}</b>» сохранён!",
        reply_markup=presets_menu_kb(presets),
    )


@router.callback_query(F.data.startswith("presets:load:"))
async def cb_preset_load(cb: CallbackQuery, app: AppContext) -> None:
    idx = int(cb.data.split(":")[2])
    presets = await app.db.list_presets(cb.from_user.id)
    if idx >= len(presets):
        await cb.answer("Пресет не найден", show_alert=True)
        return
    name = presets[idx]
    await app.db.load_preset(cb.from_user.id, name)
    await cb.answer(f"Загружен пресет «{name}»", show_alert=True)


@router.callback_query(F.data.startswith("presets:del:"))
async def cb_preset_del(cb: CallbackQuery, app: AppContext) -> None:
    idx = int(cb.data.split(":")[2])
    presets = await app.db.list_presets(cb.from_user.id)
    if idx >= len(presets):
        await cb.answer("Пресет не найден", show_alert=True)
        return
    name = presets[idx]
    await app.db.delete_preset(cb.from_user.id, name)
    presets = await app.db.list_presets(cb.from_user.id)
    await cb.answer(f"Удалён пресет «{name}»")
    if cb.message:
        await cb.message.edit_reply_markup(reply_markup=presets_menu_kb(presets))
