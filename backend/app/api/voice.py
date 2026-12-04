from base64 import b64encode
from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from ..agents.language import reply_language
from ..agents.sessions import SessionStore
from ..config import MAX_AUDIO_BYTES
from ..schemas.voice import ConversationInput, HealthResponse, ReplyAudioInput, SessionResponse, SpeechModels, TextInput, TranscriptResponse, TurnResponse
from ..services.errors import AudioTooLarge, NoSpeech, SpeechUnavailable
from ..services.speech_to_text import SpeechToText
from ..services.voice_pipeline import Turn, VoicePipeline

WAV_BODY = {
    "requestBody": {
        "required": True,
        "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}},
    }
}
SessionHeader = Annotated[str | None, Header(alias="X-Session-ID", pattern=r"^[A-Za-z0-9_-]{32}$")]


async def receive_wave(request: Request) -> bytes:
    mime = request.headers.get("content-type", "").split(";", maxsplit=1)[0].strip().lower()
    if mime not in {"audio/wav", "audio/x-wav", "audio/wave"}:
        raise HTTPException(status_code=415, detail="Send a raw PCM WAV body with Content-Type audio/wav.")
    length = request.headers.get("content-length")
    if length is not None:
        if not length.isdecimal() or len(length) > 20:
            raise HTTPException(status_code=400, detail="Invalid Content-Length.")
        if int(length) > MAX_AUDIO_BYTES:
            raise AudioTooLarge("WAV audio must be at most 6 MiB.")
    audio = bytearray()
    async for chunk in request.stream():
        if len(audio) + len(chunk) > MAX_AUDIO_BYTES:
            raise AudioTooLarge("WAV audio must be at most 6 MiB.")
        audio.extend(chunk)
    return bytes(audio)


def serialize_turn(turn: Turn) -> TurnResponse:
    audio = b64encode(turn.audio).decode("ascii") if turn.audio else None
    return TurnResponse(
        transcript=turn.transcript,
        intent=turn.reply.intent,
        message=turn.reply.message,
        audio_wav_base64=audio,
        audio_error=turn.audio_error,
        source=turn.reply.source,
        language=turn.language,
    )


def voice_routes(
    pipeline: VoicePipeline, *, phone_configured: bool = False, phone_voice_configured: bool = False,
    phone_languages: tuple[str, ...] = ("en",), alternate: VoicePipeline | None = None,
    detector: SpeechToText | None = None, quick_detector: SpeechToText | None = None,
    phone_language_selection: str = "keypad",
) -> APIRouter:
    router = APIRouter()
    browser = {pipeline.receptionist.language: pipeline}
    if alternate is not None:
        browser[alternate.receptionist.language] = alternate
    automatic_sessions = SessionStore()
    tenglish = pipeline.reply_style == "tenglish" and "te" in browser

    def reply_with(selected: VoicePipeline) -> VoicePipeline:
        return browser["te"] if tenglish else selected

    def automatic_available() -> bool:
        return (detector is not None and detector.files_present and {"en", "te"}.issubset(browser)
                and all(browser[language].stt.files_present for language in ("en", "te")))

    def require_automatic() -> None:
        if not automatic_available():
            raise HTTPException(422, "Automatic detection requires the English, Telugu and multilingual Whisper models.")

    def select(language: str | None) -> VoicePipeline:
        if language is None:
            return pipeline
        if language not in browser:
            raise HTTPException(422, "That browser speech language is unavailable.")
        return browser[language]

    @router.get("/health")
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            business=pipeline.receptionist.business.name,
            whisper_files_present=pipeline.stt.files_present,
            piper_files_present=pipeline.tts.files_present,
            claude_configured=pipeline.receptionist.classifier is not None,
            n8n_configured=pipeline.automation is not None and pipeline.automation.configured,
            language=pipeline.receptionist.language,
            phone_configured=phone_configured,
            phone_voice_configured=phone_voice_configured,
            phone_languages=phone_languages,
            phone_language_selection=phone_language_selection,
            browser_auto_language=automatic_available(),
            reply_style="tenglish" if tenglish else "match",
            browser_languages={
                language: SpeechModels(
                    whisper_files_present=variant.stt.files_present, piper_files_present=variant.tts.files_present,
                ) for language, variant in browser.items()
            },
        )

    @router.post("/sessions", status_code=201)
    def start_session(language: str | None = None) -> SessionResponse:
        if language == "auto":
            require_automatic()
            _, session_id = alternate.start_session(refresh_knowledge=True, session_store=automatic_sessions)
            return SessionResponse(session_id=session_id)
        selected = select(language)
        if tenglish and selected is not browser["te"] and alternate is browser["te"]:
            _, session_id = alternate.start_session(refresh_knowledge=True, session_store=selected.receptionist.sessions)
            return SessionResponse(session_id=session_id)
        _, session_id = selected.start_session(refresh_knowledge=selected is not pipeline)
        return SessionResponse(session_id=session_id)

    @router.post("/transcribe", openapi_extra=WAV_BODY)
    async def transcribe(request: Request, language: str | None = None) -> TranscriptResponse:
        selected = select(language)
        audio = await receive_wave(request)
        text = await run_in_threadpool(selected.stt.transcribe, audio)
        return TranscriptResponse(transcript=text)

    @router.post("/synthesize", responses={200: {"content": {"audio/wav": {}}}}, response_class=Response)
    def synthesize(payload: TextInput, language: str | None = None) -> Response:
        target = select(language)
        return Response(target.tts.synthesize(target.speech_text(payload.text)), media_type="audio/wav")

    @router.post("/reply-audio")
    async def reply_audio(payload: ReplyAudioInput, language: str, stream: bool = False) -> Response:
        target = select(language)
        text = target.speech_text(payload.text)
        cached_wave = getattr(target.tts, "cached_wave", None)
        if cached_wave is not None:
            cached = await run_in_threadpool(cached_wave, text)
            if cached is not None:
                return Response(cached, media_type="audio/wav")
        stream_pcm = getattr(target.tts, "stream_pcm", None)
        if not stream or stream_pcm is None:
            audio = await run_in_threadpool(target.tts.synthesize, text)
            return Response(audio, media_type="audio/wav")

        chunks = stream_pcm(text)
        try:
            first = await anext(chunks)
        except StopAsyncIteration as exc:
            raise SpeechUnavailable("The voice server returned no speech.") from exc

        async def remaining():
            try:
                yield first
                async for chunk in chunks:
                    yield chunk
            finally:
                await chunks.aclose()

        return StreamingResponse(
            remaining(), media_type="application/octet-stream", headers={"X-Audio-Sample-Rate": "44100"},
        )

    @router.post("/chat")
    def chat(payload: ConversationInput, session_id: SessionHeader = None, language: str | None = None) -> TurnResponse:
        if language == "auto":
            if not {"en", "te"}.issubset(browser):
                raise HTTPException(422, "Automatic text routing requires English and Telugu.")
            previous = automatic_sessions.get(session_id).last_language if session_id else None
            chosen = browser[reply_language(payload.text, previous=previous or pipeline.receptionist.language)]
            return serialize_turn(reply_with(chosen).text(
                payload.text, speak=payload.speak, session_id=session_id, session_store=automatic_sessions,
            ))
        selected = select(language)
        target = reply_with(selected)
        if language is None and "te" in browser and reply_language(payload.text) == "te":
            target = browser["te"]
        return serialize_turn(target.text(
            payload.text, speak=payload.speak, session_id=session_id, session_store=selected.receptionist.sessions,
        ))

    def automatic_voice(audio: bytes, speak: bool, session_id: str | None) -> Turn:
        started = perf_counter()
        detected = None
        if quick_detector is not None:
            try:
                detected = quick_detector.detect_language(audio, min_confidence=0.80)
            except (NoSpeech, SpeechUnavailable):
                pass
        detected = detected or detector.detect_language(audio)
        text = browser[detected].stt.transcribe(audio)
        previous = automatic_sessions.get(session_id).last_language if session_id else None
        chosen = browser[reply_language(text, previous=previous or detected, detected=detected)]
        return reply_with(chosen).voice_transcript(text, started, speak=speak, session_id=session_id, session_store=automatic_sessions)

    @router.post("/voice", openapi_extra=WAV_BODY)
    async def voice(
        request: Request, speak: bool = True, session_id: SessionHeader = None, language: str | None = None,
    ) -> TurnResponse:
        if language == "auto":
            require_automatic()
            audio = await receive_wave(request)
            turn = await run_in_threadpool(automatic_voice, audio, speak, session_id)
            return serialize_turn(turn)
        selected = select(language)
        audio = await receive_wave(request)
        target = reply_with(selected)
        if target is selected:
            turn = await run_in_threadpool(selected.voice, audio, speak=speak, session_id=session_id)
        else:
            started = perf_counter()
            text = await run_in_threadpool(selected.stt.transcribe, audio)
            turn = await run_in_threadpool(
                target.voice_transcript, text, started, speak=speak, session_id=session_id,
                session_store=selected.receptionist.sessions,
            )
        return await run_in_threadpool(serialize_turn, turn)

    return router
