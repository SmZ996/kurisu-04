"""Pure stdlib + numpy 30Hz RMS mouth-envelope extraction and demo WAV synthesis."""

from __future__ import annotations

import io
import math
import wave

import numpy as np


def is_wav_bytes(data: bytes | None) -> bool:
    """Return True if raw bytes begin with a standard RIFF/WAVE header."""
    return bool(data) and len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"


def _decode_pcm_to_mono_float(raw_frames: bytes, sampwidth: int, channels: int) -> np.ndarray | None:
    """Decode uncompressed integer PCM bytes into mono float32 samples in [-1.0, 1.0]."""
    if not raw_frames or channels <= 0:
        return None

    if sampwidth == 1:
        # 8-bit PCM is unsigned [0, 255] centered at 128
        arr = (np.frombuffer(raw_frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sampwidth == 2:
        arr = np.frombuffer(raw_frames, dtype="<i2").astype(np.float32) / 32768.0
    elif sampwidth == 3:
        # 24-bit signed little-endian PCM
        raw = np.frombuffer(raw_frames, dtype=np.uint8)
        trim = (len(raw) // 3) * 3
        if trim == 0:
            return None
        triplets = raw[:trim].reshape(-1, 3)
        signed = (
            triplets[:, 0].astype(np.int32)
            | (triplets[:, 1].astype(np.int32) << 8)
            | (triplets[:, 2].astype(np.int32) << 16)
        )
        signed = np.where(signed >= 0x800000, signed - 0x1000000, signed)
        arr = signed.astype(np.float32) / 8388608.0
    elif sampwidth == 4:
        arr = np.frombuffer(raw_frames, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        return None

    if channels > 1:
        usable = (len(arr) // channels) * channels
        if usable == 0:
            return None
        arr = arr[:usable].reshape(-1, channels).mean(axis=1)

    return arr


def extract_wav_mouth_envelope(
    audio_bytes: bytes | None,
    *,
    target_hz: int = 30,
) -> list[float] | None:
    """Extract normalized [0.0, 1.0] RMS mouth-opening envelope from PCM WAV bytes.

    Returns `None` cleanly for compressed formats (MP3/OGG), invalid headers, or
    non-PCM WAV payloads so callers can omit `mouth_envelope` (`exclude_none=True`).
    """
    if not is_wav_bytes(audio_bytes) or target_hz <= 0:
        return None

    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            if wf.getcomptype() != "NONE":
                return None
            sample_rate = wf.getframerate()
            sampwidth = wf.getsampwidth()
            channels = wf.getnchannels()
            n_frames = wf.getnframes()
            if sample_rate <= 0 or n_frames <= 0:
                return None
            raw_frames = wf.readframes(n_frames)
    except (wave.Error, EOFError, ValueError):
        return None

    mono = _decode_pcm_to_mono_float(raw_frames, sampwidth, channels)
    if mono is None or mono.size == 0:
        return None

    # Replace any unexpected non-finite sample defensively.
    mono = np.nan_to_num(mono, nan=0.0, posinf=1.0, neginf=-1.0)

    hop = max(1, int(round(sample_rate / float(target_hz))))
    n_bins = int(math.ceil(mono.size / float(hop)))
    rms_values: list[float] = []
    for idx in range(n_bins):
        segment = mono[idx * hop : (idx + 1) * hop]
        if segment.size == 0:
            continue
        rms = float(np.sqrt(np.mean(np.square(segment, dtype=np.float64))))
        rms_values.append(rms if math.isfinite(rms) and rms > 0.0 else 0.0)

    if not rms_values:
        return None

    peak = max(rms_values)
    if peak <= 1e-6:
        return [0.0 for _ in rms_values]

    # Normalize gently against peak so quiet phrases still drive natural lip motion.
    norm: list[float] = []
    for val in rms_values:
        ratio = val / peak
        if not math.isfinite(ratio):
            ratio = 0.0
        clamped = max(0.0, min(1.0, ratio))
        norm.append(round(clamped, 4))
    return norm


def synthesize_demo_voice_wav(
    *,
    duration_sec: float = 1.25,
    sample_rate: int = 24000,
    envelope_hz: int = 30,
) -> tuple[bytes, list[float]]:
    """Generate a clean speech-cadence modulated PCM WAV in memory for lip-sync demos."""
    duration = max(0.3, min(5.0, float(duration_sec)))
    sr = max(8000, int(sample_rate))
    n_samples = int(round(duration * sr))
    t = np.arange(n_samples, dtype=np.float64) / float(sr)

    # Gentle syllable-like amplitude envelope (3-4 syllables per second + soft pauses).
    syllables = 0.5 + 0.5 * np.sin(2.0 * np.pi * 3.8 * t - np.pi / 2.0)
    phrasing = np.clip(np.sin(np.pi * t / duration), 0.0, 1.0)
    gate = np.where((t > 0.42) & (t < 0.54), 0.12, 1.0)
    env = np.power(np.clip(syllables, 0.0, 1.0), 1.35) * phrasing * gate

    # Pleasant soft voice-like fundamental + harmonics (no harsh clipping).
    f0 = 265.0 + 38.0 * np.sin(2.0 * np.pi * 2.1 * t)
    phase = 2.0 * np.pi * np.cumsum(f0) / float(sr)
    signal = (
        0.58 * np.sin(phase)
        + 0.24 * np.sin(2.0 * phase)
        + 0.12 * np.sin(3.0 * phase)
    ) * env * 0.42

    pcm16 = np.clip(signal * 32767.0, -32767.0, 32767.0).astype("<i2")

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())

    wav_bytes = buf.getvalue()
    envelope = extract_wav_mouth_envelope(wav_bytes, target_hz=envelope_hz) or [0.0]
    return wav_bytes, envelope
