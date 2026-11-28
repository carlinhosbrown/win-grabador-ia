"""Flujo completo: audio -> transcripción -> resumen, guardando los resultados en la carpeta de la reunión."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import summarizer
from .audio import wav_rms
from .config import Config, get_api_key
from .transcriber import Transcriber, format_transcript, merge_segments

Progress = Callable[[float, str], None]

SILENCE_RMS = 0.002


@dataclass
class Result:
    folder: Path
    transcript_path: Path
    summary_path: Path | None
    summary: str


def new_meeting_folder(cfg: Config) -> Path:
    folder = Path(cfg.output_dir) / datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def build_llm(cfg: Config):
    if cfg.provider == "claude":
        key = get_api_key()
        if not key:
            raise RuntimeError("Falta la clave de la API de Anthropic. Añádela en Configuración.")
        return summarizer.claude_llm(key, cfg.claude_model), 300_000
    if cfg.provider == "ollama":
        return summarizer.ollama_llm(cfg.ollama_url, cfg.ollama_model), 24_000
    return None, 0


def process(
    folder: Path,
    cfg: Config,
    mixed_wav: Path,
    system_wav: Path | None = None,
    mic_wav: Path | None = None,
    progress: Progress | None = None,
) -> Result:
    progress = progress or (lambda f, m: None)
    transcriber = Transcriber(cfg.whisper_model, cfg.whisper_model_dir, cfg.language)

    tracks: list[tuple[Path, str]] = []
    if cfg.separate_speakers and system_wav and mic_wav:
        if wav_rms(mic_wav) > SILENCE_RMS:
            tracks.append((mic_wav, cfg.my_name))
        if wav_rms(system_wav) > SILENCE_RMS:
            tracks.append((system_wav, cfg.others_name))
    if not tracks:
        tracks = [(mixed_wav, "")]

    all_segments = []
    for i, (path, speaker) in enumerate(tracks):
        def track_progress(frac: float, msg: str, i=i) -> None:
            progress((i + frac) / len(tracks) * 0.8, msg)

        all_segments.append(transcriber.transcribe(path, speaker, track_progress))

    transcript = format_transcript(merge_segments(*all_segments))
    transcript_path = folder / "transcripcion.txt"
    transcript_path.write_text(transcript + "\n", encoding="utf-8")

    llm, max_chars = build_llm(cfg)
    if llm is None:
        progress(1.0, "Transcripción lista (resumen desactivado).")
        return Result(folder, transcript_path, None, "")

    summary = summarizer.summarize(
        transcript,
        llm,
        language=cfg.summary_language,
        me=cfg.my_name,
        others=cfg.others_name,
        max_chars=max_chars,
        progress=lambda m: progress(0.9, m),
    )
    header = f"# Acta de reunión – {folder.name}\n\n"
    summary_path = folder / "resumen.md"
    summary_path.write_text(header + summary + "\n", encoding="utf-8")
    progress(1.0, "¡Listo!")
    return Result(folder, transcript_path, summary_path, header + summary)


def process_existing_file(audio: Path, cfg: Config, progress: Progress | None = None) -> Result:
    """Procesa una grabación existente (WAV, MP3, M4A, MP4…). Los resultados van a una carpeta nueva."""
    folder = new_meeting_folder(cfg)
    (folder / "origen.txt").write_text(str(audio) + "\n", encoding="utf-8")
    return process(folder, cfg, Path(audio), progress=progress)
