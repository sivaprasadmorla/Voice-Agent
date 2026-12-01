import io
import sys
import wave
from array import array
from dataclasses import dataclass

from ..config import MAX_AUDIO_BYTES, MAX_AUDIO_SECONDS
from .errors import AudioTooLarge, InvalidAudio, NoSpeech


@dataclass(frozen=True)
class PcmWave:
    pcm: bytes
    rate: int
    channels: int


def read_wave(data: bytes, *, check_silence: bool = False) -> PcmWave:
    if len(data) > MAX_AUDIO_BYTES:
        raise AudioTooLarge("WAV audio must be at most 6 MiB.")
    try:
        with wave.open(io.BytesIO(data), "rb") as source:
            channels = source.getnchannels()
            rate = source.getframerate()
            frame_count = source.getnframes()
            if source.getsampwidth() != 2 or channels not in (1, 2) or not 8000 <= rate <= 48000:
                raise InvalidAudio("Use 16-bit PCM WAV, mono or stereo, at 8–48 kHz.")
            if frame_count > rate * MAX_AUDIO_SECONDS:
                raise AudioTooLarge("WAV audio must be at most 30 seconds.")
            pcm = source.readframes(frame_count + 1)
    except (wave.Error, EOFError, ValueError) as exc:
        raise InvalidAudio("The WAV header is invalid or the audio is unsupported.") from exc
    if len(pcm) != frame_count * channels * 2:
        raise InvalidAudio("The WAV frame data is incomplete.")
    if frame_count == 0:
        raise NoSpeech("The WAV contains no audio. Try speaking again or type a message.")
    if check_silence:
        samples = array("h", pcm)
        if sys.byteorder != "little":
            samples.byteswap()
        threshold_samples = max(1, rate * channels // 100)
        audible_samples = 0
        for sample in samples:
            if abs(sample) >= 256:
                audible_samples += 1
                if audible_samples >= threshold_samples:
                    break
        else:
            raise NoSpeech("No speech was detected. Try speaking again or type a message.")
    return PcmWave(pcm, rate, channels)


def make_wave(pcm: bytes, rate: int, channels: int = 1) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        target.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
        target.writeframes(pcm)
    return output.getvalue()
