import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from unicodedata import category

from ..schemas.booking import OfferInput
from ..services.booking_service import BookingService
from ..services.errors import BookingConflict, BookingError, BookingExpired, BookingInvalid
from . import telugu

ISO_DAY = re.compile(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b")
TIME_24 = re.compile(r"(?:at\s+)?([0-9]{1,2}):([0-9]{2})")
TIME_12 = re.compile(r"(?:at\s+)?([0-9]{1,2})(?::([0-9]{2}))?\s*(am|pm)")
CONFIRMATIONS = {"confirm booking", "yes confirm booking", "yes, confirm booking"}
CANCEL_DRAFT = {"cancel", "no", "cancel booking", "start over"}
TELUGU_CONFIRMATIONS = {"బుకింగ్ నిర్ధారించండి", "బుకింగ్ కన్ఫర్మ్ చేయండి", "అపాయింట్‌మెంట్ ఖాయం చేయండి"}
TELUGU_CANCEL = {"రద్దు", "రద్దు చేయండి", "వద్దు", "మళ్లీ ప్రారంభించండి", "బుకింగ్ రద్దు చేయండి"}
TELUGU_NUMBERS = {
    "నలభై ఐదు": "45", "పదిహేను": "15", "ముప్పై": "30", "పన్నెండు": "12", "పదకొండు": "11", "పది": "10",
    "తొమ్మిది": "9", "ఎనిమిది": "8", "ఏడు": "7", "ఆరు": "6", "ఐదు": "5", "నాలుగు": "4",
    "మూడు": "3", "రెండు": "2", "ఒకటి": "1", "ఒంటి": "1",
}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
SPOKEN_HOURS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")


@dataclass
class BookingDraft:
    service_id: str | None = None
    day: date | None = None
    starts_at: datetime | None = None
    offer_id: str | None = None


class AppointmentDialogue:
    def __init__(self, booking: BookingService, *, language: str = "en"):
        self.booking = booking
        self.language = language

    def say(self, english: str, localized: str) -> str:
        return localized if self.language == "te" else english

    def _service_name(self, name: str) -> str:
        return telugu.service_title(name) if self.language == "te" else name

    def _day(self, text: str) -> date | None:
        text = text.translate(telugu.DIGITS)
        exact = ISO_DAY.search(text)
        if exact:
            try:
                return date.fromisoformat(exact.group())
            except ValueError as exc:
                raise BookingInvalid("That calendar date is invalid. Use YYYY-MM-DD.") from exc
        today = self.booking.local(self.booking.clock()).date()
        if re.search(r"\btomorrow\b", text) or "రేపు" in text:
            return today + timedelta(days=1)
        if re.search(r"\btoday\b", text) or any(term in text for term in ("ఈరోజు", "ఈ రోజు", "ఇవాళ", "ఈవాళ")):
            return today
        weekday = re.search(r"\b(" + "|".join(WEEKDAYS) + r")\b", text)
        if weekday:
            days_ahead = (WEEKDAYS.index(weekday[1]) - today.weekday()) % 7
            return today + timedelta(days=days_ahead or 7)
        if self.language == "te":
            for index, day_name in enumerate(telugu.DAYS.values()):
                if day_name in text:
                    days_ahead = (index - today.weekday()) % 7
                    return today + timedelta(days=days_ahead or 7)
        return None

    @staticmethod
    def _time(text: str) -> str | None:
        text = text.translate(telugu.DIGITS).replace("a.m", "am").replace("p.m", "pm").strip(" .!?")
        spoken = re.fullmatch(r"(?:at\s+)?(" + "|".join(SPOKEN_HOURS) + r")(?:\s+(thirty|fifteen|forty-five))?\s+(am|pm)", text)
        if spoken:
            hour = SPOKEN_HOURS.index(spoken[1]) + 1
            minute = {"thirty": "30", "fifteen": "15", "forty-five": "45"}.get(spoken[2], "00")
            text = f"{hour}:{minute} {spoken[3]}"
        if telugu.has_telugu(text):
            periods = {"ఉదయం": "am", "పొద్దున్న": "am", "మధ్యాహ్నం": "pm", "సాయంత్రం": "pm", "రాత్రి": "pm"}
            period = next((value for term, value in periods.items() if term in text), "")
            for term in (*periods, "గంటలకు", "గంటలకి", "గంటలు", "గంటకు", "గంట", "నిమిషాలకు", "నిమిషాలు", "కు", "కి"):
                text = text.replace(term, " ")
            for spoken, number in TELUGU_NUMBERS.items():
                text = text.replace(spoken, number)
            parts = text.strip().split()
            if len(parts) == 1 and parts[0].isdigit():
                parts[0] += ":00"
            if len(parts) == 2 and all(part.isdigit() for part in parts):
                parts = [":".join(parts)]
            text = " ".join([*parts, period]).strip()
        clock12 = TIME_12.fullmatch(text)
        if clock12:
            hour = int(clock12[1])
            if not 1 <= hour <= 12:
                return None
            return f"{hour % 12 + (12 if clock12[3] == 'pm' else 0):02d}:{int(clock12[2] or 0):02d}"
        clock24 = TIME_24.fullmatch(text)
        return f"{int(clock24[1]):02d}:{clock24[2]}" if clock24 else None

    def advance(
        self, message: str, text: str, draft: BookingDraft | None, service_keys: tuple[str, ...],
    ) -> tuple[str, BookingDraft | None]:
        command = text.strip(" .!?")
        confirmations = CONFIRMATIONS | TELUGU_CONFIRMATIONS if self.language == "te" else CONFIRMATIONS
        cancellations = CANCEL_DRAFT | TELUGU_CANCEL if self.language == "te" else CANCEL_DRAFT
        if draft is None:
            if command in confirmations:
                return self.say("Start a booking first so I can show an appointment for you to confirm.",
                                "నిర్ధారించడానికి ముందు కొత్త అపాయింట్‌మెంట్ బుకింగ్ ప్రారంభించండి."), None
            if re.search(r"\b(?:cancel|reschedule|change)\b", text) or any(word in text for word in ("రద్దు", "మార్చాలి")):
                return self.say(f"Please contact {self.booking.business.team} to change an existing appointment.",
                                "ఇప్పటికే ఉన్న అపాయింట్‌మెంట్ మార్చడానికి క్లినిక్ సిబ్బందిని సంప్రదించండి."), None
            draft = BookingDraft()
        elif command in cancellations:
            return self.say("I cancelled this booking request. You can ask to book again whenever you're ready.",
                            "ఈ బుకింగ్ అభ్యర్థన రద్దయింది. కొత్త అపాయింట్‌మెంట్ కోసం మళ్లీ అడగండి."), None
        if draft.service_id is not None and draft.service_id not in self.booking.services:
            return self.say("That service has changed. Ask to book again to see the current services.",
                            "ఆ సేవ మారింది. ప్రస్తుతం అందుబాటులో ఉన్న సేవల కోసం మళ్లీ బుకింగ్ ప్రారంభించండి."), None

        if draft.offer_id:
            if command not in confirmations:
                return self.say("Say 'confirm booking' to approve the proposed appointment, or 'cancel' to discard it.",
                                "అపాయింట్‌మెంట్ ఖాయం చేయడానికి ‘బుకింగ్ నిర్ధారించండి’ అని చెప్పండి. లేదంటే ‘రద్దు చేయండి’ అని చెప్పండి."), draft
            try:
                appointment = self.booking.confirm(draft.offer_id, confirmed=True)
            except (BookingConflict, BookingExpired, BookingInvalid) as exc:
                draft.offer_id = draft.starts_at = None
                return self.say(f"{exc} Send a date or another available time.",
                                "ఈ బుకింగ్‌ను నిర్ధారించలేకపోయాను. మరో తేదీ లేదా అందుబాటులో ఉన్న సమయం ఎంచుకోండి."), draft
            except BookingError as exc:
                return self.say(str(exc), "ఇప్పుడు బుకింగ్ పూర్తికాలేదు. కొద్దిసేపటి తరువాత మళ్లీ ప్రయత్నించండి."), draft
            start = appointment.starts_at.strftime("%A, %d %B at %H:%M")
            return self.say(
                f"Your {appointment.service_name} is confirmed for {start}. Your reference is {appointment.reference}.",
                f"{telugu.spoken_date(appointment.starts_at.date())} తేదీన {telugu.clock_label(appointment.starts_at.time())}కి "
                f"మీ {self._service_name(appointment.service_name)} అపాయింట్‌మెంట్ ఖాయమైంది. "
                f"మీ బుకింగ్ నంబర్ {appointment.reference}.",
            ), None

        if draft.service_id is None:
            if len(service_keys) != 1:
                services = ", ".join(self._service_name(item.name) for item in self.booking.service_list())
                return self.say(f"Which service would you like to book? We offer {services}.",
                                f"మీకు ఏ సేవ కావాలి? మా సేవలు: {services}."), draft
            draft.service_id = service_keys[0]

        if draft.starts_at is None:
            try:
                new_day = self._day(text)
                if new_day is not None:
                    draft.day = new_day
                if draft.day is None:
                    return self.say("What date works for you? You can say today, tomorrow, or a day of the week.",
                                    "మీకు ఏ తేదీ కుదురుతుందండీ? ఈరోజు, రేపు లేదా మీకు కుదిరే వారం రోజు చెప్పండి."), draft
                availability = self.booking.availability(draft.service_id, draft.day)
            except BookingError as exc:
                draft.day = None
                return self.say(str(exc), "ఈరోజు లేదా ఆ తర్వాత మీకు కుదిరే రోజు చెప్పండి."), draft
            if not availability.slots:
                day = draft.day
                draft.day = None
                return self.say(f"There are no available slots on {day}. Please choose another date.",
                                f"{telugu.spoken_date(day)} తేదీన ఖాళీ లేదండీ. మీకు ఇంకే రోజు కుదురుతుంది?"), draft
            requested_time = self._time(command)
            matches = [slot for slot in availability.slots if slot.starts_at.strftime("%H:%M") == requested_time]
            if len(matches) != 1:
                shown = ", ".join(f"{telugu.clock_label(slot.starts_at.time())}కి" for slot in availability.slots[:3])
                spoken_times = ", ".join(slot.starts_at.strftime("%I:%M %p").lstrip("0") for slot in availability.slots[:5])
                prefix = self.say("That time is unavailable. ", "ఆ సమయం అందుబాటులో లేదు. ") if requested_time else ""
                return prefix + self.say(
                    f"On {draft.day:%A, %d %B}, I have {spoken_times} in clinic time. What time works for you?",
                    f"{telugu.spoken_date(draft.day)} తేదీన {shown} ఖాళీ ఉందండీ. మీకు ఏ సమయం కుదురుతుంది?",
                ), draft
            draft.starts_at = matches[0].starts_at
            return self.say("What name should I use for the booking? Start your reply with 'my name is'.",
                            "అపాయింట్‌మెంట్ ఎవరి పేరుతో బుక్ చేయాలి? ‘నా పేరు’ అని మొదలుపెట్టి మీ పేరు చెప్పండి."), draft

        full_name = re.fullmatch(r"\s*(?:my name is|name is|name:|నా పేరు)\s+(.+?)\s*[.!?]?\s*", message, re.IGNORECASE)
        if full_name is None:
            return self.say("Start your reply with 'my name is' so I can prepare the appointment for confirmation.",
                            "‘నా పేరు’ అని మొదలుపెట్టి అపాయింట్‌మెంట్ కోసం మీ పేరు చెప్పండి."), draft
        name = " ".join(full_name[1].split())
        if not 2 <= len(name) <= 80 or not all(c.isalpha() or category(c).startswith("M") or c in " .'-’" for c in name):
            return self.say("Please provide a name of 2 to 80 letters, with spaces or standard name punctuation.",
                            "దయచేసి 2 నుంచి 80 అక్షరాల మధ్య మీ పేరు చెప్పండి."), draft
        try:
            offer = self.booking.offer(OfferInput(service_id=draft.service_id, starts_at=draft.starts_at, customer_name=name))
        except BookingError as exc:
            draft.starts_at = None
            return self.say(f"{exc} Please choose another time.",
                            "ఈ సమయానికి అపాయింట్‌మెంట్ బుక్ చేయలేకపోయాను. దయచేసి మరో సమయం ఎంచుకోండి."), draft
        draft.offer_id = offer.offer_id
        start = offer.starts_at.strftime("%A, %d %B at %H:%M")
        if self.language == "te":
            unit = "రూపాయలు" if self.booking.business.currency == "INR" else self.booking.business.price_unit
            return (
                f"{name} పేరుతో {self._service_name(offer.service_name)} కోసం "
                f"{telugu.spoken_date(offer.starts_at.date())} తేదీన {telugu.clock_label(offer.starts_at.time())}కి బుక్ చేయవచ్చు. "
                f"ధర {offer.price:,} {unit}. పది నిమిషాల్లో ‘బుకింగ్ నిర్ధారించండి’ లేదా ‘రద్దు చేయండి’ అని చెప్పండి.",
                draft,
            )
        return (
            f"I can book {offer.service_name} for {name} on {start}, clinic time, "
            f"for {offer.price:,} {self.booking.business.price_unit}. Say 'confirm booking' within ten minutes or 'cancel'.",
            draft,
        )
