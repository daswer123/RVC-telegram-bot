from __future__ import annotations

import gc
import logging
import os
import threading
from contextlib import nullcontext
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
import torch
import torchaudio
import yaml

logger = logging.getLogger(__name__)

# Official Plachta/Seed-VC checkpoints on HuggingFace
SEED_VC_PRESETS: dict[str, dict[str, object]] = {
    "singing_44k": {
        "repo_id": "Plachta/Seed-VC",
        "checkpoint": "DiT_seed_v2_uvit_whisper_base_f0_44k_bigvgan_pruned_ft_ema_v2.pth",
        "config": "config_dit_mel_seed_uvit_whisper_base_f0_44k.yml",
        "vocoder_repo": "nvidia/bigvgan_v2_44khz_128band_512x",
        "f0_condition": True,
        "sr": 44100,
    },
    "speech_22k": {
        "repo_id": "Plachta/Seed-VC",
        "checkpoint": "DiT_seed_v2_uvit_whisper_small_wavenet_bigvgan_pruned.pth",
        "config": "config_dit_mel_seed_uvit_whisper_small_wavenet.yml",
        "vocoder_repo": "nvidia/bigvgan_v2_22khz_80band_256x",
        "f0_condition": False,
        "sr": 22050,
    },
}


def _crossfade(chunk1: np.ndarray, chunk2: np.ndarray, overlap: int) -> np.ndarray:
    fade_out = np.cos(np.linspace(0, np.pi / 2, overlap)) ** 2
    fade_in = np.cos(np.linspace(0, np.pi / 2, overlap))[::-1] ** 2
    if len(chunk2) < overlap:
        chunk2[: len(chunk2)] = (
            chunk2[: len(chunk2)] * fade_in[: len(chunk2)]
            + chunk1[-overlap : -overlap + len(chunk2)] * fade_out[: len(chunk2)]
        )
    else:
        chunk2[:overlap] = chunk2[:overlap] * fade_in + chunk1[-overlap:] * fade_out
    return chunk2


class SeedVCAdapter:
    """Zero-shot voice & singing conversion adapter built on top of `seed-vc` (44.1 kHz BigVGAN)."""

    def __init__(
        self,
        assets_dir: Path,
        device: str,
        is_half: bool = True,
        model_preset: str = "singing_44k",
    ) -> None:
        self.assets_dir = assets_dir
        self.device = torch.device("cuda:0" if device.startswith("cuda") else "cpu")
        self.is_half = is_half and self.device.type == "cuda"
        self.model_preset = model_preset if model_preset in SEED_VC_PRESETS else "singing_44k"
        self._lock = threading.Lock()

        # Lazily loaded models (only the active preset is loaded to keep VRAM low)
        self._dit = None
        self._vocoder = None
        self._whisper = None
        self._whisper_extractor = None
        self._campplus = None
        self._rmvpe = None
        self._to_mel = None
        self._sr: int = int(SEED_VC_PRESETS[self.model_preset]["sr"])  # type: ignore[arg-type]
        self._hop_length: int = 512 if self._sr == 44100 else 256
        self._f0_condition: bool = bool(SEED_VC_PRESETS[self.model_preset]["f0_condition"])

    @property
    def is_loaded(self) -> bool:
        return self._dit is not None

    def _ensure_loaded(self) -> None:
        if self._dit is not None:
            return

        # Keep HuggingFace downloads inside ASSETS_DIR/seed_vc so Docker volumes persist them
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_HUB_CACHE", str(self.assets_dir / "hf_cache"))

        from seed_vc.hf_utils import load_custom_model_from_hf
        from seed_vc.modules.audio import mel_spectrogram
        from seed_vc.modules.bigvgan import bigvgan
        from seed_vc.modules.campplus.DTDNN import CAMPPlus
        from seed_vc.modules.commons import build_model, load_checkpoint, recursive_munch
        from transformers import AutoFeatureExtractor, WhisperModel

        preset = SEED_VC_PRESETS[self.model_preset]
        logger.info(
            "Loading Seed-VC (%s, %d Hz) on %s (fp16=%s)...",
            self.model_preset,
            self._sr,
            self.device,
            self.is_half,
        )

        # 1. DiT model
        ckpt_path, cfg_path = load_custom_model_from_hf(
            str(preset["repo_id"]),
            str(preset["checkpoint"]),
            str(preset["config"]),
        )
        with open(cfg_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        model_params = recursive_munch(config["model_params"])
        model_params.dit_type = "DiT"
        dit = build_model(model_params, stage="DiT")
        self._sr = int(config["preprocess_params"]["sr"])
        self._hop_length = int(config["preprocess_params"]["spect_params"]["hop_length"])

        dit, _, _, _ = load_checkpoint(
            dit,
            None,
            ckpt_path,
            load_only_params=True,
            ignore_modules=[],
            is_distributed=False,
        )
        for key in dit:
            dit[key].eval()
            dit[key].to(self.device)
        dit.cfm.estimator.setup_caches(max_batch_size=1, max_seq_length=8192)
        self._dit = dit

        spect = config["preprocess_params"]["spect_params"]
        mel_args = {
            "n_fft": spect["n_fft"],
            "win_size": spect["win_length"],
            "hop_size": spect["hop_length"],
            "num_mels": spect["n_mels"],
            "sampling_rate": self._sr,
            "fmin": 0,
            "fmax": None,
            "center": False,
        }
        self._to_mel = lambda x: mel_spectrogram(x, **mel_args)

        # 2. Whisper semantic encoder
        whisper_name = (
            model_params.speech_tokenizer.whisper_name
            if hasattr(model_params, "speech_tokenizer")
            and hasattr(model_params.speech_tokenizer, "whisper_name")
            else "openai/whisper-small"
        )
        whisper_dtype = torch.float16 if self.is_half else torch.float32
        whisper = WhisperModel.from_pretrained(whisper_name, torch_dtype=whisper_dtype).to(
            self.device
        )
        del whisper.decoder
        whisper.eval()
        self._whisper = whisper
        self._whisper_extractor = AutoFeatureExtractor.from_pretrained(whisper_name)

        # 3. CAMPPlus speaker style encoder
        campplus_ckpt = load_custom_model_from_hf(
            "funasr/campplus", "campplus_cn_common.bin", config_filename=None
        )
        campplus = CAMPPlus(feat_dim=80, embedding_size=192)
        campplus.load_state_dict(torch.load(campplus_ckpt, map_location="cpu", weights_only=False))
        campplus.eval().to(self.device)
        self._campplus = campplus

        # 4. BigVGAN vocoder (only the matching 44k or 22k vocoder)
        vocoder = bigvgan.BigVGAN.from_pretrained(
            str(preset["vocoder_repo"]), use_cuda_kernel=False
        )
        vocoder.remove_weight_norm()
        vocoder.eval().to(self.device)
        self._vocoder = vocoder

        # 5. RMVPE F0 extractor (for F0-conditioned singing model)
        if self._f0_condition:
            from seed_vc.modules.rmvpe import RMVPE

            rmvpe_path = load_custom_model_from_hf("lj1995/VoiceConversionWebUI", "rmvpe.pt", None)
            self._rmvpe = RMVPE(rmvpe_path, is_half=False, device=self.device)

        logger.info("Seed-VC (%s) loaded successfully.", self.model_preset)

    def unload(self) -> None:
        """Unload all Seed-VC neural networks and release GPU VRAM."""
        with self._lock:
            if self._dit is None and self._vocoder is None:
                return
            logger.info("Unloading Seed-VC engine to free memory/VRAM...")
            self._dit = None
            self._vocoder = None
            self._whisper = None
            self._whisper_extractor = None
            self._campplus = None
            self._rmvpe = None
            self._to_mel = None
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def _extract_whisper_semantic(self, waves_16k: torch.Tensor) -> torch.Tensor:
        """Extract Whisper encoder hidden features in <=30s chunks."""
        assert self._whisper is not None and self._whisper_extractor is not None
        sr_16k = 16000
        chunk_len = sr_16k * 30
        wav_np = waves_16k.squeeze(0).cpu().numpy()

        if len(wav_np) <= chunk_len:
            inputs = self._whisper_extractor(
                [wav_np], return_tensors="pt", return_attention_mask=True, sampling_rate=sr_16k
            )
            feats = self._whisper._mask_input_features(
                inputs.input_features, attention_mask=inputs.attention_mask
            ).to(self.device)
            if self.is_half:
                feats = feats.half()
            with torch.no_grad():
                enc = self._whisper.encoder(feats, output_hidden_states=True)
            out = enc.last_hidden_state.to(torch.float32)
            valid_len = int(len(wav_np) / 320) + 1
            return out[:, :valid_len]

        parts: list[torch.Tensor] = []
        offset = 0
        while offset < len(wav_np):
            seg = wav_np[offset : offset + chunk_len]
            inputs = self._whisper_extractor(
                [seg], return_tensors="pt", return_attention_mask=True, sampling_rate=sr_16k
            )
            feats = self._whisper._mask_input_features(
                inputs.input_features, attention_mask=inputs.attention_mask
            ).to(self.device)
            if self.is_half:
                feats = feats.half()
            with torch.no_grad():
                enc = self._whisper.encoder(feats, output_hidden_states=True)
            out = enc.last_hidden_state.to(torch.float32)
            valid_len = int(len(seg) / 320) + 1
            parts.append(out[:, :valid_len])
            offset += chunk_len
        return torch.cat(parts, dim=1)

    @torch.no_grad()
    def convert(
        self,
        input_wav: Path,
        output_wav: Path,
        reference_wav: Path,
        diffusion_steps: int = 30,
        cfg_rate: float = 0.7,
        auto_f0_adjust: bool = True,
        semi_tone_shift: int = 0,
        length_adjust: float = 1.0,
    ) -> Path:
        """Zero-shot voice & singing conversion using a 5-25s reference voice sample."""
        if not reference_wav.is_file():
            raise FileNotFoundError(f"Голосовой референс не найден: {reference_wav}")

        with self._lock:
            self._ensure_loaded()
            assert (
                self._dit is not None
                and self._vocoder is not None
                and self._campplus is not None
                and self._to_mel is not None
            )

            sr = self._sr
            hop_length = self._hop_length
            overlap_frame_len = 16
            overlap_wave_len = overlap_frame_len * hop_length
            max_context_window = sr // hop_length * 30

            # Load source and reference audio (cap reference at 25s as recommended by Seed-VC)
            src_np, _ = librosa.load(str(input_wav), sr=sr, mono=True)
            ref_np, _ = librosa.load(str(reference_wav), sr=sr, mono=True)
            ref_np = ref_np[: sr * 25]

            source_audio = torch.tensor(src_np, dtype=torch.float32).unsqueeze(0).to(self.device)
            ref_audio = torch.tensor(ref_np, dtype=torch.float32).unsqueeze(0).to(self.device)

            ref_16k = torchaudio.functional.resample(ref_audio, sr, 16000)
            src_16k = torchaudio.functional.resample(source_audio, sr, 16000)

            s_alt = self._extract_whisper_semantic(src_16k)
            s_ori = self._extract_whisper_semantic(ref_16k)

            mel = self._to_mel(source_audio.float())
            mel2 = self._to_mel(ref_audio.float())

            target_lengths = torch.LongTensor([int(mel.size(2) * length_adjust)]).to(self.device)
            target2_lengths = torch.LongTensor([mel2.size(2)]).to(self.device)

            # Speaker embedding via CAMPPlus
            feat2 = torchaudio.compliance.kaldi.fbank(
                ref_16k, num_mel_bins=80, dither=0, sample_frequency=16000
            )
            feat2 = feat2 - feat2.mean(dim=0, keepdim=True)
            style2 = self._campplus(feat2.unsqueeze(0))

            # F0 extraction & singing pitch alignment
            if self._f0_condition and self._rmvpe is not None:
                f0_ori_np = self._rmvpe.infer_from_audio(ref_16k[0], thred=0.03)
                f0_alt_np = self._rmvpe.infer_from_audio(src_16k[0], thred=0.03)
                f0_ori = torch.from_numpy(f0_ori_np).float().to(self.device)[None]
                f0_alt = torch.from_numpy(f0_alt_np).float().to(self.device)[None]

                voiced_ori = f0_ori[f0_ori > 1]
                voiced_alt = f0_alt[f0_alt > 1]
                log_f0_alt = torch.log(f0_alt + 1e-5)
                shifted_log_f0_alt = log_f0_alt.clone()

                if auto_f0_adjust and voiced_ori.numel() > 0 and voiced_alt.numel() > 0:
                    med_ori = torch.median(torch.log(voiced_ori + 1e-5))
                    med_alt = torch.median(torch.log(voiced_alt + 1e-5))
                    shifted_log_f0_alt[f0_alt > 1] = log_f0_alt[f0_alt > 1] - med_alt + med_ori

                shifted_f0_alt = torch.exp(shifted_log_f0_alt)
                if semi_tone_shift != 0:
                    factor = 2 ** (semi_tone_shift / 12.0)
                    shifted_f0_alt[f0_alt > 1] = shifted_f0_alt[f0_alt > 1] * factor
            else:
                f0_ori = None
                shifted_f0_alt = None

            cond, _, _, _, _ = self._dit.length_regulator(
                s_alt, ylens=target_lengths, n_quantizers=3, f0=shifted_f0_alt
            )
            prompt_condition, _, _, _, _ = self._dit.length_regulator(
                s_ori, ylens=target2_lengths, n_quantizers=3, f0=f0_ori
            )

            max_source_window = max(hop_length, max_context_window - mel2.size(2))
            processed_frames = 0
            generated_chunks: list[np.ndarray] = []
            previous_chunk: np.ndarray | None = None

            autocast_ctx = (
                torch.autocast(device_type="cuda", dtype=torch.float16)
                if self.is_half
                else nullcontext()
            )

            while processed_frames < cond.size(1):
                chunk_cond = cond[:, processed_frames : processed_frames + max_source_window]
                is_last = processed_frames + max_source_window >= cond.size(1)
                cat_cond = torch.cat([prompt_condition, chunk_cond], dim=1)

                with autocast_ctx:
                    vc_target = self._dit.cfm.inference(
                        cat_cond,
                        torch.LongTensor([cat_cond.size(1)]).to(self.device),
                        mel2,
                        style2,
                        None,
                        int(diffusion_steps),
                        inference_cfg_rate=float(cfg_rate),
                    )
                    vc_target = vc_target[:, :, mel2.size(-1) :]

                vc_wave = self._vocoder(vc_target.float()).squeeze().cpu().numpy()
                if vc_wave.ndim > 1:
                    vc_wave = vc_wave[0]

                if previous_chunk is None:
                    if is_last:
                        generated_chunks.append(vc_wave)
                        break
                    generated_chunks.append(vc_wave[:-overlap_wave_len])
                    previous_chunk = vc_wave[-overlap_wave_len:]
                    processed_frames += vc_target.size(2) - overlap_frame_len
                elif is_last:
                    blended = _crossfade(previous_chunk, vc_wave, overlap_wave_len)
                    generated_chunks.append(blended)
                    break
                else:
                    blended = _crossfade(previous_chunk, vc_wave[:-overlap_wave_len], overlap_wave_len)
                    generated_chunks.append(blended)
                    previous_chunk = vc_wave[-overlap_wave_len:]
                    processed_frames += vc_target.size(2) - overlap_frame_len

            full_audio = np.concatenate(generated_chunks).astype(np.float32)
            peak = float(np.abs(full_audio).max())
            if peak > 0.99:
                full_audio = full_audio / (peak / 0.99)

            output_wav.parent.mkdir(parents=True, exist_ok=True)
            sf.write(str(output_wav), full_audio, sr)
            return output_wav
