import subprocess
import sys
from urllib.request import urlopen

from .config import Settings
from .services.speech_to_text import SpeechToText
from .services.text_to_speech import TextToSpeech

MODEL_CARDS = {
    "en_US-hifi_tts_92-medium": "en/en_US/hifi_tts_92/medium/MODEL_CARD",
    "te_IN-padmavathi-medium": "te/te_IN/padmavathi/medium/MODEL_CARD",
}
WHISPER_SOURCES = {
    "telugu-small": ("ukta-app/whisper-telugu-ct2", "bbe04dab5f753b0fb572b2ce783ea07d8fd93cb0"),
}


def download(settings: Settings) -> None:
    from faster_whisper.utils import download_model

    if not SpeechToText(settings).files_present:
        settings.whisper_path.mkdir(parents=True, exist_ok=True)
        source, revision = WHISPER_SOURCES.get(settings.whisper_model, (settings.whisper_model, None))
        download_model(
            source, revision=revision,
            output_dir=str(settings.whisper_path), cache_dir=str(settings.models_dir / "cache"),
        )
    voice_dir = settings.piper_path.parent
    if not TextToSpeech(settings).files_present:
        voice_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [sys.executable, "-m", "piper.download_voices", "--download-dir", str(voice_dir), settings.piper_voice],
            check=True,
        )
        if not TextToSpeech(settings).files_present:
            raise RuntimeError("Piper did not produce the expected model and configuration files.")
    if settings.piper_voice in MODEL_CARDS:
        card = voice_dir / f"{settings.piper_voice}.MODEL_CARD"
        if not card.is_file():
            url = "https://huggingface.co/rhasspy/piper-voices/resolve/main/" + MODEL_CARDS[settings.piper_voice]
            with urlopen(url, timeout=30) as response:
                card.write_bytes(response.read())


if __name__ == "__main__":
    try:
        download(Settings.from_env())
    except (ImportError, OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"VoiceDesk model setup failed: {exc}") from exc
