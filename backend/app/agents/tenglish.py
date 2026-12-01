import re

from .telugu import has_telugu

GREETING = "నమస్కారం. ఇది {business}. నేను ఏఐ అసిస్టెంట్‌ని. చెప్పండి, మీకేం హెల్ప్ కావాలి?"
BROWSER_GREETING = "నమస్కారం, నేను {business} ఏ ఐ అసిస్టెంట్‌ని. చెప్పండి, మీకేం హెల్ప్ కావాలి?"
FALLBACK = "దాని గురించి నాకు కరెక్ట్ ఇన్ఫర్మేషన్ లేదు. మా క్లినిక్ స్టాఫ్‌ని ఒకసారి అడగండి."
SUNDAY_CLOSED = "సండే మా క్లినిక్ క్లోజ్ లో ఉంటుంది."
SUNDAY_STATUS_QUESTION = re.compile(
    r"(?:(?:is (?:the )?clinic |are you )?(?:open|closed) (?:on )?sunday"
    r"|sunday (?:open|closed)(?: (?:aa|ah))?"
    r"|(?:సండే|ఆదివారం)(?: రోజు)?(?: (?:మా )?క్లినిక్)? (?:ఓపెన్|క్లోజ్|తెరిచి|మూసి)"
    r"(?: ?లో)?(?: (?:ఉంటుందా|ఉంటారా|ఆ|నా))?)"
)
OPENING_HOURS = re.compile(
    r"([^.!?]+?), ((?:ఉదయం|మధ్యాహ్నం|సాయంత్రం|రాత్రి) [^.]+) మా క్లినిక్ ఓపెన్ లో ఉంటుంది\."
)
APPOINTMENT_SERVICES = re.compile(r"మీకు ఏ సేవ కావాలి\? మా సేవలు: (.+)\.")

# Keep English loan words in Telugu script so Telugu voices pronounce them consistently.
PHRASES = (
    ("మీరు అడిగింది నాకు సరిగ్గా అర్థం కాలేదండీ. క్లినిక్ వేళలు, సేవలు లేదా అపాయింట్‌మెంట్ గురించి అడగాలనుకుంటున్నారా?", FALLBACK),
    ("సోమవారం నుంచి శనివారం దాకా", "సోమవారం నుంచి శనివారం వరకు"),
    ("ఆదివారం క్లినిక్ మూసి ఉంటుంది.", SUNDAY_CLOSED),
    ("క్లినిక్ తెరిచి ఉంటుందండీ.", "మా క్లినిక్ ఓపెన్ లో ఉంటుంది."),
    ("పళ్లు శుభ్రం చేయడం", "డెంటల్ క్లీనింగ్"),
    ("దంత పరీక్ష", "డెంటల్ చెకప్"),
    ("మొదటిసారి వచ్చేటప్పుడు", "ఫస్ట్ విజిట్‌కి"),
    ("గుర్తింపు పత్రం", "ఐడీ ప్రూఫ్"),
    ("దంత చికిత్స రికార్డులు", "డెంటల్ రికార్డులు"),
    ("బీమా వర్తిస్తుందో లేదో", "ఇన్సూరెన్స్ కవర్ అవుతుందో లేదో"),
    ("క్లినిక్ సిబ్బంది", "క్లినిక్ స్టాఫ్"),
    ("ఖర్చు ", "ఛార్జ్ "),
    ("ఖాళీ ఉందండీ", "స్లాట్ అవైలబుల్ ఉందండీ"),
    ("మీకు ఏ సమయం కుదురుతుంది?", "మీకు ఏ టైమ్ ఓకే?"),
    ("అపాయింట్‌మెంట్ ఖాయమైంది", "అపాయింట్‌మెంట్ కన్ఫర్మ్ అయిందండీ"),
    ("మీ బుకింగ్ నంబర్", "మీ బుకింగ్ రిఫరెన్స్ నంబర్"),
    ("మీ మాట వినిపించలేదండీ. మరోసారి చెబుతారా?", "క్లియర్‌గా వినిపించలేదండీ. ఇంకోసారి రిపీట్ చేస్తారా?"),
    ("ఫోన్ చేసినందుకు ధన్యవాదాలండీ. నమస్కారం.", "కాల్ చేసినందుకు థాంక్స్ అండీ. నమస్కారం."),
)


def format_reply(text: str, question: str = "", *, browser_delivery: bool = False) -> str:
    if not has_telugu(text):
        return FALLBACK
    for original, replacement in PHRASES:
        text = text.replace(original, replacement)
    if browser_delivery:
        text = OPENING_HOURS.sub(r"\1 మా క్లినిక్ ఓపెన్ లో ఉంటుంది. \2.", text)
        choices = APPOINTMENT_SERVICES.fullmatch(text)
        if choices:
            first, separator, last = choices[1].rpartition(", ")
            services = f"{first} లేదా {last}" if separator else last
            return f"మీకు {services}లో ఏది కావాలి?"
        text = text.replace(
            "మీకు ఏ తేదీ కుదురుతుందండీ? ఈరోజు, రేపు లేదా మీకు కుదిరే వారం రోజు చెప్పండి.",
            "మీకు ఏ రోజు ఓకే? ఈరోజు, రేపు లేదా మీకు కుదిరే రోజు చెప్పండి.",
        )
    else:
        text = OPENING_HOURS.sub(r"మా క్లినిక్ ఓపెన్ లో ఉంటుంది, \1. టైమింగ్స్ \2.", text)
    question = " ".join(question.casefold().replace("\u200c", "").split()).rstrip("?.! ")
    if SUNDAY_CLOSED in text and any(day in question for day in ("sunday", "ఆదివారం", "సండే")):
        if browser_delivery and SUNDAY_STATUS_QUESTION.fullmatch(question):
            return "సండే క్లోజ్ లో ఉంటుంది."
        rest = text.replace(SUNDAY_CLOSED, "").strip()
        return f"{SUNDAY_CLOSED} {rest}".rstrip()
    return text
