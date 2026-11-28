"""Configuración del usuario. Todo se guarda en carpetas del propio usuario (sin admin)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

APP_NAME = "GrabadorIA"
KEYRING_SERVICE = "GrabadorIA"
KEYRING_USER = "anthropic_api_key"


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
    provider: str = "claude"  # claude | ollama | ninguno
    claude_model: str = "claude-sonnet-5-5"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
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
        known = {f.name for f in fields(cls)}
        for key, value in data.items():
            if key in known:
                setattr(cfg, key, value)
        return cfg

    def save(self) -> None:
        self.path().write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")


def get_api_key() -> str:
    """Clave de Anthropic: variable de entorno o Administrador de credenciales de Windows."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return key
    try:
        import keyring

        return (keyring.get_password(KEYRING_SERVICE, KEYRING_USER) or "").strip()
    except Exception:
        return ""


def set_api_key(key: str) -> None:
    """Guarda la clave en el Administrador de credenciales de Windows (por usuario, sin admin)."""
    import keyring

    if key:
        keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key.strip())
    else:
        try:
            keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
        except Exception:
            pass
