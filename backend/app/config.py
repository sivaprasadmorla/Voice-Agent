import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
MAX_AUDIO_BYTES = 6 * 1024 * 1024
MAX_AUDIO_SECONDS = 30
MAX_TEXT_LENGTH = 1000
POCKET_MODEL_DIR = "sherpa-onnx-pocket-tts-int8-2026-01-26"
POCKET_MODEL_FILES = {
    "lm_flow": "lm_flow.int8.onnx", "lm_main": "lm_main.int8.onnx", "encoder": "encoder.onnx",
    "decoder": "decoder.int8.onnx", "text_conditioner": "text_conditioner.onnx",
    "vocab_json": "vocab.json", "token_scores_json": "token_scores.json",
}


@dataclass(frozen=True)
class Settings:
    models_dir: Path = ROOT / "models"
    knowledge_dir: Path = ROOT / "knowledge_base"
    whisper_model: str = "tiny.en"
    piper_voice: str = "en_US-hifi_tts_92-medium"
    telugu_piper_voice: str = "te_IN-padmavathi-medium"
    telugu_indic_voice: str = ""
    telugu_clone_embedding: Path | None = field(default=None, repr=False)
    zonos_port: int = 1919
    zonos_token: str = field(default="", repr=False)
    zonos_warm_delivery: bool = False
    telugu_speech_rate: float = 1.0
    telugu_sentence_pause_ms: int = 300
    language: str = "en"
    cpu_threads: int = 2
    claude_enabled: bool = False
    claude_model: str = "claude-haiku-5-5"
    anthropic_api_key: str = field(default="", repr=False)
    database_path: Path = ROOT / "data" / "voicedesk.sqlite3"
    n8n_webhook_url: str = ""
    n8n_secret: str = field(default="", repr=False)
    store_transcripts: bool = True
    phone_public_url: str = ""
    twilio_auth_token: str = field(default="", repr=False)
    phone_voice_sample: Path | None = field(default=None, repr=False)
    phone_languages: tuple[str, ...] = ("en", "te")
    phone_language_selection: str = "auto"
    phone_telugu_voice: str = "Google.te-IN-Chirp3-HD-Kore"
    reply_style: str = "match"
    google_tts_project: str = ""
    google_tts_voice: str = "te-IN-Chirp3-HD-Achernar"
    knowledge_index_override: Path | None = None
    sarvam_api_key: str = field(default="", repr=False)
    sarvam_telugu_speaker: str = "kavitha_te_conversation"

    def __post_init__(self) -> None:
        for name in (self.whisper_model, self.piper_voice, self.telugu_piper_voice):
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name):
                raise ValueError("Configure model names without directory components.")
        if not 1 <= self.cpu_threads <= 16:
            raise ValueError("VOICEDESK_CPU_THREADS must be between 1 and 16.")
        if self.telugu_indic_voice not in {"", "female", "male"}:
            raise ValueError("VOICEDESK_TELUGU_INDIC_VOICE must be empty, female, or male.")
        if not 1 <= self.zonos_port <= 65535:
            raise ValueError("VOICEDESK_ZONOS_PORT must be between 1 and 65535.")
        if not 0.75 <= self.telugu_speech_rate <= 1.25:
            raise ValueError("VOICEDESK_TELUGU_SPEECH_RATE must be between 0.75 and 1.25.")
        if not 0 <= self.telugu_sentence_pause_ms <= 1000:
            raise ValueError("VOICEDESK_TELUGU_SENTENCE_PAUSE_MS must be between 0 and 1000.")
        if self.telugu_clone_embedding is not None and not self.zonos_token:
            raise ValueError("Set VOICEDESK_ZONOS_TOKEN when enabling the local Telugu clone.")
        if self.language != "en" and self.whisper_model.endswith(".en"):
            raise ValueError("Use a multilingual Whisper model for languages other than English.")
        if self.phone_public_url:
            url = urlsplit(self.phone_public_url)
            if (url.scheme != "https" or not url.hostname or url.netloc != url.hostname
                    or url.path or url.query or url.fragment):
                raise ValueError("VOICEDESK_PHONE_PUBLIC_URL must be a public HTTPS origin without a path or port.")
        if self.phone_languages not in {("en",), ("te",), ("en", "te"), ("te", "en")}:
            raise ValueError("VOICEDESK_PHONE_LANGUAGES must list en, te, or both.")
        if self.phone_language_selection not in {"auto", "keypad"}:
            raise ValueError("VOICEDESK_PHONE_LANGUAGE_SELECTION must be auto or keypad.")
        if self.reply_style not in {"match", "tenglish"}:
            raise ValueError("VOICEDESK_REPLY_STYLE must be match or tenglish.")
        if not re.fullmatch(r"te-IN-[a-zA-Z0-9-]+", self.google_tts_voice):
            raise ValueError("VOICEDESK_GOOGLE_TTS_VOICE must be a Google Cloud Telugu voice.")
        if not re.fullmatch(r"Google\.te-IN-[a-zA-Z0-9-]+", self.phone_telugu_voice):
            raise ValueError("VOICEDESK_PHONE_TELUGU_VOICE must be a Google te-IN Twilio voice.")
        if not re.fullmatch(r"[a-z0-9]+_te_[a-z0-9_]+", self.sarvam_telugu_speaker):
            raise ValueError("VOICEDESK_SARVAM_TELUGU_SPEAKER must be a Telugu Bulbul v4 persona ID.")

    @property
    def phone_configured(self) -> bool:
        return bool(self.phone_public_url and self.twilio_auth_token)

    @property
    def phone_voice_configured(self) -> bool:
        return self.phone_voice_sample is not None and self.phone_voice_sample.is_file() and all(
            (self.models_dir / POCKET_MODEL_DIR / name).is_file() for name in POCKET_MODEL_FILES.values()
        )

    @property
    def whisper_path(self) -> Path:
        return self.models_dir / "whisper" / self.whisper_model

    @property
    def embedding_model_dir(self) -> Path:
        return self.models_dir / "multilingual-e5-small"

    @property
    def knowledge_index_path(self) -> Path:
        return self.knowledge_index_override or self.database_path.with_name(self.database_path.stem + "-knowledge.npz")

    @property
    def piper_voice_id(self) -> str:
        return self.telugu_piper_voice if self.language == "te" else self.piper_voice

    @property
    def piper_path(self) -> Path:
        return self.models_dir / "piper" / f"{self.piper_voice_id}.onnx"

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(ROOT / ".env")

        def project_path(key: str, default: Path) -> Path:
            return ROOT / Path(os.getenv(key, str(default))).expanduser()

        sample = os.getenv("VOICEDESK_PHONE_VOICE_SAMPLE", "").strip()
        clone_embedding = os.getenv("VOICEDESK_TELUGU_CLONE_EMBEDDING", "").strip()
        index = os.getenv("VOICEDESK_KNOWLEDGE_INDEX", "").strip()
        return cls(
            models_dir=project_path("VOICEDESK_MODELS_DIR", cls.models_dir),
            knowledge_dir=project_path("VOICEDESK_KNOWLEDGE_DIR", cls.knowledge_dir),
            whisper_model=os.getenv("VOICEDESK_WHISPER_MODEL", cls.whisper_model),
            piper_voice=os.getenv("VOICEDESK_PIPER_VOICE", cls.piper_voice),
            telugu_piper_voice=os.getenv("VOICEDESK_TELUGU_PIPER_VOICE", cls.telugu_piper_voice),
            telugu_indic_voice=os.getenv("VOICEDESK_TELUGU_INDIC_VOICE", "").strip().lower(),
            telugu_clone_embedding=(ROOT / Path(clone_embedding).expanduser()) if clone_embedding else None,
            zonos_port=int(os.getenv("VOICEDESK_ZONOS_PORT", str(cls.zonos_port))),
            zonos_token=os.getenv("VOICEDESK_ZONOS_TOKEN", "").strip(),
            zonos_warm_delivery=os.getenv("VOICEDESK_ZONOS_WARM_DELIVERY", "").strip().lower() in {"1", "true", "yes", "on"},
            telugu_speech_rate=float(os.getenv("VOICEDESK_TELUGU_SPEECH_RATE", str(cls.telugu_speech_rate))),
            telugu_sentence_pause_ms=int(os.getenv("VOICEDESK_TELUGU_SENTENCE_PAUSE_MS", str(cls.telugu_sentence_pause_ms))),
            language=os.getenv("VOICEDESK_LANGUAGE", cls.language),
            cpu_threads=int(os.getenv("VOICEDESK_CPU_THREADS", str(cls.cpu_threads))),
            claude_enabled=os.getenv("VOICEDESK_CLAUDE_ENABLED", "").lower() in {"1", "true", "yes", "on"},
            claude_model=os.getenv("VOICEDESK_CLAUDE_MODEL", cls.claude_model).strip() or cls.claude_model,
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
            database_path=project_path("VOICEDESK_DATABASE", cls.database_path),
            n8n_webhook_url=os.getenv("VOICEDESK_N8N_WEBHOOK_URL", "").strip(),
            n8n_secret=os.getenv("VOICEDESK_N8N_SECRET", "").strip(),
            store_transcripts=os.getenv("VOICEDESK_STORE_TRANSCRIPTS", "1").lower() in {"1", "true", "yes", "on"},
            phone_public_url=os.getenv("VOICEDESK_PHONE_PUBLIC_URL", "").strip().rstrip("/"),
            twilio_auth_token=os.getenv("TWILIO_AUTH_TOKEN", "").strip(),
            phone_voice_sample=(ROOT / Path(sample).expanduser()) if sample else None,
            phone_languages=tuple(part.strip() for part in os.getenv("VOICEDESK_PHONE_LANGUAGES", "en,te").split(",")),
            phone_language_selection=os.getenv("VOICEDESK_PHONE_LANGUAGE_SELECTION", cls.phone_language_selection).strip().lower(),
            phone_telugu_voice=os.getenv("VOICEDESK_PHONE_TELUGU_VOICE", cls.phone_telugu_voice).strip(),
            reply_style=os.getenv("VOICEDESK_REPLY_STYLE", cls.reply_style).strip().lower(),
            google_tts_project=os.getenv("VOICEDESK_GOOGLE_TTS_PROJECT", "").strip(),
            google_tts_voice=os.getenv("VOICEDESK_GOOGLE_TTS_VOICE", cls.google_tts_voice).strip(),
            knowledge_index_override=(ROOT / Path(index).expanduser()) if index else None,
            sarvam_api_key=os.getenv("SARVAM_API_KEY", "").strip(),
            sarvam_telugu_speaker=os.getenv("VOICEDESK_SARVAM_TELUGU_SPEAKER", cls.sarvam_telugu_speaker).strip(),
        )
