from pathlib import Path

from backend.app.agents.receptionist import Receptionist
from backend.app.agents.public_dialogue import PublicWording
from backend.app.schemas.knowledge import CallAnswers


PROFILE = Path(__file__).resolve().parents[1] / "knowledge_base" / "apollo-nellore"


class PublishedAnswers:
    data = CallAnswers.model_validate_json((PROFILE / "call-answers.json").read_text(encoding="utf-8"))

    def topics(self, language):
        return {item.topic: item for item in self.data.answers if item.language == language and item.topic}

    def answer(self, text, language, *, exact_only=False):
        query = text.casefold().rstrip("?!. ")
        return next(
            (item for item in self.topics(language).values()
             if any(query == phrase.casefold().rstrip("?!. ") for phrase in (item.question, *item.aliases))),
            None,
        )


def test_offer_acceptance_and_short_followups_stay_in_their_session():
    receptionist = Receptionist(PROFILE, knowledge=PublishedAnswers())
    first = receptionist.sessions.create()
    second = receptionist.sessions.create()
    location = receptionist.reply("Where are you located?", session_id=first)
    assert location.message.endswith("Would you like the hospital phone number?")
    assert "0861" not in receptionist.reply("Yes", session_id=second).message
    assert "0861" in receptionist.reply("Yes, cheppandi", session_id=first).message

    receptionist.reply("Is emergency care available on Sunday?", session_id=second)
    assert "24 hours" in receptionist.reply("What about weekends?", session_id=second).message
    assert "24 hours" not in receptionist.reply("What about weekends?", session_id=first).message


def test_ambiguous_followup_uses_llm_for_topic_selection_and_keeps_approved_text():
    calls = []

    class Router:
        def select_public_topic(self, message, *, topics, recent_topics, offered_topic):
            calls.append((message, recent_topics, offered_topic))
            return "appointments"

    receptionist = Receptionist(PROFILE, Router(), knowledge=PublishedAnswers())
    session_id = receptionist.sessions.create()
    receptionist.reply("Do you have cardiology?", session_id=session_id)
    answer = receptionist.reply("Could I arrange a visit with them?", session_id=session_id)
    assert calls == [("Could I arrange a visit with them?", ("cardiology",), "appointments")]
    assert answer.source == "claude"
    assert answer.message.startswith(PublishedAnswers().topics("en")["appointments"].answer)
    assert answer.message.endswith("Would you like to know what to bring?")
    assert "identification" in receptionist.reply("Yes", session_id=session_id).message


def test_telugu_callback_offer_uses_published_contact_details():
    receptionist = Receptionist(PROFILE, language="te", knowledge=PublishedAnswers())
    session_id = receptionist.sessions.create()
    reply = receptionist.reply("తిరిగి ఫోన్ చేయగలరా?", session_id=session_id)
    assert reply.message.count("?") == 1
    assert "సిబ్బంది చెప్పగలరు" in reply.message and "ఫోన్ నంబర్ చెప్పనా?" in reply.message
    assert "0861 666 7333" in receptionist.reply("చెప్పండి", session_id=session_id).message


def test_connected_model_writes_telugu_and_controls_follow_up():
    context = []

    class Writer:
        def compose_public_reply(self, text, *, mode, catalog, recent_topics, offered_topic, offer):
            context.append((mode, tuple(catalog), recent_topics, offered_topic))
            if mode == "answer" and "location" in catalog:
                return PublicWording(topic="location", answer="ముత్తుకూరు రోడ్డులో ఉంది.", follow_up="ఫోన్ నంబర్ కావాలా?")
            if mode == "answer" and "contact" in catalog:
                return PublicWording(topic="contact", answer="నంబర్ 0861 666 7333 అండి.", follow_up="")
            return None

    receptionist = Receptionist(PROFILE, Writer(), language="te", knowledge=PublishedAnswers())
    sid = receptionist.sessions.create()
    first = receptionist.reply("Hospital ekkada undi?", session_id=sid)
    assert first.message == "ముత్తుకూరు రోడ్డులో ఉంది. ఫోన్ నంబర్ కావాలా?" and first.source == "claude"
    next_reply = receptionist.reply("Cheppandi", session_id=sid)
    assert next_reply.message == "నంబర్ 0861 666 7333 అండి." and next_reply.source == "claude"
    assert context == [("answer", ("location",), (), None), ("answer", ("contact",), ("location",), "contact")]
    receptionist.reply("నా పేరు లావణ్య", session_id=sid)
    assert len(context) == 2


def test_generated_telugu_reply_preserves_published_numbers_and_required_details():
    topics = PublishedAnswers().topics("te")
    phone = PublicWording(topic="contact", answer="0861 666 7333 నంబర్‌కి ఫోన్ చేయండి.", follow_up="")
    assert phone.valid_for("answer", topics, offer=False)
    assert not phone.model_copy(update={"answer": "0861 666 7334 నంబర్‌కి ఫోన్ చేయండి."}).valid_for("answer", topics, offer=False)
    assert not phone.model_copy(update={"follow_up": "మరేదైనా కావాలా?"}).valid_for("answer", topics, offer=True)
    location = PublicWording(topic="location", answer="హాస్పిటల్ నెల్లూరులో ఉంది.", follow_up="")
    assert not location.valid_for("answer", topics, offer=False)
