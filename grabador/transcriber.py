"""Transcripción local con faster-whisper (el audio nunca sale del ordenador)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

ProgressFn = Callable[[float, str], None]


@dataclass
class Segment:
    start: float
    end: float
    text: str
    speaker: str = ""


def format_time(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def merge_segments(*segment_lists: list[Segment]) -> list[Segment]:
    merged = [s for lst in segment_lists for s in lst]
    merged.sort(key=lambda s: (s.start, s.end))
    return merged


def format_transcript(segments: list[Segment]) -> str:
    """Una línea por intervención; agrupa segmentos seguidos del mismo hablante."""
    lines: list[str] = []
    current_speaker = None
    for seg in segments:
        text = seg.text.strip()
        if not text:
            continue
        if lines and seg.speaker == current_speaker and seg.start - prev_end < 2.0:
            lines[-1] += " " + text
        else:
            prefix = f"[{format_time(seg.start)}] "
            if seg.speaker:
                prefix += f"{seg.speaker}: "
            lines.append(prefix + text)
            current_speaker = seg.speaker
        prev_end = seg.end
    return "\n".join(lines)


class Transcriber:
    def __init__(self, model: str = "small", model_dir: str | None = None, language: str = "es"):
        self.model_name = model
        self.model_dir = model_dir
        self.language = language or None
        self._model = None

    def _load(self, progress: ProgressFn | None):
        if self._model is None:
            if progress:
                progress(0.0, f"Cargando modelo Whisper '{self.model_name}' (la primera vez se descarga)…")
            from faster_whisper import WhisperModel

            if self.model_dir:
                Path(self.model_dir).mkdir(parents=True, exist_ok=True)
            self._model = WhisperModel(
                self.model_name,
                device="cpu",
                compute_type="int8",
                download_root=self.model_dir or None,
                cpu_threads=max(1, (os.cpu_count() or 2) - 1),
            )
        return self._model

    def transcribe(self, audio_path: Path, speaker: str = "", progress: ProgressFn | None = None) -> list[Segment]:
        model = self._load(progress)
        segments, info = model.transcribe(
            str(audio_path),
            language=self.language,
            vad_filter=True,
            beam_size=5,
            condition_on_previous_text=False,
        )
        duration = max(info.duration or 0.0, 1e-6)
        result = []
        for seg in segments:
            result.append(Segment(seg.start, seg.end, seg.text, speaker))
            if progress:
                label = f" ({speaker})" if speaker else ""
                progress(min(seg.end / duration, 1.0), f"Transcribiendo{label}… {format_time(seg.end)} / {format_time(duration)}")
        return result
