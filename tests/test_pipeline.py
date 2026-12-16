import numpy as np

from grabador import pipeline
from grabador.audio import Track
from grabador.config import Config
from grabador.transcriber import Segment


class FakeTranscriber:
    def __init__(self, *a, **k):
        pass

    def transcribe(self, path, speaker="", progress=None):
        if progress:
            progress(1.0, "ok")
        start = 0.0 if speaker == "Yo" else 3.0
        return [Segment(start, start + 1, f" habla {path.stem}", speaker)]


def _wav(path, loud):
    t = Track(path, 16000, 1)
    if loud:
        t.feed((np.sin(np.arange(16000) / 5) * 10000).astype(np.int16).tobytes())
    else:
        t.pad_to(16000)
    t.close()
    return path


def test_process_separates_speakers(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "Transcriber", FakeTranscriber)
    seen = {}

    def fake_llm(system, user):
        seen["user"] = user
        return "## Resumen\nbien\n\n## Próximos pasos\nSí se especificaron próximos pasos."

    monkeypatch.setattr(pipeline, "build_llm", lambda cfg: (fake_llm, 1000))
    cfg = Config(output_dir=str(tmp_path))
    sysw, mic = _wav(tmp_path / "sistema.wav", True), _wav(tmp_path / "micro.wav", True)
    res = pipeline.process(tmp_path, cfg, tmp_path / "mezcla.wav", sysw, mic)
    lines = res.transcript_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["[00:00:00] Yo: habla micro", "[00:00:03] Otros: habla sistema"]
    assert "Yo: habla micro" in seen["user"]
    assert res.summary_path.read_text(encoding="utf-8").startswith("# Acta de reunión")


def test_process_skips_silent_mic(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "Transcriber", FakeTranscriber)
    cfg = Config(output_dir=str(tmp_path), provider="ninguno")
    sysw, mic = _wav(tmp_path / "sistema.wav", True), _wav(tmp_path / "micro.wav", False)
    res = pipeline.process(tmp_path, cfg, tmp_path / "mezcla.wav", sysw, mic)
    assert res.summary_path is None
    assert "Otros: habla sistema" in res.transcript_path.read_text(encoding="utf-8")


def test_build_llm_requires_key(monkeypatch):
    import pytest

    from grabador import providers

    monkeypatch.setattr(providers, "get_api_key", lambda p: "")
    with pytest.raises(RuntimeError, match="clave"):
        pipeline.build_llm(Config(provider="claude"))
    with pytest.raises(RuntimeError, match="DeepSeek"):
        pipeline.build_llm(Config(provider="deepseek"))
    assert pipeline.build_llm(Config(provider="ninguno"))[0] is None
    assert callable(pipeline.build_llm(Config(provider="ollama"))[0])
