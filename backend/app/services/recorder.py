from ..config import MAX_AUDIO_SECONDS
from .audio import make_wave, read_wave
from .errors import DeviceUnavailable, InvalidAudio


def sounddevice():
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:
        raise DeviceUnavailable("Install the voice requirements or use WAV input and text output.") from exc
    return sd


def list_devices() -> str:
    sd = sounddevice()
    try:
        return str(sd.query_devices())
    except sd.PortAudioError as exc:
        raise DeviceUnavailable("Windows audio devices could not be listed.") from exc


def record(seconds: float, device: int | None = None) -> bytes:
    if not 0.25 <= seconds <= MAX_AUDIO_SECONDS:
        raise InvalidAudio("Recording duration must be between 0.25 and 30 seconds.")
    sd = sounddevice()
    try:
        info = sd.query_devices(device, "input")
        rate = int(info["default_samplerate"])
        if not 8000 <= rate <= 48000:
            rate = 48000
        with sd.RawInputStream(device=device, samplerate=rate, channels=1, dtype="int16") as stream:
            pcm, overflowed = stream.read(round(seconds * rate))
    except (sd.PortAudioError, ValueError) as exc:
        raise DeviceUnavailable("Enable Windows microphone access, select an input device, or use WAV input.") from exc
    if overflowed:
        raise DeviceUnavailable("The microphone lost audio frames. Try recording again.")
    return make_wave(bytes(pcm), rate)


def play(wav_data: bytes, device: int | None = None) -> None:
    audio = read_wave(wav_data)
    sd = sounddevice()
    try:
        with sd.RawOutputStream(
            device=device, samplerate=audio.rate, channels=audio.channels, dtype="int16"
        ) as stream:
            stream.write(audio.pcm)
    except (sd.PortAudioError, ValueError) as exc:
        raise DeviceUnavailable("Windows could not play the response. Check your output device or save a WAV.") from exc
