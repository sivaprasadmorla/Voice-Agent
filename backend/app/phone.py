import logging
import re
from asyncio import Lock, timeout
from collections import OrderedDict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from functools import partial
from secrets import token_urlsafe
from time import monotonic
from urllib.parse import parse_qsl

from anyio import to_thread
from fastapi import FastAPI, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import VoiceResponse

from .agents.language import reply_language
from .config import MAX_TEXT_LENGTH, Settings
from .services.errors import SpeechUnavailable, VoiceDeskError
from .services.google_speech import GoogleTeluguSpeech
from .services.sarvam_speech import SarvamTeluguSpeech
from .services.voice_clone import LocalVoiceClone
from .services.voice_pipeline import VoicePipeline
from .services.zonos_speech import ZonosTeluguSpeech

logger = logging.getLogger(__name__)
LOCALES = {"en": "en-US", "te": "te-IN"}
LANGUAGE_DIGITS = {"1": "en", "2": "te"}
CALL_PROMPTS = {
    "en": {
        "goodbyes": {"bye", "goodbye", "hang up", "that's all", "that's all thank you", "that's all, thank you"},
        "farewell": "Thank you for calling. Goodbye.",
        "silence": "I didn't hear you. How can I help?",
        "repeat": "Could you repeat that in one short sentence?",
        "ended": "This call session has ended. Please call again. Goodbye.",
    },
    "te": {
        "goodbyes": {"బై", "సరే బై", "ఇంకేమీ లేదు", "ఇంకేం లేదు", "ఇంతేనండి", "అంతేనండి", "ఉంటానండి"},
        "farewell": "ఫోన్ చేసినందుకు ధన్యవాదాలండీ. నమస్కారం.",
        "silence": "క్షమించండి, చివరి మాట సరిగ్గా వినిపించలేదు. ఇంకోసారి చెప్పగలరా?",
        "repeat": "ఒక్కసారి నెమ్మదిగా, క్లుప్తంగా చెబుతారా?",
        "ended": "కాల్ కొనసాగించలేకపోతున్నానండీ. దయచేసి మళ్లీ ఫోన్ చేయండి. నమస్కారం.",
    },
}


@dataclass
class Call:
    touched_at: float
    lock: Lock = field(default_factory=Lock)
    language: str = "en"
    session_id: str = ""
    step: int = -1
    silence: int = 0
    finished: bool = False
    response: str = ""


def create_app(settings: Settings | None = None, pipeline: VoicePipeline | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    if not settings.phone_configured:
        raise RuntimeError("Set VOICEDESK_PHONE_PUBLIC_URL and TWILIO_AUTH_TOKEN to start the phone listener.")
    pipeline = pipeline or VoicePipeline.from_settings(replace(settings, language="en"))
    tenglish = settings.reply_style == "tenglish"
    automatic = len(settings.phone_languages) > 1 and settings.phone_language_selection == "auto"
    pipelines = {
        language: pipeline if pipeline.receptionist.language == language else pipeline.with_language(
            settings, language, share_sessions=automatic,
        )
        for language in dict.fromkeys((*settings.phone_languages, "te") if tenglish else settings.phone_languages)
    }
    default_language = "en" if "en" in settings.phone_languages else "te"
    voices = {"en": "woman", "te": settings.phone_telugu_voice}
    validator = RequestValidator(settings.twilio_auth_token)
    calls: OrderedDict[str, Call] = OrderedDict()
    media: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
    clone: LocalVoiceClone | None = None
    greeting_audio: tuple[str, bytes] | None = None
    native_telugu = SarvamTeluguSpeech(settings.sarvam_api_key, settings.sarvam_telugu_speaker) if settings.sarvam_api_key else None
    if settings.google_tts_project:
        native_telugu = GoogleTeluguSpeech(settings.google_tts_project, settings.google_tts_voice, fallback=native_telugu)

    @asynccontextmanager
    async def lifespan(_app):
        nonlocal clone, greeting_audio
        if not tenglish and settings.phone_voice_sample is not None and "en" in pipelines:
            clone = await run_in_threadpool(LocalVoiceClone, settings)
            greeting = pipelines["en"].receptionist.phone_greeting
            try:
                greeting_audio = (greeting, await run_in_threadpool(clone.synthesize, greeting))
            except SpeechUnavailable:
                logger.warning("event=phone_greeting_prewarm_failed")
        try:
            yield
        finally:
            clone = None
            greeting_audio = None

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False, lifespan=lifespan)

    def expire_media(now: float) -> None:
        while media and next(iter(media.values()))[0] <= now:
            media.popitem(last=False)

    @app.get("/twilio/calls/media/{token}.wav")
    async def phone_media(token: str) -> Response:
        expire_media(monotonic())
        clip = media.get(token)
        if clip is None:
            raise HTTPException(404)
        return Response(clip[1], media_type="audio/wav", headers={"Cache-Control": "private, no-store"})

    async def parameters(request: Request) -> FormData:
        if not request.headers.get("x-twilio-signature"):
            raise HTTPException(403)
        if request.headers.get("content-type", "").split(";", 1)[0] != "application/x-www-form-urlencoded":
            raise HTTPException(415)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 16 * 1024:
                raise HTTPException(413)
            body.extend(chunk)
        try:
            form = FormData(parse_qsl(body.decode("utf-8"), keep_blank_values=True, max_num_fields=100))
        except ValueError as exc:
            raise HTTPException(400) from exc
        url = settings.phone_public_url + request.url.path
        if request.url.query:
            url += "?" + request.url.query
        if not validator.validate(url, form, request.headers["x-twilio-signature"]):
            raise HTTPException(403)
        if not re.fullmatch(r"CA[0-9a-fA-F]{32}", form.get("CallSid", "")):
            raise HTTPException(400)
        return form

    async def twiml(
        message: str, language: str, step: int | None = None, *, speech_budget: float = 10, bilingual_greeting: bool = False,
        listen_language: str | None = None,
    ) -> str:
        response = VoiceResponse()
        audio = None
        spoken = pipelines[language].speech_text(message)
        if language == "te" and native_telugu is not None and speech_budget > 0:
            try:
                async with timeout(min(speech_budget, 3.8)):
                    audio = await to_thread.run_sync(native_telugu.synthesize, spoken, abandon_on_cancel=True)
            except (SpeechUnavailable, TimeoutError) as exc:
                logger.warning("event=phone_telugu_voice_fallback reason=%s", type(exc).__name__)
        elif language == "te" and speech_budget > 0:
            telugu = pipelines[language]
            if isinstance(telugu.tts, ZonosTeluguSpeech):
                try:
                    budget = min(4.0, speech_budget)
                    async with timeout(budget):
                        render = partial(telugu.tts.synthesize, spoken, timeout=budget)
                        audio = await to_thread.run_sync(render, abandon_on_cancel=True)
                except (VoiceDeskError, TimeoutError) as exc:
                    logger.warning("event=phone_telugu_voice_fallback reason=%s", type(exc).__name__)
        elif language == "en":
            if greeting_audio is not None and message == greeting_audio[0]:
                audio = greeting_audio[1]
            elif clone is not None and speech_budget > 0:
                try:
                    async with timeout(speech_budget):
                        audio = await to_thread.run_sync(clone.synthesize, message, abandon_on_cancel=True)
                except (SpeechUnavailable, TimeoutError) as exc:
                    logger.warning("event=phone_voice_fallback reason=%s", type(exc).__name__)
        if audio and len(audio) <= 2 * 1024 * 1024:
            now = monotonic()
            expire_media(now)
            if len(media) == 64:
                media.popitem(last=False)
            token = token_urlsafe(24)
            media[token] = (now + 180, audio)
            response.play(f"{settings.phone_public_url}/twilio/calls/media/{token}.wav")
        else:
            response.say(spoken, language=LOCALES[language], voice=voices[language])
        if bilingual_greeting:
            response.say("నమస్కారమండీ. తెలుగులో కూడా అడగండి.", language=LOCALES["te"], voice=voices["te"])
        if step is None:
            response.hangup()
        else:
            listening = listen_language or language
            response.gather(
                action=f"{settings.phone_public_url}/twilio/calls/turn/{step}", method="POST",
                input="speech", language="multi" if automatic else LOCALES[listening],
                timeout=6, speech_timeout=2, action_on_empty_result=True,
                speech_model="deepgram_nova-3" if automatic else "googlev2_short" if listening == "te" else None,
            )
        return str(response)

    def language_menu() -> str:
        response = VoiceResponse()
        gather = response.gather(
            input="dtmf", num_digits=1, timeout=5, action_on_empty_result=True, method="POST",
            action=f"{settings.phone_public_url}/twilio/calls/language",
        )
        gather.say("For English, press one.", language=LOCALES["en"], voice=voices["en"])
        gather.say("తెలుగులో మాట్లాడటానికి రెండు నొక్కండి.", language=LOCALES["te"], voice=voices["te"])
        return str(response)

    async def answer(call: Call, language: str) -> None:
        speaking = "te" if tenglish else language
        call.session_id, greeting = await run_in_threadpool(pipelines[speaking].start_phone)
        call.language = language
        call.response = await twiml(greeting, speaking, step=1, bilingual_greeting=automatic and not tenglish, listen_language=language)
        call.step = 0

    def xml(body: str) -> Response:
        return Response(body, media_type="application/xml", headers={"Cache-Control": "no-store"})

    @app.post("/twilio/calls/incoming")
    async def incoming(request: Request) -> Response:
        form = await parameters(request)
        now = monotonic()
        while calls and now - next(iter(calls.values())).touched_at >= 1800:
            calls.popitem(last=False)
        sid = form["CallSid"]
        call = calls.get(sid)
        if call is None:
            if len(calls) >= 256:
                calls.popitem(last=False)
            call = calls[sid] = Call(now)
        call.touched_at = now
        calls.move_to_end(sid)
        async with call.lock:
            if not call.response:
                if automatic or len(settings.phone_languages) == 1:
                    await answer(call, default_language)
                else:
                    call.response = language_menu()
            return xml(call.response)

    @app.post("/twilio/calls/language")
    async def choose_language(request: Request) -> Response:
        form = await parameters(request)
        sid = form["CallSid"]
        call = calls.get(sid)
        now = monotonic()
        if call is None or now - call.touched_at >= 1800:
            speaking = "te" if tenglish else default_language
            return xml(await twiml(CALL_PROMPTS[speaking]["ended"], speaking))
        call.touched_at = now
        calls.move_to_end(sid)
        async with call.lock:
            if call.step == -1:
                language = LANGUAGE_DIGITS.get(form.get("Digits", ""), default_language)
                await answer(call, language if language in settings.phone_languages else default_language)
            return xml(call.response)

    @app.post("/twilio/calls/turn/{step}")
    async def turn(request: Request, step: int) -> Response:
        started = monotonic()
        form = await parameters(request)
        sid = form["CallSid"]
        call = calls.get(sid)
        now = monotonic()
        if call is None or now - call.touched_at >= 1800:
            language = "te" if tenglish else (call.language if call is not None else default_language)
            return xml(await twiml(CALL_PROMPTS[language]["ended"], language))
        call.touched_at = now
        calls.move_to_end(sid)
        async with call.lock:
            if step == call.step or call.finished:
                return xml(call.response)
            if step != call.step + 1 or call.step < 0:
                raise HTTPException(409)
            speech = " ".join(form.get("SpeechResult", "").split())
            if automatic and speech:
                call.language = reply_language(speech, previous=call.language)
            speaking = "te" if tenglish else call.language
            prompts = CALL_PROMPTS[speaking]
            goodbyes = prompts["goodbyes"] | CALL_PROMPTS[call.language]["goodbyes"]
            call.silence = 0 if speech else call.silence + 1
            if call.silence >= 2 or speech.casefold().replace("’", "'").strip(" .!?,।") in goodbyes:
                message, call.finished = prompts["farewell"], True
            elif not speech:
                message = prompts["silence"]
            elif len(speech) > MAX_TEXT_LENGTH:
                message = prompts["repeat"]
            else:
                try:
                    result = await run_in_threadpool(pipelines[speaking].phone, speech, session_id=call.session_id)
                    message = result.reply.message
                except VoiceDeskError as exc:
                    logger.warning("event=phone_turn_failed code=%s", exc.code)
                    message, call.finished = prompts["ended"], True
            call.step = step
            call.response = await twiml(
                message, speaking, step=None if call.finished else step + 1, listen_language=call.language,
                speech_budget=10 - (monotonic() - started),
            )
            return xml(call.response)

    return app
