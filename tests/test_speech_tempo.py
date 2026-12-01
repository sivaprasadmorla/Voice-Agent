from array import array
from math import pi, sin

import pytest

from backend.app.services.speech_tempo import SpeechTempo


@pytest.mark.parametrize(("sample_format", "array_type", "amplitude", "cast"), [
    ("s16", "h", 10000, int), ("flt", "f", 1, float),
])
def test_slower_speech_preserves_pitch_and_handles_split_pcm(sample_format, array_type, amplitude, cast):
    pytest.importorskip("av")
    rate = 44100
    tone = array(array_type, (cast(amplitude * sin(2 * pi * 440 * index / rate)) for index in range(rate)))
    raw = tone.tobytes()
    tempo = SpeechTempo(rate, 1, sample_format, 0.8)
    chunks = [result for offset in range(0, len(raw), 5003) for result in tempo.feed(raw[offset:offset + 5003])]
    assert chunks
    chunks.extend(tempo.finish())
    slowed = array(array_type)
    slowed.frombytes(b"".join(chunks))
    duration = len(slowed) / rate
    crossings = sum(left <= 0 < right for left, right in zip(slowed, slowed[1:]))
    assert duration == pytest.approx(1.25, abs=0.04)
    assert crossings / duration == pytest.approx(440, abs=4)
