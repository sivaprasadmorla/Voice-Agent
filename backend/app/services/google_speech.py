import logging
from base64 import b64decode
from functools import partial
from threading import Lock

import httpx

from .audio import read_wave
from .errors import SpeechUnavailable, VoiceDeskError

logger = logging.getLogger(__name__)


class GoogleTeluguSpeech:
    def __init__(self, project: str, voice: str, fallback=None):
        self._project = project
        self._voice = voice
        self._fallback = fallback
        self._credentials = None
        self._lock = Lock()

    @property
    def files_present(self) -> bool:
        return True

    def _headers(self) -> dict[str, str]:
        try:
            import google.auth
            from google.auth.exceptions import GoogleAuthError
            from google.auth.transport.requests import Request
        except ImportError as exc:
            raise SpeechUnavailable("Install the Google voice requirements to use Cloud Text-to-Speech.") from exc

        headers = {}
        try:
            with self._lock:
                if self._credentials is None:
                    self._credentials, _ = google.auth.default(
                        scopes=["https://www.googleapis.com/auth/cloud-platform"], quota_project_id=self._project,
                    )
                request = partial(Request(), timeout=3)
                self._credentials.before_request(request, "POST", "https://texttospeech.googleapis.com/v1/text:synthesize", headers)
        except GoogleAuthError as exc:
            raise SpeechUnavailable("Google Cloud credentials are unavailable.") from exc
        return headers

    def synthesize(self, text: str) -> bytes:
        try:
            response = httpx.post(
                "https://texttospeech.googleapis.com/v1/text:synthesize",
                headers=self._headers(),
                json={
                    "input": {"text": text},
                    "voice": {"languageCode": "te-IN", "name": self._voice},
                    "audioConfig": {"audioEncoding": "LINEAR16"},
                },
                timeout=httpx.Timeout(3.5, connect=1.5),
            )
            response.raise_for_status()
            audio = b64decode(response.json()["audioContent"], validate=True)
            read_wave(audio)
            return audio
        except httpx.HTTPStatusError as exc:
            logger.warning("event=google_telugu_voice_unavailable status=%s", exc.response.status_code)
        except (httpx.RequestError, VoiceDeskError, ValueError, KeyError, TypeError) as exc:
            logger.warning("event=google_telugu_voice_unavailable error=%s", type(exc).__name__)
        if self._fallback is not None:
            return self._fallback.synthesize(text)
        raise SpeechUnavailable("Google Telugu speech synthesis is unavailable.")
