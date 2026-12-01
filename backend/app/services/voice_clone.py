import logging
from threading import Lock

from ..config import MAX_AUDIO_BYTES, POCKET_MODEL_DIR, POCKET_MODEL_FILES, Settings
from .audio import make_wave, read_wave
from .errors import InvalidAudio, SpeechUnavailable

logger = logging.getLogger(__name__)


class LocalVoiceClone:
    def __init__(self, settings: Settings):
        if not settings.phone_voice_configured:
            raise SpeechUnavailable("Set VOICEDESK_PHONE_VOICE_SAMPLE and install the Pocket TTS model files.")
        try:
            import numpy as np
            import sherpa_onnx
        except ImportError as exc:
            raise SpeechUnavailable("Install backend/requirements-clone.txt to use your cloned voice.") from exc

        with settings.phone_voice_sample.open("rb") as reference:
            wav = read_wave(reference.read(MAX_AUDIO_BYTES + 1), check_silence=True)
        seconds = len(wav.pcm) / (2 * wav.channels * wav.rate)
        if not 2 <= seconds <= 20:
            raise InvalidAudio("Use a clear 16-bit PCM WAV between 2 and 20 seconds long for the voice sample.")
        samples = np.frombuffer(wav.pcm, dtype="<i2").reshape(-1, wav.channels)
        self._generation = sherpa_onnx.GenerationConfig()
        self._generation.reference_audio = samples[:, 0].astype(np.float32) / 32768
        self._generation.reference_sample_rate = wav.rate
        self._generation.num_steps = 5

        directory = settings.models_dir / POCKET_MODEL_DIR
        pocket = sherpa_onnx.OfflineTtsPocketModelConfig(**{
            key: str(directory / name) for key, name in POCKET_MODEL_FILES.items()
        })
        config = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
            pocket=pocket, provider="cpu", num_threads=settings.cpu_threads,
        ))
        if not config.validate():
            raise SpeechUnavailable("Pocket TTS model files could not be loaded.")
        self._engine = sherpa_onnx.OfflineTts(config)
        self._np = np
        self._lock = Lock()

    def synthesize(self, text: str) -> bytes:
        if not self._lock.acquire(blocking=False):
            raise SpeechUnavailable("The local cloned voice is busy.")
        try:
            audio = self._engine.generate(text, self._generation)
            if not len(audio.samples) or audio.sample_rate <= 0:
                raise ValueError("Pocket TTS returned no audio.")
            pcm = self._np.clip(self._np.asarray(audio.samples) * 32768, -32768, 32767).astype("<i2")
            return make_wave(pcm.tobytes(), audio.sample_rate)
        except Exception as exc:
            logger.warning("event=phone_clone_unavailable error=%s", type(exc).__name__)
            raise SpeechUnavailable("Local cloned speech is unavailable.") from exc
        finally:
            self._lock.release()
