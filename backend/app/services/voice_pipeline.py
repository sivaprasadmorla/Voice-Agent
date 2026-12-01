import logging
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Protocol

from ..agents.appointment_dialogue import AppointmentDialogue
from ..agents.intents import Intent
from ..agents.telugu import clinic_name, for_speech
from ..agents.tenglish import BROWSER_GREETING, FALLBACK, GREETING, format_reply
from ..agents.receptionist import Receptionist, Reply
from ..agents.sessions import SessionStore
from ..config import Settings
from ..database.store import Database
from .activity import ActivityLog
from .booking_service import BookingService
from .errors import SpeechUnavailable
from .google_speech import GoogleTeluguSpeech
from .indic_speech import IndicTeluguSpeech
from .knowledge_index import Embeddings, KnowledgeIndex
from .n8n_service import N8nService
from .sarvam_speech import SarvamTeluguSpeech
from .speech_to_text import SpeechToText
from .text_to_speech import TextToSpeech
from .zonos_speech import ZonosTeluguSpeech

logger = logging.getLogger(__name__)


class Transcriber(Protocol):
    @property
    def files_present(self) -> bool: ...
    def transcribe(self, data: bytes) -> str: ...


class Synthesizer(Protocol):
    @property
    def files_present(self) -> bool: ...
    def synthesize(self, text: str) -> bytes: ...


@dataclass(frozen=True)
class Turn:
    transcript: str
    reply: Reply
    audio: bytes | None = None
    audio_error: str | None = None
    language: str = "en"


class VoicePipeline:
    def __init__(
        self, receptionist: Receptionist, stt: Transcriber, tts: Synthesizer, *,
        bookings: BookingService | None = None, automation: N8nService | None = None,
        activity: ActivityLog | None = None, knowledge_dir: Path | None = None,
        reply_style: str = "match",
    ):
        self.stt = stt
        self.tts = tts
        self.automation = automation
        self.activity = activity
        self.knowledge_dir = knowledge_dir
        self.reply_style = reply_style
        self.knowledge_lock = Lock()
        self.activate(receptionist, bookings)

    @property
    def receptionist(self) -> Receptionist:
        return self._catalog[0]

    @property
    def bookings(self) -> BookingService | None:
        return self._catalog[1]

    def activate(self, receptionist: Receptionist, bookings: BookingService | None) -> None:
        if bookings is not None and not receptionist.business.public_information_only:
            receptionist.appointments = AppointmentDialogue(bookings, language=receptionist.language)
        self._catalog = (receptionist, bookings)

    @classmethod
    def from_settings(cls, settings: Settings) -> "VoicePipeline":
        classifier = None
        if settings.claude_enabled:
            if not settings.anthropic_api_key:
                logger.warning("event=claude_disabled reason=missing_api_key")
            else:
                try:
                    from anthropic import Anthropic
                    from ..agents.claude import ClaudeClassifier
                except ImportError:
                    logger.warning("event=claude_disabled reason=missing_sdk")
                else:
                    client = Anthropic(
                        api_key=settings.anthropic_api_key,
                        base_url="https://api.anthropic.com",
                        timeout=8.0,
                        max_retries=0,
                    )
                    classifier = ClaudeClassifier(client, settings.claude_model)
        knowledge = KnowledgeIndex(settings.knowledge_index_path, Embeddings(settings.embedding_model_dir, settings.cpu_threads))
        receptionist = Receptionist(settings.knowledge_dir, classifier, language=settings.language, knowledge=knowledge)
        database = Database(settings.database_path)
        bookings = BookingService(database, receptionist.business, receptionist.services)
        automation = N8nService(database, settings.n8n_webhook_url, settings.n8n_secret)
        return cls(
            receptionist, SpeechToText(settings), cls.synthesizer(settings), bookings=bookings, automation=automation,
            activity=ActivityLog(database, settings.store_transcripts), knowledge_dir=settings.knowledge_dir,
            reply_style=settings.reply_style,
        )

    @staticmethod
    def synthesizer(settings: Settings) -> Synthesizer:
        if settings.language == "te" and settings.telugu_clone_embedding is not None:
            return ZonosTeluguSpeech(
                settings.telugu_clone_embedding, settings.zonos_port, settings.zonos_token,
                warm_delivery=settings.zonos_warm_delivery,
                cache_dir=settings.database_path.with_suffix(".speech"),
            )
        local: Synthesizer = TextToSpeech(settings)
        if settings.language == "te" and settings.telugu_indic_voice:
            local = IndicTeluguSpeech(settings, fallback=local)
        if settings.language == "te" and settings.sarvam_api_key:
            local = SarvamTeluguSpeech(settings.sarvam_api_key, settings.sarvam_telugu_speaker, fallback=local)
        if settings.language == "te" and settings.google_tts_project:
            return GoogleTeluguSpeech(settings.google_tts_project, settings.google_tts_voice, fallback=local)
        return local

    def voice(self, audio: bytes, *, speak: bool = True, session_id: str | None = None) -> Turn:
        started = perf_counter()
        text = self.stt.transcribe(audio)
        return self.voice_transcript(text, started, speak=speak, session_id=session_id)

    def voice_transcript(
        self, text: str, started: float, *, speak: bool, session_id: str | None = None, session_store: SessionStore | None = None,
    ) -> Turn:
        stt_ms = round((perf_counter() - started) * 1000)
        return self._respond(text, speak, session_id, "voice", started, stt_ms, session_store)

    def text(
        self, text: str, *, speak: bool = False, session_id: str | None = None, session_store: SessionStore | None = None,
    ) -> Turn:
        return self._respond(text, speak, session_id, "text", perf_counter(), session_store=session_store)

    def with_language(self, settings: Settings, language: str, *, share_sessions: bool = False) -> "VoicePipeline":
        current, bookings = self._catalog
        receptionist = Receptionist(
            settings.knowledge_dir, current.classifier, language=language, knowledge=current.knowledge,
            sessions=current.sessions if share_sessions else None,
        )
        voice_settings = replace(
            settings, language=language,
            whisper_model="telugu-small" if language == "te" else "tiny.en",
            piper_voice=settings.telugu_piper_voice if language == "te" else "en_US-hifi_tts_92-medium",
        )
        localized_bookings = BookingService(
            bookings.database, receptionist.business, receptionist.services, clock=bookings.clock,
        ) if bookings is not None else None
        return VoicePipeline(
            receptionist, SpeechToText(voice_settings), self.synthesizer(voice_settings), bookings=localized_bookings,
            activity=self.activity, knowledge_dir=settings.knowledge_dir, reply_style=settings.reply_style,
        )

    def start_session(
        self, *, refresh_knowledge: bool = False, session_store: SessionStore | None = None,
    ) -> tuple[Receptionist, str]:
        with self.knowledge_lock:
            current, bookings = self._catalog
            if refresh_knowledge and self.knowledge_dir is not None and bookings is not None:
                current = Receptionist(
                    self.knowledge_dir, current.classifier, sessions=current.sessions, language=current.language,
                    knowledge=current.knowledge,
                )
                self.activate(current, BookingService(
                    bookings.database, current.business, current.services, clock=bookings.clock,
                ))
            session_id = (session_store if session_store is not None else current.sessions).create()
            return current, session_id

    def start_phone(self) -> tuple[str, str]:
        started = perf_counter()
        current, session_id = self.start_session(refresh_knowledge=True)
        greeting = current.phone_greeting
        if self.reply_style == "tenglish" and not current.business.public_information_only:
            greeting = GREETING.format(business=clinic_name(current.business.name))
        if self.activity is not None:
            turn = Turn("", Reply(intent=Intent.GREETING, message=greeting))
            self.activity.record(session_id, "phone", turn, round((perf_counter() - started) * 1000), None, None)
        return session_id, greeting

    def phone(self, text: str, *, session_id: str) -> Turn:
        return self._respond(text, False, session_id, "phone", perf_counter())

    def speech_text(self, reply: str) -> str:
        if self.receptionist.language != "te":
            return reply
        spoken = for_speech(reply)
        if self.reply_style == "tenglish":
            spoken = spoken.replace("అపాయింట్‌మెంట్", "అపాయింట్మెంట్")
        return spoken

    def _respond(
        self, text: str, speak: bool, session_id: str | None, mode: str, started: float,
        transcription_ms: int | None = None, session_store: SessionStore | None = None,
    ) -> Turn:
        receptionist = self.receptionist
        reply = receptionist.reply(text, session_id=session_id, session_store=session_store)
        if self.reply_style == "tenglish" and receptionist.language == "te":
            if reply.intent == Intent.GREETING and not receptionist.business.public_information_only:
                greeting = GREETING if mode == "phone" else BROWSER_GREETING
                message = greeting.format(business=clinic_name(receptionist.business.name))
            else:
                message = format_reply(
                    reply.message, question=text, browser_delivery=mode != "phone",
                )
            if message != reply.message:
                updates = {"message": message}
                if message == FALLBACK:
                    updates["resolution"] = "unresolved"
                reply = reply.model_copy(update=updates)
        turn = Turn(text, reply, language=receptionist.language)
        synthesis_ms = None
        if speak:
            before_speech = perf_counter()
            try:
                turn = replace(turn, audio=self.tts.synthesize(self.speech_text(reply.message)))
                synthesis_ms = round((perf_counter() - before_speech) * 1000)
            except SpeechUnavailable as exc:
                turn = replace(turn, audio_error=str(exc))
        if self.activity is not None:
            elapsed = round((perf_counter() - started) * 1000)
            self.activity.record(session_id, mode, turn, elapsed, transcription_ms, synthesis_ms)
        return turn
