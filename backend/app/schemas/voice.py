from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from ..config import MAX_TEXT_LENGTH

Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT_LENGTH)]


class TextInput(BaseModel):
    text: Message


class ConversationInput(TextInput):
    speak: bool = False


class ReplyAudioInput(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class TranscriptResponse(BaseModel):
    transcript: str


class TurnResponse(TranscriptResponse):
    intent: str
    message: str
    audio_wav_base64: str | None = None
    audio_error: str | None = None
    source: Literal["rules", "claude", "knowledge"] = "rules"
    language: str = "en"


class SessionResponse(BaseModel):
    session_id: str


class SpeechModels(BaseModel):
    whisper_files_present: bool
    piper_files_present: bool


class HealthResponse(SpeechModels):
    status: str
    business: str
    claude_configured: bool = False
    n8n_configured: bool = False
    language: str = "en"
    phone_configured: bool = False
    phone_voice_configured: bool = False
    phone_languages: tuple[str, ...] = ("en",)
    browser_languages: dict[str, SpeechModels] = Field(default_factory=dict)
    browser_auto_language: bool = False
    phone_language_selection: str = "keypad"
    reply_style: Literal["match", "tenglish"] = "match"
