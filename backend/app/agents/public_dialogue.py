import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..schemas.knowledge import CallAnswer
from .telugu import DIGITS, has_telugu

ReplyMode = Literal["answer", "greeting", "acknowledgement", "clarification", "contact"]
NUMERIC_VALUES = re.compile(r"\+?[0-9]+(?:[ ,.:/-][0-9]+)*")


class PublicWording(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    topic: str = Field(max_length=40)
    answer: str = Field(max_length=400)
    follow_up: str = Field(max_length=140)

    @property
    def message(self) -> str:
        if self.answer and self.follow_up and not self.answer.endswith((".", "!", "।")):
            return f"{self.answer}. {self.follow_up}"
        return " ".join(part for part in (self.answer, self.follow_up) if part)

    def valid_for(self, mode: ReplyMode, catalog: dict[str, CallAnswer], *, offer: bool) -> bool:
        if not has_telugu(self.message) or "?" in self.answer or any(char in self.message for char in "\n<>`{}"):
            return False
        if self.follow_up and (self.follow_up.count("?") != 1 or not self.follow_up.endswith("?")):
            return False
        reference = catalog.get(self.topic)
        if mode == "answer":
            if reference is None or not self.answer or self.follow_up and not (offer and reference.follow_up):
                return False
            if any(value not in self.answer for value in reference.required_values):
                return False
        elif self.topic or mode in {"greeting", "clarification", "contact"} and not self.follow_up:
            return False
        elif mode == "contact" and "నంబర్" not in self.follow_up:
            return False
        elif mode == "acknowledgement" and not self.answer:
            return False

        reference_text = reference.answer if reference else ""
        reference_numbers = set(NUMERIC_VALUES.findall(reference_text.translate(DIGITS)))
        answer_numbers = set(NUMERIC_VALUES.findall(self.answer.translate(DIGITS)))
        known_latin = set(re.findall(r"[a-z]+", reference_text.casefold()))
        generated_latin = set(re.findall(r"[a-z]+", self.message.casefold()))
        return (answer_numbers == reference_numbers and not NUMERIC_VALUES.search(self.follow_up.translate(DIGITS))
                and generated_latin <= known_latin)

YES = {"yes", "yes please", "sure", "go ahead", "please do", "cheppandi", "cheppu", "avunu",
       "yes cheppandi", "sare cheppandi", "avunu cheppandi",
       "అవును", "అవునండి", "చెప్పండి", "చెప్పు", "సరే చెప్పండి", "అవును చెప్పండి"}
NO = {"no", "no thanks", "no thank you", "not now", "no need", "vaddu", "వద్దు", "వద్దండి", "అవసరం లేదు"}
THANKS = {"thanks", "thank you", "thank you so much", "ధన్యవాదాలు", "థాంక్స్", "థాంక్యూ", "thanks andi"}
REPEAT = {"repeat", "repeat that", "can you repeat that", "say that again", "మళ్లీ చెప్పండి", "ఇంకోసారి చెప్పండి",
          "malli cheppandi"}
ACKNOWLEDGEMENT = {
    "en": "Of course. What else would you like to know?",
    "te": "సరే. ఇంకేమైనా తెలుసుకోవాలా?",
}
CLARIFICATION = {
    "en": "Which detail do you need about the hospital or your visit?",
    "te": "క్షమించండి, మీరు అడిగింది సరిగ్గా అర్థం కాలేదు. ఇంకోసారి చెప్పగలరా?",
}
CALLBACK_CONTACT_OFFER = {
    "en": "The hospital team can help. Would you like their phone number?",
    "te": "ఆ వివరాలు హాస్పిటల్ సిబ్బంది చెప్పగలరు. వాళ్ల ఫోన్ నంబర్ చెప్పనా?",
}


def answer_message(answer: CallAnswer, topics: dict[str, CallAnswer], *, offer: bool = True) -> tuple[str, str | None]:
    follow_up = answer.follow_up
    if offer and follow_up and follow_up.topic in topics and follow_up.topic != answer.topic:
        return f"{answer.answer} {follow_up.question}", follow_up.topic
    return answer.answer, None


def contextual_topic(question: str, previous: str | None) -> str | None:
    if previous is None:
        return None
    if re.fullmatch(r"(?:and )?(?:what about |how about |even )?(?:on )?(?:sundays?|saturdays?|weekends?|holidays?)"
                    r"|సండే కూడా|మరి ఆదివారం|ఆదివారం కూడా|sunday kuda|mari sunday", question):
        if previous == "emergency":
            return "emergency"
        if previous in {"hours", "location"}:
            return "hours"
    if re.fullmatch(r"(?:and )?(?:how (?:can|do) i book (?:it|that|one)|how (?:can|do) i book|how to book|"
                    r"can i book (?:it|that|one)|book it|ela book cheyali|ఎలా బుక్ చేయాలి|బుక్ ఎలా చేయాలి)", question):
        return "appointments"
    if re.fullmatch(r"(?:and )?(?:the (?:phone|contact) number|what(?:'s| is) the number|what number|phone number|"
                    r"number cheppandi|నంబర్ చెప్పండి|నంబర్ ఏంటి|ఫోన్ నంబర్)", question):
        return "contact"
    if re.fullmatch(r"(?:and )?(?:do i need (?:a )?referral|what about a referral|referral kavala|రెఫరల్ కావాలా)", question):
        return "referral"
    if re.fullmatch(r"(?:and )?(?:what should i bring|what documents|what do i need to bring|ఏం తీసుకురావాలి)", question):
        return "documents"
    if re.fullmatch(r"(?:and )?(?:how much(?: is (?:it|that))?|what about (?:the )?(?:fees?|charges)|"
                    r"entha avuthundi|ఫీజు ఎంత|ఎంత అవుతుంది)", question) and previous in {
        "appointments", "cardiology", "paediatrics", "orthopaedics", "fees",
    }:
        return "fees"
    return None
