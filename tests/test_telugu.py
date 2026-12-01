from datetime import datetime

import pytest

from backend.app.agents.appointment_dialogue import AppointmentDialogue
from backend.app.agents.receptionist import Receptionist
from backend.app.agents.telugu import for_speech
from backend.app.config import Settings
from backend.app.database.store import Database
from backend.app.services.booking_service import BookingService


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
    assert "ఉదయం తొమ్మిది గంటల నుంచి సాయంత్రం ఆరు గంటల వరకు" in spoken
    assert "వెయ్యి ఐదు వందల రూపాయలు" in spoken
    assert "ఉదయం తొమ్మిది గంటల ముప్పై నిమిషాలకు" in spoken
    assert "వీ డీ, సున్నా, ఒకటి, ఏ, బీ" in spoken
