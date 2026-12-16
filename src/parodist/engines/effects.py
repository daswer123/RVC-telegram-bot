from __future__ import annotations

from pathlib import Path

import numpy as np
from pedalboard import (
    Chorus,
    Compressor,
    Delay,
    HighpassFilter,
    LowpassFilter,
    NoiseGate,
    Pedalboard,
    PitchShift,
    Reverb,
)
from pedalboard.io import AudioFile

from parodist.storage.db import EffectSettings


def apply_effects(input_wav: Path, output_wav: Path, cfg: EffectSettings) -> Path:
    """Apply configured Spotify Pedalboard audio effects to a WAV file."""
    board = Pedalboard([])

    if cfg.highpass_on:
        board.append(HighpassFilter(cutoff_frequency_hz=cfg.highpass_cutoff))
    if cfg.lowpass_on:
        board.append(LowpassFilter(cutoff_frequency_hz=cfg.lowpass_cutoff))
    if cfg.noise_gate_on:
        board.append(NoiseGate(threshold_db=cfg.noise_gate_threshold))
    if cfg.compressor_on:
        board.append(
            Compressor(threshold_db=cfg.compressor_threshold, ratio=cfg.compressor_ratio)
        )
    if cfg.reverb_on:
        board.append(Reverb(room_size=cfg.reverb_room_size, wet_level=cfg.reverb_wet_level))
    if cfg.delay_on:
        board.append(Delay(delay_seconds=cfg.delay_seconds, mix=cfg.delay_mix))
    if cfg.chorus_on:
        board.append(Chorus(rate_hz=cfg.chorus_rate, depth=cfg.chorus_depth))
    if cfg.pitch_shift_on and cfg.pitch_shift_semitones != 0.0:
        board.append(PitchShift(semitones=cfg.pitch_shift_semitones))

    with AudioFile(str(input_wav)) as f:
        audio = f.read(f.frames)
        samplerate = f.samplerate
        num_channels = f.num_channels

    if len(board) == 0:
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        with AudioFile(str(output_wav), "w", samplerate, num_channels) as out:
            out.write(audio)
        return output_wav

    # Add a short silence tail so reverb/delay tails do not get clipped
    if cfg.reverb_on or cfg.delay_on:
        tail = np.zeros((num_channels, int(samplerate * 1.2)), dtype=audio.dtype)
        audio = np.concatenate([audio, tail], axis=1)

    effected = board(audio, samplerate, reset=True)
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    with AudioFile(str(output_wav), "w", samplerate, num_channels) as out:
        out.write(effected)
    return output_wav
