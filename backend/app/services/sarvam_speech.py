import logging
from base64 import b64decode

import httpx

from .audio import read_wave
from .errors import SpeechUnavailable, VoiceDeskError

logger = logging.getLogger(__name__)


class SarvamTeluguSpeech:
    def __init__(self, api_key: str, speaker: str, fallback=None):
        self._api_key = api_key
        self._speaker = speaker
        self._fallback = fallback

    @property
    def files_present(self) -> bool:
        return True

    def synthesize(self, text: str) -> bytes:
        try:
            response = httpx.post(
                "https://api.sarvam.ai/text-to-speech",
                headers={"api-subscription-key": self._api_key},
                json={
                    "text": text, "language_code": "te-IN", "model": "bulbul:v4-flash",
                    "speaker": self._speaker, "speech_sample_rate": 16000,
                    "output_audio_codec": "wav", "pace": 0.95,
                },
                timeout=httpx.Timeout(3.5, connect=1.5),
            )
            response.raise_for_status()
            audio = b64decode(response.json()["audios"][0], validate=True)
            read_wave(audio)
            return audio
        except httpx.HTTPStatusError as exc:
            logger.warning("event=telugu_tts_unavailable status=%s", exc.response.status_code)
        except (httpx.RequestError, VoiceDeskError, ValueError, KeyError, IndexError, TypeError) as exc:
            logger.warning("event=telugu_tts_unavailable error=%s", type(exc).__name__)
        if self._fallback is not None:
            return self._fallback.synthesize(text)
        raise SpeechUnavailable("Telugu speech synthesis is unavailable.")
