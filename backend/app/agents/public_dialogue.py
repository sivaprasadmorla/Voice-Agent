import re

from ..schemas.knowledge import CallAnswer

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
    "te": "ఏ వివరాలు కావాలి? అపాయింట్మెంట్ గురించా, లేక హాస్పిటల్ సమాచారం కావాలా?",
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
