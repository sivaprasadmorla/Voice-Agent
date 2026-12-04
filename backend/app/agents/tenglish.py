import re

from .telugu import has_telugu

FALLBACK = "ఆ వివరాలు నా దగ్గర లేవు. సిబ్బంది మీకు చెప్పగలరు."
APPOINTMENT_SERVICES = re.compile(r"మీకు ఏ సేవ కావాలి\? మా సేవలు: (.+)\.")

# Common spoken loanwords for the optional mixed-language reply style.
PHRASES = (
    ("పళ్లు శుభ్రం చేయడం", "డెంటల్ క్లీనింగ్"),
    ("దంత పరీక్ష", "డెంటల్ చెకప్"),
    ("గుర్తింపు పత్రం", "ఐడీ ప్రూఫ్"),
    ("దంత చికిత్స రికార్డులు", "డెంటల్ రికార్డులు"),
    ("బీమా వర్తిస్తుందో లేదో", "ఇన్సూరెన్స్ కవర్ అవుతుందో లేదో"),
    ("అపాయింట్‌మెంట్ ఖాయమైంది", "అపాయింట్‌మెంట్ కన్ఫర్మ్ అయిందండీ"),
    ("మీ బుకింగ్ నంబర్", "మీ బుకింగ్ రిఫరెన్స్ నంబర్"),
)


def format_reply(text: str, *, browser_delivery: bool = False) -> str:
    if not has_telugu(text):
        return FALLBACK
    for original, replacement in PHRASES:
        text = text.replace(original, replacement)
    if browser_delivery:
        choices = APPOINTMENT_SERVICES.fullmatch(text)
        if choices:
            first, separator, last = choices[1].rpartition(", ")
            services = f"{first} లేదా {last}" if separator else last
            return f"మీకు {services}లో ఏది కావాలి?"
    return text
