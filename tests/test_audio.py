import wave

import numpy as np

from grabador.audio import TARGET_RATE, StreamResampler, Track, int16_to_mono_float, mix_wavs, wav_rms


def _sine(rate, seconds, freq=440.0):
    t = np.arange(int(rate * seconds)) / rate
    return (0.5 * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def test_resampler_chunked_equals_whole():
    x = _sine(48000, 1.0)
    whole = StreamResampler(48000).process(x)
    r = StreamResampler(48000)
    rng = np.random.default_rng(0)
    parts, i = [], 0
    while i < len(x):
        n = int(rng.integers(1, 2000))
        parts.append(r.process(x[i : i + n]))
        i += n
    chunked = np.concatenate(parts)
    assert abs(len(chunked) - 16000) <= 1
    assert np.allclose(chunked[: len(whole)], whole[: len(chunked)], atol=1e-5)


def test_resampler_tiny_chunks_44100():
    x = _sine(44100, 0.5)
    r = StreamResampler(44100)
    out = np.concatenate([r.process(x[i : i + 7]) for i in range(0, len(x), 7)])
    assert abs(len(out) - 8000) <= 1
    t = np.arange(len(out)) / 16000
    assert np.max(np.abs(out - 0.5 * np.sin(2 * np.pi * 440 * t))) < 0.02


def test_int16_to_mono():
    stereo = np.array([[1000, 3000], [-2000, 0]], dtype=np.int16).tobytes()
    mono = int16_to_mono_float(stereo, 2)
    assert np.allclose(mono, [2000 / 32768, -1000 / 32768])


def test_track_padding_and_mix(tmp_path):
    a = Track(tmp_path / "a.wav", 48000, 2)
    b = Track(tmp_path / "b.wav", 16000, 1)
    tone = (_sine(48000, 0.5) * 32767).astype(np.int16)
    a.feed(np.repeat(tone, 2).tobytes())  # estéreo intercalado
    a.pad_to(TARGET_RATE)  # silencio hasta 1 s
    b.feed((_sine(16000, 1.0) * 32767).astype(np.int16).tobytes())
    a.close(); b.close()
    for p in (a.path, b.path):
        with wave.open(str(p)) as w:
            assert w.getframerate() == TARGET_RATE and abs(w.getnframes() - TARGET_RATE) <= 1
    out = mix_wavs([a.path, b.path], tmp_path / "mix.wav")
    with wave.open(str(out)) as w:
        assert abs(w.getnframes() - TARGET_RATE) <= 1
    assert wav_rms(out) > 0.1
    assert wav_rms(a.path) > 0.1


def test_wav_rms_silence(tmp_path):
    t = Track(tmp_path / "s.wav", 16000, 1)
    t.pad_to(16000)
    t.close()
    assert wav_rms(t.path) == 0.0
