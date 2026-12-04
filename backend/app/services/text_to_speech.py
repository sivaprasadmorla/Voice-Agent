import io
import json
import logging
import wave
from threading import Lock

from ..config import Settings
from .audio import make_wave
from .errors import SpeechUnavailable

logger = logging.getLogger(__name__)


def _telugu_reply_wave(chunks, rate: int, sentence_pause_ms: int) -> bytes:
    import numpy as np

    edge_padding = rate * 30 // 1000
    sentence_gap = bytes(2 * (rate * sentence_pause_ms // 1000))
    end_gap = bytes(2 * (rate * 50 // 1000))
    sentences = []
    for chunk in chunks:
        # Remove the long quiet lead-in and tail that Piper produces per sentence.
        # Keep low-volume consonants and all pauses within the sentence.
        audible = np.flatnonzero(np.abs(chunk.audio_float_array) >= 0.003)
        if not audible.size:
            continue
        start = max(0, int(audible[0]) - edge_padding)
        end = int(audible[-1]) + 1 + edge_padding
        sentences.append(chunk.audio_int16_bytes[start * 2:end * 2])
    if not sentences:
        raise SpeechUnavailable("The Telugu voice did not generate any audible speech.")
    return make_wave(sentence_gap.join(sentences) + end_gap, rate)


class TextToSpeech:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._voice = None
        self._lock = Lock()

    @property
    def files_present(self) -> bool:
        path = self.settings.piper_path
        config = path.with_suffix(".onnx.json")
        if not path.is_file() or not config.is_file():
            return False
        if self.settings.language != "te":
            return True
        try:
            self._voice_config()
            return True
        except (OSError, ValueError, AttributeError, SpeechUnavailable):
            return False

    def _voice_config(self) -> dict:
        path = self.settings.piper_path.with_suffix(".onnx.json")
        config = json.loads(path.read_text(encoding="utf-8"))
        if self.settings.language == "te" and (
            config.get("language", {}).get("code", "").replace("_", "-").lower() != "te-in"
            or config.get("espeak", {}).get("voice") != "te"
        ):
            raise SpeechUnavailable("This Piper model is not configured for Telugu (India). Select a Telugu voice or read the reply as text.")
        return config

    def synthesize(self, text: str) -> bytes:
        if not self.files_present:
            if self.settings.language == "te":
                raise SpeechUnavailable("A Telugu (India) Piper voice is unavailable. Check VOICEDESK_TELUGU_PIPER_VOICE or read the reply as text.")
            raise SpeechUnavailable("Piper voice files are missing. Run the model setup or continue in text.")
        try:
            with self._lock:
                if self._voice is None:
                    from onnxruntime import InferenceSession, SessionOptions
                    from piper import PiperVoice
                    from piper.config import PiperConfig

                    options = SessionOptions()
                    options.intra_op_num_threads = self.settings.cpu_threads
                    options.inter_op_num_threads = 1
                    model = self.settings.piper_path
                    config = self._voice_config()
                    session = InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
                    self._voice = PiperVoice(
                        session=session,
                        config=PiperConfig.from_dict(config),
                        download_dir=model.parent,
                    )
                if self.settings.language == "te":
                    from piper import SynthesisConfig

                    setting = SynthesisConfig(length_scale=self._voice.config.length_scale / self.settings.telugu_speech_rate)
                    return _telugu_reply_wave(
                        self._voice.synthesize(text, setting), self._voice.config.sample_rate, self.settings.telugu_sentence_pause_ms,
                    )
                output = io.BytesIO()
                with wave.open(output, "wb") as target:
                    self._voice.synthesize_wav(text, target)
                return output.getvalue()
        except SpeechUnavailable:
            raise
        except Exception as exc:
            # ONNX Runtime and Piper expose separate native exception classes.
            logger.warning("event=synthesis_failed error=%s", type(exc).__name__)
            raise SpeechUnavailable("Local speech synthesis is unavailable. Continue in text or check the voice setup.") from exc
