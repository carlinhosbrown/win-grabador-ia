"""Punto de entrada: sin argumentos abre la ventana; con argumentos funciona por línea de comandos."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__


def autotest(out: Path) -> int:
    """Comprueba que el ejecutable empaquetado incluye todas las dependencias (usado en CI)."""
    lines = [f"version={__version__}"]
    ok = True
    for mod in ("numpy", "faster_whisper", "ctranslate2", "onnxruntime", "anthropic", "keyring", "tkinter"):
        try:
            __import__(mod)
            lines.append(f"{mod}=ok")
        except Exception as exc:  # noqa: BLE001
            ok = False
            lines.append(f"{mod}=ERROR {exc!r}")
    try:
        import faster_whisper.vad  # noqa: F401
        from faster_whisper.utils import get_assets_path

        assets = list(Path(get_assets_path()).glob("*.onnx"))
        ok &= bool(assets)
        lines.append(f"vad_assets={[a.name for a in assets]}")
    except Exception as exc:  # noqa: BLE001
        ok = False
        lines.append(f"vad_assets=ERROR {exc!r}")
    if sys.platform == "win32":
        try:
            import pyaudiowpatch  # noqa: F401

            lines.append("pyaudiowpatch=ok")
            from .recorder import list_devices

            loops, mics, _, _ = list_devices()
            lines.append(f"devices: loopback={len(loops)} mics={len(mics)}")
        except Exception as exc:  # noqa: BLE001
            # En CI puede no haber tarjeta de sonido; solo falla si no se puede importar
            lines.append(f"devices=WARN {exc!r}")
            if "pyaudiowpatch=ok" not in lines:
                ok = False
    lines.append("RESULT=" + ("OK" if ok else "FAIL"))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if ok else 1


def _ensure_streams() -> None:
    """En el .exe sin consola stdout/stderr son None: se redirigen a un log del usuario."""
    if sys.stdout is None or sys.stderr is None:
        from .config import app_data_dir

        log = open(app_data_dir() / "grabador.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log


def main(argv: list[str] | None = None) -> int:
    _ensure_streams()
    parser = argparse.ArgumentParser(prog="GrabadorIA", description="Graba reuniones y genera resúmenes con próximos pasos.")
    parser.add_argument("--procesar", metavar="AUDIO", help="Transcribe y resume un archivo de audio/vídeo existente")
    parser.add_argument("--autotest", metavar="SALIDA", help=argparse.SUPPRESS)
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)

    if args.autotest:
        return autotest(Path(args.autotest))
    if args.procesar:
        from .config import Config
        from .pipeline import process_existing_file

        result = process_existing_file(Path(args.procesar), Config.load(), lambda f, m: print(f"[{f:4.0%}] {m}", flush=True))
        print(result.summary or result.transcript_path.read_text(encoding="utf-8"))
        print(f"\nResultados en: {result.folder}")
        return 0

    from .app import main as gui_main

    gui_main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
