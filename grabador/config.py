"""Configuración del usuario. Todo se guarda en carpetas del propio usuario (sin admin)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_NAME = "GrabadorIA"


def app_data_dir() -> Path:
    """%APPDATA%\\GrabadorIA en Windows (~/.config/GrabadorIA en otros sistemas)."""
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_output_dir() -> Path:
    return Path.home() / "Documents" / APP_NAME


@dataclass
class Config:
    output_dir: str = str(default_output_dir())
    # Grabación
    record_mic: bool = True
    loopback_device: str = ""  # nombre del dispositivo de salida; vacío = predeterminado
    mic_device: str = ""  # nombre del micrófono; vacío = predeterminado
    # Transcripción (local, faster-whisper)
    language: str = "es"  # "" = detección automática
    whisper_model: str = "small"  # tiny, base, small, medium, large-v3, o ruta a una carpeta de modelo
    whisper_model_dir: str = str(app_data_dir() / "modelos")
    separate_speakers: bool = True  # transcribe micrófono ("Yo") y sistema ("Otros") por separado
    my_name: str = "Yo"
    others_name: str = "Otros"
    # Resumen
    provider: str = "claude"  # id de grabador/providers.py (claude, openai, deepseek, gemini, ollama…) o "ninguno"
    models: dict = field(default_factory=dict)  # {id_proveedor: modelo} si se cambia el de por defecto
    base_urls: dict = field(default_factory=dict)  # {id_proveedor: url} si se cambia la de por defecto
    custom_providers: list = field(default_factory=list)  # proveedores extra definidos a mano (ver README)
    summary_language: str = "español"
    keep_audio: bool = True

    @classmethod
    def path(cls) -> Path:
        return app_data_dir() / "config.json"

    @classmethod
    def load(cls) -> "Config":
        cfg = cls()
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cfg
        if not isinstance(data, dict):
            return cfg
        # Migración desde la versión con solo Claude/Ollama
        legacy = {"claude_model": ("models", "claude"), "ollama_model": ("models", "ollama"),
                  "ollama_url": ("base_urls", "ollama")}
        for old, (target, pid) in legacy.items():
            if data.get(old):
                data.setdefault(target, {}).setdefault(pid, data[old])
        known = {f.name for f in fields(cls)}
        for key, value in data.items():
            if key in known:
                setattr(cfg, key, value)
        return cfg

    def save(self) -> None:
        self.path().write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")

