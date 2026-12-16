from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class BotStates(StatesGroup):
    # Character search
    waiting_search_query = State()

    # Numeric parameter input
    waiting_param_value = State()

    # Silero TTS text input
    waiting_tts_text = State()

    # Preset name input
    waiting_preset_name = State()

    # Separate audio mode (wait for audio/voice/youtube)
    waiting_separate_media = State()

    # Audio tools
    waiting_tool_media = State()
    waiting_trim_range = State()
    waiting_speed_value = State()
