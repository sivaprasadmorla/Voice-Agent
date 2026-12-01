import io
import logging
from threading import Lock

from ..config import Settings
from .audio import make_wave, read_wave
from .errors import NoSpeech, SpeechUnavailable

logger = logging.getLogger(__name__)


class SpeechToText:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._model = None
        self._lock = Lock()

    @property
    def files_present(self) -> bool:
        return all((self.settings.whisper_path / name).is_file() for name in ("model.bin", "config.json", "tokenizer.json"))

    def _load_model(self):
        if not self.files_present:
            raise SpeechUnavailable("Whisper model files are missing. Run the model setup or type a message.")
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(
                    str(self.settings.whisper_path), device="cpu", compute_type="int8",
                    cpu_threads=self.settings.cpu_threads, num_workers=2, local_files_only=True,
                )
            return self._model

    def preload(self) -> None:
        if not self.files_present:
            return
        try:
            self._load_model()
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            logger.warning("event=speech_preload_failed error=%s", type(exc).__name__)

    def detect_language(self, data: bytes, *, min_confidence: float = 0) -> str:
        audio = read_wave(data, check_silence=True)
        normalized = make_wave(audio.pcm, audio.rate, audio.channels)
        try:
            from faster_whisper import decode_audio

            model = self._load_model()
            detected, confidence, scores = model.detect_language(decode_audio(io.BytesIO(normalized)))
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            logger.warning("event=language_detection_failed error=%s", type(exc).__name__)
            raise SpeechUnavailable("Automatic language detection is unavailable. Select English or Telugu.") from exc
        if min_confidence and (detected not in {"en", "te"} or confidence < min_confidence):
            raise NoSpeech("Language detection confidence was too low.")
        if detected in {"en", "te"}:
            return detected
        supported = [(language, score) for language, score in scores if language in {"en", "te"}]
        language, score = max(supported, key=lambda match: match[1], default=("en", 0))
        if score >= 0.12 and confidence - score < 0.3:
            return language
        raise NoSpeech("I couldn't detect English or Telugu. Try again or select the language manually.")

    def transcribe(self, data: bytes) -> str:
        audio = read_wave(data, check_silence=True)
        normalized = make_wave(audio.pcm, audio.rate, audio.channels)
        try:
            segments, _ = self._load_model().transcribe(
                io.BytesIO(normalized),
                language=self.settings.language,
                beam_size=4 if self.settings.language == "te" else 1,
                vad_filter=True,
                condition_on_previous_text=False,
            )
            text = " ".join(segment.text.strip() for segment in segments).strip()
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            logger.warning("event=transcription_failed error=%s", type(exc).__name__)
            raise SpeechUnavailable("Local speech recognition is unavailable. Check the voice setup or type a message.") from exc
        if not text:
            raise NoSpeech("No speech was detected. Try speaking again or type a message.")
        return text
