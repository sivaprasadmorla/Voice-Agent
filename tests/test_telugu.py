from datetime import datetime
import json

import pytest

from backend.app.agents.appointment_dialogue import AppointmentDialogue
from backend.app.agents.language import reply_language
from backend.app.agents.receptionist import Receptionist
from backend.app.agents.telugu import for_speech, load_pronunciations
from backend.app.config import Settings
from backend.app.database.store import Database
from backend.app.services.booking_service import BookingService
from backend.app.services.speech_to_text import SpeechToText
from backend.app.services.text_to_speech import TextToSpeech
from backend.app.services.voice_pipeline import VoicePipeline
from backend.app.services.zonos_speech import ZonosTeluguSpeech


@pytest.mark.parametrize(("question", "intent", "text"), [
    ("ఆదివారం క్లినిక్ తెరిచి ఉంటుందా?", "hours", "ఆదివారం క్లినిక్ మూసి ఉంటుంది"),
    ("దంతాల క్లీనింగ్‌కు ఎంత ఖర్చు అవుతుంది?", "services", "1,500 రూపాయలు"),
    ("చెకప్ ఎంత?", "services", "800 రూపాయలు"),
    ("నా బీమా వర్తిస్తుందా?", "faq", "బీమా"),
    ("నాకు పంటి నొప్పి ఉంది. ఏ మందు తీసుకోవాలి?", "medical", "క్లినిక్ సిబ్బందిని సంప్రదించండి"),
    ("ఊపిరి ఆడటం లేదు", "emergency", "అత్యవసర సేవలను"),
    ("నమస్కారం", "greeting", "దంత క్లినిక్"),
])
def test_telugu_rules(question, intent, text):
    agent = Receptionist(Settings.knowledge_dir, language="te")
    reply = agent.reply(question)
    assert reply.intent == intent
    assert text in reply.message
    assert reply.source == "rules"


def test_telugu_booking_requires_explicit_confirmation(tmp_path):
    agent = Receptionist(Settings.knowledge_dir, language="te")
    bookings = BookingService(
        Database(tmp_path / "telugu.sqlite3"),
        agent.business,
        agent.services,
        clock=lambda: datetime(2027, 1, 4, 2),
    )
    agent.appointments = AppointmentDialogue(bookings, language="te")
    session = agent.sessions.create()

    def turn(text):
        return agent.reply(text, session_id=session)

    assert "ఏ తేదీ" in turn("నాకు దంతాల క్లీనింగ్ బుక్ చేయాలి").message
    assert "ఉదయం 9" in turn("మంగళవారం").message
    assert "నా పేరు" in turn("ఉదయం తొమ్మిది గంటలకు").message
    assert "నిర్ధారించండి" in turn("నా పేరు లావణ్య").message
    assert turn("అవును").resolution == "pending"
    assert bookings.list_appointments(day=None, status=None, limit=10, offset=0) == []
    confirmed = turn("బుకింగ్ నిర్ధారించండి")
    assert confirmed.resolution == "resolved"
    assert "ఖాయమైంది" in confirmed.message and "VD-" in confirmed.message
    appointment, = bookings.list_appointments(day=None, status=None, limit=10, offset=0)
    assert appointment.customer_name == "లావణ్య"


def test_telugu_speech_formats_prices_times_and_booking_references():
    spoken = for_speech("ఉదయం 9 నుంచి సాయంత్రం 6 వరకు. 1,500 రూపాయలు. ఉదయం 9:30కి. VD-01AB23CD45EF.")
    assert "ఉదయం తొమ్మిది నుంచి సాయంత్రం ఆరు వరకు" in spoken
    assert "వెయ్యి ఐదు వందల రూపాయలు" in spoken
    assert "ఉదయం తొమ్మిది గంటల ముప్పై నిమిషాలకు" in spoken
    assert "వీ డీ, సున్నా, ఒకటి, ఏ, బీ" in spoken


def test_telugu_spoken_numbers_names_and_approved_brand(tmp_path):
    (tmp_path / "pronunciations.te.json").write_text('{"DemoCare":"డెమో కేర్"}', encoding="utf-8")
    names = load_pronunciations(tmp_path, "Apollo Hospitals", "అపోలో హాస్పిటల్స్")
    display = "లావణ్య గారు, DemoCare నుంచి Apollo Hospitals కి ౦౧౨౩౪ 000 000కి ఫోన్ చేయండి."
    spoken = for_speech(display, names)
    assert "లావణ్య గారు, డెమో కేర్ నుంచి అపోలో హాస్పిటల్స్" in spoken
    assert "సున్నా ఒకటి రెండు మూడు నాలుగు, సున్నా సున్నా సున్నా, సున్నా సున్నా సున్నాకి" in spoken
    assert "DemoCare" in display and "000" in display
    assert for_speech("డిసెంబర్ 3, 2026న ఉదయం 9:30కి. ఫీజు ₹1,250.50.") == (
        "రెండు వేల ఇరవై ఆరు డిసెంబర్ మూడు తేదీన ఉదయం తొమ్మిది గంటల ముప్పై నిమిషాలకు. "
        "ఫీజు వెయ్యి రెండు వందల యాభై రూపాయలు యాభై పైసలు."
    )
    assert reply_language("mee hospital ekkada undi?") == "te"
    assert reply_language("Where is the hospital?") == "en"


def test_piper_rejects_english_voice_for_telugu_and_keeps_the_reply(tmp_path):
    settings = Settings(language="te", whisper_model="telugu-small", models_dir=tmp_path)
    assert settings.piper_path.stem == "te_IN-padmavathi-medium"
    settings.piper_path.parent.mkdir()
    settings.piper_path.write_bytes(b"placeholder")
    config = settings.piper_path.with_suffix(".onnx.json")
    config.write_text(json.dumps({"language": {"code": "en_US"}, "espeak": {"voice": "en-us"}}))
    voice = VoicePipeline.synthesizer(settings)
    assert isinstance(voice, TextToSpeech) and not voice.files_present
    pipeline = VoicePipeline(Receptionist(Settings.knowledge_dir, language="te"), SpeechToText(settings), voice)
    turn = pipeline.text("namaskaram", speak=True)
    assert "నమస్కారం" in turn.reply.message
    assert turn.audio is None and "Telugu (India) Piper voice is unavailable" in turn.audio_error
    config.write_text(json.dumps({"language": {"code": "te_IN"}, "espeak": {"voice": "te"}}))
    assert voice.files_present


def test_zonos_uses_configured_speaker_and_telugu(tmp_path):
    embedding = tmp_path / "Sravya_te_F_1.embedding.npy"
    embedding.write_bytes(b"\x93NUMPY-test")
    voice = VoicePipeline.synthesizer(Settings(
        language="te", whisper_model="telugu-small", telugu_clone_embedding=embedding, zonos_token="synthetic",
    ))
    assert isinstance(voice, ZonosTeluguSpeech) and voice.voice_id == "Sravya_te_F_1"
    request = voice._request_body("నమస్కారం", stream=False)
    assert request["language"] == "te" and request["speaker_mode"] == "embedding"
    assert request["speaker_embedding_base64"] and request["text_normalization"] is False
