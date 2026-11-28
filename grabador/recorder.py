"""Grabación del audio de Windows (WASAPI loopback) y del micrófono con PyAudioWPatch.

WASAPI loopback es una función estándar de Windows: permite capturar "lo que suena"
por un dispositivo de salida sin drivers ni cables de audio virtuales, y por tanto
sin permisos de administrador.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .audio import TARGET_RATE, Track, mix_wavs


@dataclass
class Device:
    index: int
    name: str
    channels: int
    rate: int


@dataclass
class RecordingResult:
    folder: Path
    system_wav: Path
    mic_wav: Path | None
    mixed_wav: Path
    duration: float


def _pyaudio():
    try:
        import pyaudiowpatch as pyaudio
    except ImportError as exc:  # pragma: no cover - solo en Windows
        raise RuntimeError("PyAudioWPatch no está disponible: la grabación solo funciona en Windows.") from exc
    return pyaudio


def _to_device(info: dict) -> Device:
    return Device(
        index=int(info["index"]),
        name=str(info["name"]),
        channels=int(info["maxInputChannels"]),
        rate=int(info["defaultSampleRate"]),
    )


def list_devices() -> tuple[list[Device], list[Device], Device | None, Device | None]:
    """Devuelve (salidas_loopback, micrófonos, loopback_predeterminado, micro_predeterminado)."""
    pyaudio = _pyaudio()
    p = pyaudio.PyAudio()
    try:
        wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
        loopbacks = [_to_device(d) for d in p.get_loopback_device_info_generator()]
        mics = []
        for i in range(p.get_device_count()):
            d = p.get_device_info_by_index(i)
            if (
                d.get("hostApi") == wasapi["index"]
                and d.get("maxInputChannels", 0) > 0
                and not d.get("isLoopbackDevice", False)
            ):
                mics.append(_to_device(d))

        default_loop = None
        try:
            default_loop = _to_device(p.get_default_wasapi_loopback())
        except Exception:
            out_idx = wasapi.get("defaultOutputDevice", -1)
            if out_idx >= 0:
                speakers = p.get_device_info_by_index(out_idx)["name"]
                default_loop = next((d for d in loopbacks if speakers in d.name), None)
        if default_loop is None and loopbacks:
            default_loop = loopbacks[0]

        default_mic = None
        in_idx = wasapi.get("defaultInputDevice", -1)
        if in_idx >= 0:
            default_mic = next((d for d in mics if d.index == in_idx), None)
        if default_mic is None and mics:
            default_mic = mics[0]
        return loopbacks, mics, default_loop, default_mic
    finally:
        p.terminate()


def find_device(devices: list[Device], name: str, fallback: Device | None) -> Device | None:
    if name:
        for d in devices:
            if d.name == name:
                return d
    return fallback


class Recorder:
    """Graba dos pistas sincronizadas: sistema.wav (lo que suena) y micro.wav (tu voz)."""

    def __init__(self, folder: Path, loopback: Device, mic: Device | None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.loopback = loopback
        self.mic = mic
        self._pa = None
        self._streams = []
        self.system_track: Track | None = None
        self.mic_track: Track | None = None
        self._start = 0.0
        self._stop_event = threading.Event()
        self._monitor: threading.Thread | None = None

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self._start if self._start else 0.0

    @property
    def levels(self) -> tuple[float, float]:
        sys_level = self.system_track.level if self.system_track else 0.0
        mic_level = self.mic_track.level if self.mic_track else 0.0
        return sys_level, mic_level

    def _open(self, device: Device, track: Track):
        pyaudio = _pyaudio()

        def callback(in_data, frame_count, time_info, status):
            track.feed(in_data)
            return (None, pyaudio.paContinue)

        return self._pa.open(
            format=pyaudio.paInt16,
            channels=device.channels,
            rate=device.rate,
            input=True,
            input_device_index=device.index,
            frames_per_buffer=int(device.rate * 0.05),
            stream_callback=callback,
        )

    def start(self) -> None:
        pyaudio = _pyaudio()
        self._pa = pyaudio.PyAudio()
        self.system_track = Track(self.folder / "sistema.wav", self.loopback.rate, self.loopback.channels)
        if self.mic is not None:
            self.mic_track = Track(self.folder / "micro.wav", self.mic.rate, self.mic.channels)
        self._start = time.monotonic()
        try:
            self._streams.append(self._open(self.loopback, self.system_track))
            if self.mic is not None:
                self._streams.append(self._open(self.mic, self.mic_track))
        except Exception:
            self._cleanup()
            raise
        self._monitor = threading.Thread(target=self._monitor_loop, daemon=True)
        self._monitor.start()

    def _tracks(self) -> list[Track]:
        return [t for t in (self.system_track, self.mic_track) if t is not None]

    def _monitor_loop(self) -> None:
        while not self._stop_event.wait(0.25):
            now = time.monotonic()
            target = int((now - self._start) * TARGET_RATE)
            for track in self._tracks():
                behind = target - track.frames_written
                if behind > TARGET_RATE // 2 and now - track.last_data_time > 0.3:
                    track.pad_to(target)
                if now - track.last_data_time > 0.3:
                    track.level = 0.0

    def _cleanup(self) -> None:
        for s in self._streams:
            try:
                s.stop_stream()
                s.close()
            except Exception:
                pass
        self._streams = []
        if self._pa is not None:
            self._pa.terminate()
            self._pa = None

    def stop(self) -> RecordingResult:
        duration = self.elapsed
        self._stop_event.set()
        if self._monitor:
            self._monitor.join(timeout=2)
        self._cleanup()
        tracks = self._tracks()
        final = max(t.frames_written for t in tracks)
        for t in tracks:
            t.pad_to(final)
            t.close()
        mixed = mix_wavs([t.path for t in tracks], self.folder / "mezcla.wav")
        return RecordingResult(
            folder=self.folder,
            system_wav=self.system_track.path,
            mic_wav=self.mic_track.path if self.mic_track else None,
            mixed_wav=mixed,
            duration=duration,
        )
