import io
import json
import logging
import wave
from threading import Lock

from ..config import Settings
from .audio import make_wave
from .errors import SpeechUnavailable

logger = logging.getLogger(__name__)


def _telugu_reply_wave(chunks, rate: int) -> bytes:
    import numpy as np

    edge_padding = rate * 30 // 1000
    sentence_gap = bytes(2 * (rate * 180 // 1000))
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
        return path.is_file() and path.with_suffix(".onnx.json").is_file()

    def synthesize(self, text: str) -> bytes:
        if not self.files_present:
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
                    config = json.loads(model.with_suffix(".onnx.json").read_text(encoding="utf-8"))
                    session = InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
                    self._voice = PiperVoice(
                        session=session,
                        config=PiperConfig.from_dict(config),
                        download_dir=model.parent,
                    )
                if self.settings.language == "te":
                    return _telugu_reply_wave(self._voice.synthesize(text), self._voice.config.sample_rate)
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
