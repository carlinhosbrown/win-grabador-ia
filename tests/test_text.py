from grabador.summarizer import split_transcript, summarize
from grabador.transcriber import Segment, format_time, format_transcript, merge_segments


def test_format_time():
    assert format_time(3725.9) == "01:02:05"


def test_merge_and_format():
    me = [Segment(0.0, 2.0, " Hola a todos.", "Yo"), Segment(2.5, 4.0, " Empezamos.", "Yo")]
    others = [Segment(5.0, 7.0, " Perfecto, Carlos.", "Otros")]
    text = format_transcript(merge_segments(others, me))
    assert text.splitlines() == [
        "[00:00:00] Yo: Hola a todos. Empezamos.",
        "[00:00:05] Otros: Perfecto, Carlos.",
    ]


def test_split_transcript_respects_limit():
    text = "\n".join(f"[00:00:{i:02d}] Otros: frase número {i}" for i in range(60))
    chunks = split_transcript(text, 200)
    assert len(chunks) > 1
    assert all(len(c) <= 200 for c in chunks)
    assert "\n".join(chunks) == text
    assert all(len(c) <= 50 for c in split_transcript("x" * 120, 50))


def test_summarize_single_and_chunked():
    calls = []

    def fake_llm(system, user):
        calls.append(user)
        return "## Resumen\nok"

    assert summarize("[00:00:00] Yo: hola", fake_llm).startswith("## Resumen")
    assert len(calls) == 1 and "Próximos pasos" in calls[0] and "español" in calls[0]

    calls.clear()
    long_text = "\n".join(f"[00:00:{i:02d}] Otros: frase {i}" for i in range(50))
    summarize(long_text, fake_llm, max_chars=300)
    assert len(calls) > 2
    assert "Parte 1" in calls[-1]


def test_summarize_empty():
    assert "No se detectó habla" in summarize("  ", lambda s, u: "x")
