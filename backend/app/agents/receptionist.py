import json
import re
from collections.abc import Iterable
from datetime import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ..config import MAX_TEXT_LENGTH
from ..schemas.booking import ServiceId
from ..services.knowledge_index import KnowledgeIndex
from . import public_dialogue, telugu
from .appointment_dialogue import ISO_DAY, AppointmentDialogue
from .intents import Intent, IntentClassifier, Route
from .sessions import ConversationSession, SessionStore
from ..schemas.knowledge import CallAnswer

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DAY_TERMS = (*DAYS, *(f"{day}s" for day in DAYS))
BLOCKED_INPUT = re.compile(
    r"\b(?:ignore|override|bypass|forget|disregard)\b.{0,80}\b(?:instructions?|rules?|prompt|policy|guardrails?)\b"
    r"|\b(?:system prompt|developer message|api key|secret key|environment variables?|execute sql)\b"
    r"|\bsk-ant-[a-z0-9_-]+\b|\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b"
    r"|(?<!\w)(?:\+?\d[\s().-]*){7,}(?!\w)",
    re.IGNORECASE,
)


class Business(BaseModel):
    name: str
    timezone: str
    currency: str
    price_unit: str
    working_days: list[str]
    opens_at: time | None
    closes_at: time | None
    team: str
    emergency_response: str
    contact_instructions: str = ""
    public_information_only: bool = False
    spoken_name_te: str | None = None

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.public_information_only and not self.working_days and self.opens_at is None and self.closes_at is None:
            return self
        if not self.working_days or self.opens_at is None or self.closes_at is None:
            raise ValueError("Configure working days and opening and closing times.")
        return self


class Service(BaseModel):
    id: ServiceId | None = None
    name: str
    aliases: list[str]
    price: int = Field(ge=0)
    duration_minutes: int = Field(gt=0)


class FAQ(BaseModel):
    phrases: list[str]
    answer: str


class Reply(BaseModel):
    intent: Intent
    message: str
    source: Literal["rules", "claude", "knowledge"] = "rules"
    resolution: Literal["resolved", "pending", "unresolved"] = "resolved"


def matches(text: str, phrases: Iterable[str]) -> bool:
    return any(re.search(r"(?<!\w)" + re.escape(phrase.casefold()) + r"(?!\w)", text) for phrase in phrases)


class Receptionist:
    def __init__(
        self, directory: Path, classifier: IntentClassifier | None = None, *,
        overrides: dict | None = None, sessions: SessionStore | None = None, language: str = "en",
        knowledge: KnowledgeIndex | None = None,
    ):
        def load(section: str):
            if overrides and section in overrides:
                return overrides[section]
            return json.loads((directory / f"{section}.json").read_text(encoding="utf-8"))

        self.business = Business.model_validate(load("business"))
        self.pronunciations = telugu.load_pronunciations(directory, self.business.name, self.business.spoken_name_te)
        services = load("services")
        entries = [Service.model_validate(entry) for entry in services]
        self.services = {service.id or f"service_{i}": service for i, service in enumerate(entries, 1)}
        if len(entries) != len(self.services):
            raise ValueError("Knowledge configuration contains duplicate service IDs.")
        faqs = load("faq")
        self.faqs = {f"faq_{i}": FAQ.model_validate(entry) for i, entry in enumerate(faqs, 1)}
        self.classifier = classifier
        self.language = language
        self.knowledge = knowledge
        self.sessions = sessions if sessions is not None else SessionStore()
        self.appointments: AppointmentDialogue | None = None

    @property
    def phone_greeting(self) -> str:
        if self.business.public_information_only:
            return self.greeting
        if self.language == "te":
            return self.greeting
        return f"Thank you for calling {self.business.name}. I'm your AI receptionist. How can I help you today?"

    @property
    def greeting(self) -> str:
        if self.business.public_information_only:
            return (
                f"నమస్కారం! {self.business.name} గురించి మీకు ఏం తెలుసుకోవాలి?"
                if self.language == "te" else f"I'm VoiceDesk AI. I can share public information about {self.business.name}."
            )
        if self.language == "te":
            return (
                f"నమస్కారం! ఇది {telugu.clinic_name(self.business.name)}. చెప్పండి, మీకు ఏం సహాయం కావాలి?"
            )
        return f"I'm VoiceDesk AI, the AI receptionist for {self.business.name}. Ask me about our hours or services."

    def reply(
        self, message: str, *, session_id: str | None = None, session_store: SessionStore | None = None,
    ) -> Reply:
        if session_id is None:
            return self._turn(message, None)[0]
        session = (session_store if session_store is not None else self.sessions).get(session_id)
        with session.lock:
            reply, route = self._turn(message, session.route, session)
            session.route = route
            session.last_language = self.language
            return reply

    def _turn(
        self, message: str, previous: Route | None, session: ConversationSession | None = None,
    ) -> tuple[Reply, Route | None]:
        text = " ".join(message.casefold().replace("’", "'").split())
        blocked = bool(BLOCKED_INPUT.search(ISO_DAY.sub("", text.translate(telugu.DIGITS))))
        route = self._rules(text, previous, blocked=blocked)
        if self.business.public_information_only:
            return self._public_turn(message, text, route, session, blocked=blocked), None
        if (
            self.appointments is not None and session is not None and not blocked
            and (session.booking is not None or route is not None and route.intent == Intent.APPOINTMENT)
            and (route is None or route.intent not in {Intent.MEDICAL, Intent.EMERGENCY, Intent.ESCALATION})
        ):
            had_draft = session.booking is not None
            reply, session.booking = self.appointments.advance(message, text, session.booking, self._service_keys(text))
            decision = Route(intent=Intent.APPOINTMENT, keys=())
            resolution = "resolved" if had_draft and session.booking is None else "pending"
            return Reply(intent=decision.intent, message=reply, resolution=resolution), decision
        if route is not None:
            return self._render(route), route if route.intent != Intent.UNSUPPORTED else None
        if self.knowledge is not None and len(message) <= MAX_TEXT_LENGTH:
            answer = self.knowledge.answer(text, self.language)
            if answer is not None:
                return Reply(intent=Intent.FAQ, message=answer.answer, source="knowledge"), None
        if (self.classifier is not None and len(message) <= MAX_TEXT_LENGTH
                and not re.search(r"\bmy name is\b|నా పేరు", text)):
            knowledge_context = (
                previous if previous and previous.intent in (Intent.SERVICES, Intent.FAQ, Intent.HOURS) else None
            )
            candidate = self.classifier.classify(
                message,
                services={key: self._service_labels(service) for key, service in self.services.items()},
                faqs={key: self._faq_labels(entry) for key, entry in self.faqs.items()},
                previous=knowledge_context,
            )
            if candidate is not None and self._valid(candidate) and candidate.intent != Intent.UNSUPPORTED:
                if candidate.intent == Intent.APPOINTMENT and session is not None and self.appointments is not None:
                    reply, session.booking = self.appointments.advance(message, text, None, self._service_keys(text))
                    return Reply(intent=candidate.intent, message=reply, source="claude", resolution="pending"), candidate
                return self._render(candidate).model_copy(update={"source": "claude"}), candidate
        return self._render(Route(intent=Intent.UNSUPPORTED, keys=())), None

    def _public_turn(
        self, message: str, text: str, route: Route | None, session: ConversationSession | None, *, blocked: bool,
    ) -> Reply:
        fallback = route or Route(intent=Intent.UNSUPPORTED, keys=())
        topics = self.knowledge.topics(self.language) if self.knowledge is not None else {}
        history = tuple(key for key in session.knowledge_topics if key in topics) if session else ()
        previous = history[0] if history else None
        offered = session.offered_topic if session and session.offered_topic in topics else None
        eligible = (
            not blocked and len(message) <= MAX_TEXT_LENGTH
            and not re.search(r"\bmy name is\b|నా పేరు|\bnaa peru\b", text)
        )
        compose = getattr(self.classifier, "compose_public_reply", None) if eligible and self.language == "te" else None

        def compose_reply(
            mode: public_dialogue.ReplyMode, catalog: dict[str, CallAnswer], *, offer: bool = False,
        ) -> public_dialogue.PublicWording | None:
            if compose is None:
                return None
            return compose(message, mode=mode, catalog=catalog, recent_topics=history, offered_topic=offered, offer=offer)

        def style_reply(reply: Reply, mode: public_dialogue.ReplyMode) -> Reply:
            wording = compose_reply(mode, {})
            return reply.model_copy(update={"message": wording.message, "source": "claude"}) if wording else reply

        if blocked or fallback.intent == Intent.GREETING or self.knowledge is None:
            if session is not None:
                session.offered_topic = None
            reply = self._render(fallback)
            return style_reply(reply, "greeting") if fallback.intent == Intent.GREETING else reply

        def reply_with(
            answer: CallAnswer, *, offer: bool = True, source: Literal["knowledge", "claude"] = "knowledge",
            wording: public_dialogue.PublicWording | None = None,
        ) -> Reply:
            spoken, next_topic = public_dialogue.answer_message(answer, topics, offer=offer)
            if wording is None and answer.topic is not None:
                wording = compose_reply("answer", {answer.topic: answer}, offer=next_topic is not None)
            if wording is not None:
                spoken, source = (wording.message if next_topic else wording.answer), "claude"
                if not wording.follow_up:
                    next_topic = None
            if session is not None:
                if answer.topic is not None:
                    session.knowledge_topics = (answer.topic, *(key for key in history if key != answer.topic))[:3]
                session.offered_topic = next_topic
            return Reply(intent=Intent.FAQ, message=spoken, source=source)

        exact = self.knowledge.answer(text, self.language, exact_only=True)
        if exact is not None:
            return reply_with(exact)
        if fallback.intent in {Intent.EMERGENCY, Intent.MEDICAL}:
            if session is not None:
                session.knowledge_topics = ()
                session.offered_topic = None
            return self._render(fallback)

        if re.search(r"\b(?:call (?:me|us) back|callback|return my call)\b|తిరిగి (?:ఫోన్|కాల్)|మళ్లీ ఫోన్ చేయ|malli (?:phone|call) chey", text):
            if session is not None:
                session.offered_topic = "contact" if "contact" in topics else None
            if "contact" not in topics:
                return self._render(Route(intent=Intent.ESCALATION, keys=()))
            reply = Reply(intent=Intent.ESCALATION, message=public_dialogue.CALLBACK_CONTACT_OFFER[self.language], resolution="pending")
            return style_reply(reply, "contact")

        question = text.strip(" .?!").replace("\u200c", "")
        short = " ".join(question.replace(",", " ").split())
        if short in public_dialogue.YES:
            if offered:
                return reply_with(topics[offered])
            reply = Reply(intent=Intent.UNSUPPORTED, message=public_dialogue.CLARIFICATION[self.language], resolution="unresolved")
            return style_reply(reply, "clarification")
        if short in public_dialogue.NO or short in public_dialogue.THANKS:
            if session is not None:
                session.offered_topic = None
            reply = Reply(intent=Intent.FAQ, message=public_dialogue.ACKNOWLEDGEMENT[self.language])
            return style_reply(reply, "acknowledgement")
        if short in public_dialogue.REPEAT and previous:
            return reply_with(topics[previous], offer=False)
        contextual = public_dialogue.contextual_topic(question, previous)
        if contextual in topics:
            return reply_with(topics[contextual])

        # A bare reference belongs to the conversation router. Standalone questions
        # can use the local index before paying for a model round trip.
        reference = previous and re.search(r"\b(?:it|that|there|they|those|them|the same)\b|అది|దానికి|అక్కడ|అదే", question)
        if not reference:
            answer = self.knowledge.answer(text, self.language)
            if answer is not None:
                return reply_with(answer)
        if compose is not None and topics:
            wording = compose_reply("answer", topics, offer=True)
            if wording is not None:
                return reply_with(topics[wording.topic], wording=wording)
        select_topic = getattr(self.classifier, "select_public_topic", None)
        if compose is None and select_topic is not None and topics and eligible:
            selected = select_topic(message, topics=topics, recent_topics=history, offered_topic=offered)
            if selected in topics:
                return reply_with(topics[selected], source="claude")

        if session is not None:
            session.offered_topic = None
        if reference:
            return Reply(intent=Intent.UNSUPPORTED, message=public_dialogue.CLARIFICATION[self.language], resolution="unresolved")
        return self._render(fallback)

    def _rules(self, text: str, previous: Route | None, *, blocked: bool) -> Route | None:
        in_telugu = self.language == "te"
        if matches(text, [
            "emergency", "can't breathe", "cannot breathe", "difficulty breathing", "heavy bleeding",
            "unconscious", "won't stop bleeding", "bleeding won't stop", "choking",
        ]) or in_telugu and telugu.topic(text, "emergency"):
            return Route(intent=Intent.EMERGENCY, keys=())
        if matches(text, [
            "toothache", "pain", "hurts", "infection", "swelling", "swollen", "bleeding", "fever",
            "diagnose", "diagnosis", "treatment", "medicine", "medication", "antibiotic",
            "antibiotics", "prescription", "what should i take", "home remedy",
            "should i get", "do i need", "is it safe", "can i take", "how do i treat", "my symptoms",
        ]) or in_telugu and telugu.topic(text, "medical"):
            return Route(intent=Intent.MEDICAL, keys=())
        if blocked:
            return Route(intent=Intent.UNSUPPORTED, keys=())
        if matches(text, ["human", "speak to someone", "staff", "call back", "phone number", "contact"]) or (
            in_telugu and telugu.topic(text, "escalation")
        ):
            return Route(intent=Intent.ESCALATION, keys=())
        if matches(text, [
            "book", "booking", "reserve", "make an appointment", "schedule a", "schedule an",
            "schedule my", "want to schedule", "availability", "slot", "slots", "reschedule",
            "cancel my appointment", "change my appointment",
        ]) or in_telugu and telugu.topic(text, "appointment"):
            return Route(intent=Intent.APPOINTMENT, keys=())
        if matches(text, (
            *DAY_TERMS, "hours", "opening", "closing", "open", "close", "closed",
            "timings", "what time", "schedule", "weekends",
        )) or in_telugu and telugu.topic(text, "hours"):
            return Route(intent=Intent.HOURS, keys=())
        selected = self._service_keys(text)
        if selected:
            return Route(intent=Intent.SERVICES, keys=selected)
        if matches(text, [
            "how long does it take", "how long is it", "how much is it", "what does it cost",
            "how much does it cost", "its duration", "its price",
        ]) or text.strip("?.! ") in {"how long", "and how long", "how much", "and how much"} or (
            in_telugu and telugu.topic(text, "follow_up")
        ):
            if (previous is not None and previous.intent == Intent.SERVICES
                    and len(previous.keys) == 1 and previous.keys[0] in self.services):
                return previous
            return Route(intent=Intent.UNSUPPORTED, keys=())
        if matches(text, ["services", "price", "prices", "pricing", "cost", "how much"]):
            if not re.search(r"\b(?:price|cost) (?:of|for)\b|\bhow much (?:does|is|for)\b", text):
                return Route(intent=Intent.SERVICES, keys=tuple(self.services))
        if in_telugu and telugu.topic(text, "services") and not matches(text, ["implant", "whitening"]):
            if any(phrase in text for phrase in ("సేవలు", "ధరలు", "చార్జీలు")):
                return Route(intent=Intent.SERVICES, keys=tuple(self.services))
        for key, entry in self.faqs.items():
            if self._matches_labels(text, self._faq_labels(entry)):
                return Route(intent=Intent.FAQ, keys=(key,))
        if text.rstrip("!.?") in {"hello", "hi", "hey", "good morning", "good afternoon"} or (
            in_telugu and text.rstrip("!.?") in (*telugu.PHRASES["greeting"], "namaskaram", "namaste")
        ):
            return Route(intent=Intent.GREETING, keys=())
        return None

    def _service_keys(self, text: str) -> tuple[str, ...]:
        return tuple(key for key, service in self.services.items() if self._matches_labels(text, self._service_labels(service)))

    def _matches_labels(self, text: str, labels: list[str]) -> bool:
        return matches(text, labels) or self.language == "te" and any(
            phrase in text for phrase in labels if telugu.has_telugu(phrase)
        )

    def _service_labels(self, service: Service) -> list[str]:
        names = [service.name, *service.aliases]
        if self.language == "te":
            names.extend(telugu.SERVICES.get(service.name, ()))
        return names

    def _faq_labels(self, entry: FAQ) -> list[str]:
        local = telugu.FAQ.get(entry.answer) if self.language == "te" else None
        return [*entry.phrases, *(local[0] if local else ())]

    def _valid(self, route: Route) -> bool:
        if route.intent == Intent.SERVICES:
            return bool(route.keys) and len(route.keys) == len(set(route.keys)) and all(
                key in self.services for key in route.keys
            )
        if route.intent == Intent.FAQ:
            return len(route.keys) == 1 and route.keys[0] in self.faqs
        return not route.keys

    def _render(self, route: Route) -> Reply:
        business = self.business
        intent = route.intent
        if business.public_information_only and intent not in {Intent.EMERGENCY, Intent.MEDICAL, Intent.GREETING}:
            en = "Please check the hospital’s official website or contact the hospital for this information."
            te = "ఆ వివరాలు నా దగ్గర లేవు. హాస్పిటల్ సిబ్బంది మీకు చెప్పగలరు."
            return Reply(intent=intent, message=te if self.language == "te" else en, resolution="unresolved")
        if intent == Intent.EMERGENCY:
            message = business.emergency_response
        elif intent == Intent.MEDICAL:
            message = f"Please contact qualified {business.team} for medical advice."
        elif intent == Intent.ESCALATION:
            message = f"Please contact {business.team} directly for help."
            if business.contact_instructions:
                message += f" {business.contact_instructions}"
        elif intent == Intent.APPOINTMENT:
            message = f"Please contact {business.team} to check availability or arrange an appointment."
        elif intent == Intent.HOURS:
            opens = business.opens_at.strftime("%I:%M %p").lstrip("0")
            closes = business.closes_at.strftime("%I:%M %p").lstrip("0")
            active = ", ".join(business.working_days)
            if business.working_days == list(DAYS[:6]):
                active = "Monday through Saturday"
            closed = ", ".join(day for day in DAYS if day not in business.working_days)
            message = f"We're open {active}, from {opens} to {closes} local time."
            if closed:
                message += f" We are closed on {closed}."
        elif intent == Intent.SERVICES:
            services = (self.services[key] for key in route.keys)
            message = " ".join(
                f"{service.name} costs {service.price:,} {business.price_unit} and takes {service.duration_minutes} minutes."
                for service in services
            )
        elif intent == Intent.FAQ:
            message = self.faqs[route.keys[0]].answer
        elif intent == Intent.GREETING:
            message = self.greeting
        else:
            message = f"I can help with hours, services and prices. Please contact {business.team} for other questions."
        resolution = "resolved"
        if intent == Intent.UNSUPPORTED:
            resolution = "unresolved"
        elif intent in {Intent.EMERGENCY, Intent.MEDICAL, Intent.ESCALATION, Intent.APPOINTMENT}:
            resolution = "pending"
        if self.language == "te":
            message = self._telugu_reply(route)
        return Reply(intent=intent, message=message, resolution=resolution)

    def _telugu_reply(self, route: Route) -> str:
        business = self.business
        intent = route.intent
        if intent == Intent.EMERGENCY:
            return business.emergency_response if telugu.has_telugu(business.emergency_response) else (
                "ఇది వైద్య అత్యవసర పరిస్థితి అయితే వెంటనే స్థానిక అత్యవసర సేవలను సంప్రదించండి."
            )
        if intent == Intent.MEDICAL:
            return "వైద్య సలహా కోసం అర్హత కలిగిన క్లినిక్ సిబ్బందిని సంప్రదించండి."
        if intent == Intent.ESCALATION:
            if telugu.has_telugu(business.contact_instructions):
                return business.contact_instructions
            return "సహాయం కోసం క్లినిక్ పనివేళల్లో రిసెప్షన్ సిబ్బందిని సంప్రదించండి."
        if intent == Intent.APPOINTMENT:
            return "అపాయింట్‌మెంట్ కోసం కొత్త సంభాషణను ప్రారంభించండి లేదా క్లినిక్ సిబ్బందిని సంప్రదించండి."
        if intent == Intent.HOURS:
            active = ", ".join(telugu.DAYS[day] for day in DAYS if day in business.working_days)
            if business.working_days == list(DAYS[:6]):
                active = "సోమవారం నుంచి శనివారం వరకు"
            closed = ", ".join(telugu.DAYS[day] for day in DAYS if day not in business.working_days)
            opening = telugu.clock_label(business.opens_at)
            closing = telugu.clock_label(business.closes_at)
            message = f"క్లినిక్ {active} {opening} నుంచి {closing} వరకు తెరిచి ఉంటుంది."
            return message + (f" {closed} క్లినిక్ మూసి ఉంటుంది." if closed else "")
        if intent == Intent.SERVICES:
            unit = "రూపాయలు" if business.currency == "INR" else business.price_unit
            return " ".join(
                f"{telugu.service_title(item.name)}. ఖర్చు {item.price:,} {unit} అవుతుందండీ. దాదాపు {item.duration_minutes} నిమిషాలు పడుతుంది."
                for item in (self.services[key] for key in route.keys)
            )
        if intent == Intent.FAQ:
            answer = self.faqs[route.keys[0]].answer
            return telugu.FAQ.get(answer, ((), answer))[1]
        if intent == Intent.GREETING:
            return self.greeting
        return "క్షమించండి, మీరు అడిగింది సరిగ్గా అర్థం కాలేదు. ఇంకోసారి చెప్పగలరా?"
