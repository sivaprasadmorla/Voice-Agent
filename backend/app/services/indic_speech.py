import logging
from importlib.util import find_spec
from threading import Lock

from ..config import Settings
from .audio import make_wave

logger = logging.getLogger(__name__)


class IndicTeluguSpeech:
    def __init__(self, settings: Settings, fallback):
        self._directory = settings.models_dir / "indic-tiny-tts-telugu"
        self._speaker = settings.telugu_indic_voice
        self._threads = settings.cpu_threads
        self._fallback = fallback
        self._model = None
        self._lock = Lock()

    @property
    def _model_present(self) -> bool:
        return find_spec("indic_tiny_tts") is not None and all(
            (self._directory / name).is_file()
            for name in ("config.json", "onnx/onnx_manifest.json", "onnx/text_encoder.onnx",
                         "onnx/flow_decoder.onnx", "onnx/vocoder.onnx")
        )

    @property
    def files_present(self) -> bool:
        return self._model_present or self._fallback.files_present

    def synthesize(self, text: str) -> bytes:
        if not self._model_present:
            return self._fallback.synthesize(text)
        try:
            import numpy as np
            from indic_tiny_tts import TinyTTSOnnx

            with self._lock:
                if self._model is None:
                    self._model = TinyTTSOnnx(self._directory, threads=self._threads)
                samples = self._model.synthesize(text, voice=self._speaker)
                rate = self._model.sample_rate
            audible = np.flatnonzero(np.abs(samples) >= 0.003)
            if not audible.size:
                raise ValueError("The voice generated no audible speech.")
            # Keep the model's internal rhythm and remove excess silence at the reply boundaries.
            start = max(0, int(audible[0]) - rate * 30 // 1000)
            end = int(audible[-1]) + 1 + rate * 60 // 1000
            pcm = (np.clip(samples[start:end], -1, 1) * 32767).astype("<i2").tobytes()
            return make_wave(pcm, rate)
        except Exception as exc:
            # ONNX Runtime uses native exception types in addition to Python exceptions.
            logger.warning("event=indic_telugu_voice_unavailable error=%s", type(exc).__name__)
            return self._fallback.synthesize(text)
