"""Utilidades de audio independientes de Windows (remuestreo, escritura y mezcla de WAV)."""

from __future__ import annotations

import threading
import time
import wave
from pathlib import Path

import numpy as np

TARGET_RATE = 16000  # Whisper trabaja a 16 kHz mono


def int16_to_mono_float(data: bytes, channels: int) -> np.ndarray:
    x = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        usable = len(x) // channels * channels
        x = x[:usable].reshape(-1, channels).mean(axis=1)
    return x


class StreamResampler:
    """Remuestreo lineal por bloques que conserva el estado entre llamadas.

    Convierte audio mono float32 de ``rate_in`` a ``rate_out`` sin cortes entre bloques.
    """

    def __init__(self, rate_in: int, rate_out: int = TARGET_RATE):
        self.ratio = rate_in / rate_out
        self._pos = 0.0  # posición del próximo sample de salida, relativa a self._pending
        self._pending = np.zeros(0, dtype=np.float32)

    def reset(self) -> None:
        self._pos = 0.0
        self._pending = np.zeros(0, dtype=np.float32)

    def process(self, x: np.ndarray) -> np.ndarray:
        buf = np.concatenate([self._pending, x.astype(np.float32, copy=False)])
        last = len(buf) - 1
        if last < 0 or self._pos > last:
            self._pending = buf
            return np.zeros(0, dtype=np.float32)
        n = int(np.floor((last - self._pos) / self.ratio)) + 1
        idx = self._pos + np.arange(n) * self.ratio
        out = np.interp(idx, np.arange(len(buf)), buf).astype(np.float32)
        next_pos = self._pos + n * self.ratio
        keep_from = min(int(np.floor(next_pos)), len(buf))
        self._pending = buf[keep_from:]
        self._pos = next_pos - keep_from
        return out


def float_to_int16_bytes(x: np.ndarray) -> bytes:
    return (np.clip(x, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()


class Track:
    """Pista de grabación que se guarda directamente como WAV mono 16 kHz (≈115 MB por hora)."""

    def __init__(self, path: Path, rate_in: int, channels: int):
        self.path = Path(path)
        self.channels = channels
        self.resampler = StreamResampler(rate_in, TARGET_RATE)
        self.frames_written = 0
        self.level = 0.0  # nivel RMS reciente (0..1) para el vúmetro
        self.last_data_time = time.monotonic()
        self._lock = threading.Lock()
        self._wav = wave.open(str(self.path), "wb")
        self._wav.setnchannels(1)
        self._wav.setsampwidth(2)
        self._wav.setframerate(TARGET_RATE)

    def feed(self, data: bytes) -> None:
        x = int16_to_mono_float(data, self.channels)
        if len(x):
            self.level = float(np.sqrt(np.mean(x * x)))
        y = self.resampler.process(x)
        with self._lock:
            if self._wav is None:
                return
            self._wav.writeframes(float_to_int16_bytes(y))
            self.frames_written += len(y)
            self.last_data_time = time.monotonic()

    def pad_to(self, target_frames: int) -> None:
        """Rellena con silencio hasta ``target_frames``.

        WASAPI en modo loopback no entrega datos mientras no suena nada; sin este
        relleno la pista del sistema se desincronizaría respecto al micrófono.
        """
        with self._lock:
            if self._wav is None:
                return
            missing = target_frames - self.frames_written
            if missing <= 0:
                return
            self._wav.writeframes(b"\x00\x00" * missing)
            self.frames_written += missing
            self.resampler.reset()
            self.level = 0.0

    def close(self) -> None:
        with self._lock:
            if self._wav is not None:
                self._wav.close()
                self._wav = None


def wav_rms(path: Path) -> float:
    """RMS global de un WAV mono 16 bits (para detectar pistas en silencio)."""
    total, count = 0.0, 0
    with wave.open(str(path), "rb") as w:
        while True:
            chunk = w.readframes(TARGET_RATE * 30)
            if not chunk:
                break
            x = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32768.0
            total += float(np.sum(x * x))
            count += len(x)
    return (total / count) ** 0.5 if count else 0.0


def mix_wavs(inputs: list[Path], output: Path, chunk_frames: int = TARGET_RATE * 10) -> Path:
    """Mezcla varios WAV mono 16 kHz en uno solo, procesando por bloques (poca memoria)."""
    readers = [wave.open(str(p), "rb") for p in inputs]
    try:
        with wave.open(str(output), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(TARGET_RATE)
            while True:
                blocks = []
                for r in readers:
                    raw = r.readframes(chunk_frames)
                    blocks.append(np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0)
                n = max(len(b) for b in blocks)
                if n == 0:
                    break
                mixed = np.zeros(n, dtype=np.float32)
                for b in blocks:
                    mixed[: len(b)] += b
                out.writeframes(float_to_int16_bytes(mixed))
    finally:
        for r in readers:
            r.close()
    return output
