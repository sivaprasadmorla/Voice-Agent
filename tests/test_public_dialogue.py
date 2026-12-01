from pathlib import Path

from backend.app.agents.receptionist import Receptionist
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
