import logging
import json
import sys
from array import array
from base64 import b64encode
from collections.abc import AsyncIterator
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx

from .audio import PcmWave, make_wave, read_wave
from .errors import SpeechUnavailable, VoiceDeskError
from .speech_tempo import SpeechTempo

logger = logging.getLogger(__name__)
WARM_DELIVERY = {
    "texture.soft": 0.75,
    "mood.valence": 1.0,
    "delivery.conversational": 1.8,
    "expressive.expressive": 0.85,
}


def _pace_reply(wav: PcmWave) -> bytes:
    samples = array("h", wav.pcm)
    if sys.byteorder != "little":
        samples.byteswap()

    # Limit silence at the edges while preserving the model's pauses inside the reply.
    block = (wav.rate // 100) * wav.channels
    blocks = range(0, len(samples), block)
    quiet = (max(map(abs, samples[offset:offset + block])) < 110 for offset in blocks)
    output = bytearray()
    start = 0
    for is_quiet, group in groupby(quiet):
        end = min(len(samples), start + sum(1 for _ in group) * block)
        if is_quiet and start == 0 and end - start > 8 * block:
            output.extend(wav.pcm[(end - 8 * block) * 2:end * 2])
        elif is_quiet and end == len(samples) and end - start > 10 * block:
            output.extend(wav.pcm[start * 2:(start + 10 * block) * 2])
        else:
            output.extend(wav.pcm[start * 2:end * 2])
        start = end
    return make_wave(bytes(output), wav.rate, wav.channels)


class ZonosTeluguSpeech:
    def __init__(
        self, embedding: Path, port: int, token: str, *, warm_delivery: bool = False,
        speech_rate: float = 1.0, sentence_pause_ms: int = 300, cache_dir: Path | None = None,
    ):
        self._embedding = embedding
        self._url = f"http://127.0.0.1:{port}/v2/generate"
        self._token = token
        self._controls = WARM_DELIVERY if warm_delivery else {}
        self._speech_rate = speech_rate
        self._sentence_pause_ms = sentence_pause_ms
        self._cache_dir = cache_dir

    @property
    def files_present(self) -> bool:
        return self._embedding.is_file()

    @property
    def voice_id(self) -> str:
        return self._embedding.name.removesuffix(".npy").removesuffix(".embedding")

    def _request_body(self, text: str, *, stream: bool) -> dict:
        with self._embedding.open("rb") as source:
            embedding = source.read(4097)
        if not embedding.startswith(b"\x93NUMPY") or len(embedding) > 4096:
            raise ValueError("Invalid local speaker embedding.")
        return {
            "text": text,
            "language": "te",
            "text_normalization": False,
            "speaker_mode": "embedding",
            "speaker_embedding_base64": b64encode(embedding).decode("ascii"),
            "controls": self._controls,
            "fade_out_ms": 45,
            "format": "pcm" if stream else "wav",
            "stream": stream,
        }

    def _cache_path(self, text: str) -> Path | None:
        if self._cache_dir is None:
            return None
        payload = json.dumps(self._request_body(text, stream=False), sort_keys=True).encode("utf-8")
        key = sha256(f"zonos-paced-wav-v2:{self._sentence_pause_ms}\0".encode() + payload).hexdigest()
        return self._cache_dir / f"{key}.wav"

    def _cached_source_wave(self, text: str) -> bytes | None:
        try:
            path = self._cache_path(text)
            return path.read_bytes() if path is not None else None
        except (OSError, ValueError):
            return None

    def _delivery_wave(self, audio: bytes) -> bytes:
        if self._speech_rate == 1.0:
            return audio
        raw = read_wave(audio)
        tempo = SpeechTempo(raw.rate, raw.channels, "s16", self._speech_rate)
        slowed = b"".join((*tempo.feed(raw.pcm), *tempo.finish()))
        return make_wave(slowed, raw.rate, raw.channels) if slowed else audio

    def cached_wave(self, text: str) -> bytes | None:
        audio = self._cached_source_wave(text)
        return self._delivery_wave(audio) if audio is not None else None

    def cache_wave(self, text: str, *, parts: tuple[str, str] | None = None) -> None:
        path = self._cache_path(text)
        if path is None or path.is_file():
            return
        if parts is None:
            audio = self._synthesize(text, timeout=90)
        else:
            for part in parts:
                self.cache_wave(part)
            first, second = (read_wave(self._cached_source_wave(part) or self._synthesize(part, timeout=90)) for part in parts)
            if (first.rate, first.channels) != (second.rate, second.channels):
                raise SpeechUnavailable("The two audio clips use different formats.")
            pause = bytes(round(first.rate * self._sentence_pause_ms / 1000) * first.channels * 2)
            audio = make_wave(first.pcm + pause + second.pcm, first.rate, first.channels)
            read_wave(audio)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as file:
                temporary = Path(file.name)
                file.write(audio)
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    async def stream_pcm(self, text: str) -> AsyncIterator[bytes]:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(35, connect=1.5), trust_env=False) as client:
                async with client.stream(
                    "POST", self._url, headers={"Authorization": f"Bearer {self._token}"},
                    json=self._request_body(text, stream=True) | {"stream_decode": "prefix"},
                ) as response:
                    response.raise_for_status()
                    if (response.headers.get("x-audio-sample-rate"), response.headers.get("x-audio-channels"),
                            response.headers.get("x-audio-format")) != ("44100", "1", "float32"):
                        raise ValueError("Unexpected streaming audio format.")
                    if self._speech_rate != 1.0:
                        tempo = SpeechTempo(44100, 1, "flt", self._speech_rate)
                        async for chunk in response.aiter_bytes():
                            for paced in tempo.feed(chunk):
                                yield paced
                        for paced in tempo.finish():
                            yield paced
                    else:
                        async for chunk in response.aiter_bytes():
                            yield chunk
        except (httpx.HTTPError, OSError, ValueError) as exc:
            logger.warning("event=zonos_stream_unavailable error=%s", type(exc).__name__)
            raise SpeechUnavailable("Local Telugu audio is unavailable. Check the ZONOS3 server or read the reply as text.") from exc

    def synthesize(self, text: str, *, timeout: float = 35) -> bytes:
        cached = self.cached_wave(text)
        if cached is not None:
            return cached
        return self._delivery_wave(self._synthesize(text, timeout=timeout))

    def _synthesize(self, text: str, *, timeout: float) -> bytes:
        try:
            response = httpx.post(
                self._url,
                headers={"Authorization": f"Bearer {self._token}"},
                json=self._request_body(text, stream=False),
                timeout=httpx.Timeout(timeout, connect=1.5),
                trust_env=False,
            )
            response.raise_for_status()
            return _pace_reply(read_wave(response.content, check_silence=True))
        except httpx.HTTPStatusError as exc:
            logger.warning("event=zonos_telugu_voice_unavailable status=%s", exc.response.status_code)
        except (httpx.RequestError, OSError, ValueError, VoiceDeskError) as exc:
            logger.warning("event=zonos_telugu_voice_unavailable error=%s", type(exc).__name__)
        raise SpeechUnavailable("The local Telugu voice is unavailable. Check that the voice server is running.")
