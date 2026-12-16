from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

from parodist.bot.context import AppContext
from parodist.bot.handlers.start import render_home_text
from parodist.bot.keyboards import (
    categories_kb,
    characters_in_category_kb,
    main_menu_kb,
    search_results_kb,
)
from parodist.bot.states import BotStates
from parodist.storage.models_catalog import CharacterModel

router = Router(name="characters")


async def _announce_character(message: Message, app: AppContext, user_id: int, char: CharacterModel) -> None:
    s = await app.db.get_settings(user_id)
    s.character_id = char.id
    s.engine = "rvc"
    await app.db.save_settings(user_id, s)
    ref = await app.db.get_reference(user_id, s.reference_id)

    gender_hint = {
        "male": "Мужской голос",
        "female": "Женский голос",
        "child": "Детский голос",
    }.get(char.gender, "")
    caption_parts = [f"🎭 Выбран голос: <b>{char.name}</b> ({char.category})"]
    if char.description:
        caption_parts.append(char.description)
    if gender_hint:
        caption_parts.append(f"<i>{gender_hint}</i>")
    if char.index_path:
        caption_parts.append("✅ FAISS-индекс подключён")
    caption = "\n".join(caption_parts)

    if char.image_path and char.image_path.is_file():
        try:
            await message.answer_photo(
                photo=FSInputFile(char.image_path),
                caption=caption,
            )
        except Exception:
            await message.answer(caption)
    else:
        await message.answer(caption)

    if char.sample_path and char.sample_path.is_file():
        try:
            await message.answer_audio(
                audio=FSInputFile(char.sample_path),
                caption=f"🔊 Пример голоса: {char.name}",
            )
        except Exception:
            pass

    await message.answer(
        render_home_text(app, s, char, ref),
        reply_markup=main_menu_kb(s, char, ref, seed_vc_enabled=app.vc.seed_vc_enabled),
    )


@router.callback_query(F.data.startswith("chars:cats:"))
async def cb_categories(cb: CallbackQuery, app: AppContext) -> None:
    page = int(cb.data.split(":")[2])
    categories = app.catalog.list_categories()
    await cb.answer()
    if not categories:
        if cb.message:
            await cb.message.edit_text(
                "📂 Папка <code>MODELS/</code> пока пуста.\n\n"
                "Положи туда модели в формате <code>MODELS/Категория/Персонаж/*.pth</code> "
                "и нажми «🔄 Обновить список моделей» (или /reload).",
                reply_markup=categories_kb([], 0),
            )
        return
    if cb.message:
        await cb.message.edit_text(
            f"📁 <b>Категории голосов</b> (всего моделей: {app.catalog.total_count}):",
            reply_markup=categories_kb(categories, page),
        )


@router.callback_query(F.data.startswith("chars:cat:"))
async def cb_category_items(cb: CallbackQuery, app: AppContext) -> None:
    _, _, cat_idx_s, page_s = cb.data.split(":")
    cat_idx, page = int(cat_idx_s), int(page_s)
    categories = app.catalog.list_categories()
    if cat_idx >= len(categories):
        await cb.answer("Категория устарела, обнови список.", show_alert=True)
        return
    category = categories[cat_idx]
    models = app.catalog.list_in_category(category)
    s = await app.db.get_settings(cb.from_user.id)
    await cb.answer()
    if cb.message:
        await cb.message.edit_text(
            f"🎭 <b>{category}</b> ({len(models)} голосов):",
            reply_markup=characters_in_category_kb(cat_idx, models, s.character_id, page),
        )


@router.callback_query(F.data.startswith("chars:pick:"))
async def cb_pick_character(cb: CallbackQuery, app: AppContext) -> None:
    _, _, cat_idx_s, item_idx_s = cb.data.split(":")
    cat_idx, item_idx = int(cat_idx_s), int(item_idx_s)
    categories = app.catalog.list_categories()
    if cat_idx >= len(categories):
        await cb.answer("Список устарел, нажми /reload.", show_alert=True)
        return
    models = app.catalog.list_in_category(categories[cat_idx])
    if item_idx >= len(models):
        await cb.answer("Модель не найдена.", show_alert=True)
        return
    char = models[item_idx]
    await cb.answer(f"Выбран голос: {char.name}")
    if cb.message:
        await _announce_character(cb.message, app, cb.from_user.id, char)


@router.callback_query(F.data.startswith("chars:selid:"))
async def cb_pick_search_result(cb: CallbackQuery, app: AppContext) -> None:
    parts = cb.data.split(":", 3)
    cat_idx = int(parts[2])
    folder_prefix = parts[3]
    categories = app.catalog.list_categories()
    if cat_idx >= len(categories):
        await cb.answer("Список устарел.", show_alert=True)
        return
    models = app.catalog.list_in_category(categories[cat_idx])
    char = next((m for m in models if m.pth_path.parent.name.startswith(folder_prefix)), None)
    if char is None:
        await cb.answer("Модель не найдена.", show_alert=True)
        return
    await cb.answer(f"Выбран голос: {char.name}")
    if cb.message:
        await _announce_character(cb.message, app, cb.from_user.id, char)


@router.callback_query(F.data == "chars:search")
async def cb_search_prompt(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(BotStates.waiting_search_query)
    await cb.answer()
    if cb.message:
        await cb.message.answer("🔍 Введи имя или описание голоса для поиска (например: <code>Геральт</code>):")


@router.message(BotStates.waiting_search_query, F.text)
async def msg_search_query(message: Message, state: FSMContext, app: AppContext) -> None:
    await state.clear()
    assert message.from_user is not None
    query = (message.text or "").strip()
    results = app.catalog.search(query, limit=15)
    if not results:
        await message.answer(
            f"Ничего не нашлось по запросу «<b>{query}</b>». Попробуй другое слово или /menu."
        )
        return
    s = await app.db.get_settings(message.from_user.id)
    await message.answer(
        f"🔍 Найдено голосов по запросу «<b>{query}</b>»: {len(results)}",
        reply_markup=search_results_kb(results, app.catalog.list_categories(), s.character_id),
    )
