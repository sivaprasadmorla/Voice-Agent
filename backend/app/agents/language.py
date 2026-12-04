import re
from unicodedata import category

from .telugu import has_telugu

ENGLISH_ACKNOWLEDGEMENTS = {"ok", "okay", "hmm", "um", "yes", "no", "thanks", "thank you"}
ROMAN_TELUGU = {
    "avunu", "cheppandi", "cheppu", "cheyali", "cheyyali", "ekkada", "ela", "entha", "eppudu",
    "kavala", "kavali", "kuda", "malli", "naaku", "namaskaram", "sare", "undi", "untunda", "vaddu",
}


def reply_language(text: str, previous: str = "en", detected: str | None = None) -> str:
    if any(has_telugu(char) and category(char).startswith("L") for char in text):
        return "te"
    words = " ".join(re.findall(r"[a-z]+", text.casefold()))
    if not words or words in ENGLISH_ACKNOWLEDGEMENTS:
        return previous
    if detected == "te" or ROMAN_TELUGU.intersection(words.split()):
        return "te"
    return "en"
