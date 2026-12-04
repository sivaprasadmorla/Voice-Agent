import re
import json
from datetime import date, time
from pathlib import Path

DIGITS = str.maketrans("౦౧౨౩౪౫౬౭౮౯", "0123456789")
DAYS = {
    "Monday": "సోమవారం", "Tuesday": "మంగళవారం", "Wednesday": "బుధవారం",
    "Thursday": "గురువారం", "Friday": "శుక్రవారం", "Saturday": "శనివారం", "Sunday": "ఆదివారం",
}
MONTHS = ("జనవరి", "ఫిబ్రవరి", "మార్చి", "ఏప్రిల్", "మే", "జూన్", "జూలై", "ఆగస్టు", "సెప్టెంబర్", "అక్టోబర్", "నవంబర్", "డిసెంబర్")
SMALL_NUMBERS = (
    "సున్నా", "ఒకటి", "రెండు", "మూడు", "నాలుగు", "ఐదు", "ఆరు", "ఏడు", "ఎనిమిది", "తొమ్మిది",
    "పది", "పదకొండు", "పన్నెండు", "పదమూడు", "పద్నాలుగు", "పదిహేను", "పదహారు", "పదిహేడు", "పద్దెనిమిది", "పందొమ్మిది",
)
TENS = ("", "", "ఇరవై", "ముప్పై", "నలభై", "యాభై", "అరవై", "డెబ్బై", "ఎనభై", "తొంభై")
HEX_LETTERS = dict(zip("ABCDEF", ("ఏ", "బీ", "సీ", "డీ", "ఈ", "ఎఫ్")))
CLOCK = re.compile(r"(ఉదయం|మధ్యాహ్నం|సాయంత్రం|రాత్రి) ([0-9]{1,2})(?::([0-9]{2}))?(కి|కు)?(?: (నుంచి|వరకు))?(?=[\s.,!?]|$)")
PHONE = re.compile(r"(?<![a-zA-Z0-9_.,])\+?[0-9]{2,15}(?:[ -][0-9]{2,})*(?![a-zA-Z0-9_]|[.,][0-9])")
SERVICES = {
    "General consultation": ("సాధారణ కన్సల్టేషన్", "సంప్రదింపు", "కన్సల్టేషన్", "కన్సల్టేషన్‌కు"),
    "Dental cleaning": ("పళ్లు శుభ్రం చేయడం", "దంతాల శుభ్రపరచడం", "దంతాల శుభ్రత", "దంతాల క్లీనింగ్", "పళ్ళు శుభ్రం", "పళ్లు శుభ్రం", "క్లీనింగ్"),
    "Dental checkup": ("దంత పరీక్ష", "దంతాల పరీక్ష", "పళ్ళ పరీక్ష", "చెకప్", "చెక్ అప్"),
}
FAQ = {
    "I'm VoiceDesk AI, the AI receptionist for BrightSmile Dental Clinic.": (
        ("మీరు ఎవరు", "నువ్వు ఎవరు", "మీరు బాట్", "మీరు ఏఐ"),
        "నేను వాయిస్‌డెస్క్ ఏఐ. బ్రైట్‌స్మైల్ దంత క్లినిక్‌కి ఏఐ రిసెప్షనిస్ట్‌ని.",
    ),
    "Please ask our clinic staff to verify your insurance coverage before your visit.": (
        ("బీమా", "ఇన్సూరెన్స్", "భీమా"),
        "మీ అపాయింట్‌మెంట్‌కి ముందు బీమా వర్తిస్తుందో లేదో క్లినిక్ సిబ్బందిని అడగండి.",
    ),
    "For your first visit, bring identification and any relevant dental records you already have.": (
        ("ఏం తీసుకురావాలి", "ఏమి తీసుకురావాలి", "మొదటి సందర్శన", "గుర్తింపు పత్రం"),
        "మొదటిసారి వచ్చేటప్పుడు గుర్తింపు పత్రం, మీ దగ్గర ఉన్న దంత చికిత్స రికార్డులు తీసుకురండి.",
    ),
}
PHRASES = {
    "emergency": ("అత్యవసరం", "ఎమర్జెన్సీ", "ఊపిరి ఆడటం లేదు", "ఊపిరి తీసుకోలేక", "రక్తస్రావం ఆగడం లేదు"),
    "medical": ("నొప్పి", "వాపు", "రక్తస్రావం", "ఇన్ఫెక్షన్", "మందు", "మందులు", "చికిత్స చేయాలా"),
    "escalation": ("సిబ్బంది", "మనిషితో", "ఎవరితోనైనా మాట్లాడాలి", "ఫోన్ నంబర్", "సంప్రదించాలి"),
    "appointment": ("అపాయింట్‌మెంట్", "అపాయింట్మెంట్", "అపాయింట్మెంటు", "అపాయింట్‌మెంటు", "బుక్", "బుకింగ్", "స్లాట్", "సమయం దొరుకుతుందా"),
    "hours": (*DAYS.values(), "తెరిచి", "తెరుస్తారు", "మూస్తారు", "ఓపెన్", "తెరిచే సమయం", "పని వేళలు", "పనివేళలు", "టైమింగ్స్", "వేళలు"),
    "services": ("సేవలు", "చార్జీలు", "ధర", "ధరలు", "ఖర్చు", "ఎంత అవుతుంది"),
    "follow_up": ("ఎంతసేపు పడుతుంది", "ఎంత సమయం పడుతుంది", "దానికి ఎంత", "ఎంత ఖర్చు అవుతుంది"),
    "greeting": ("నమస్కారం", "నమస్తే", "హలో", "హాయ్"),
}


def topic(text: str, key: str) -> bool:
    return any(phrase in text for phrase in PHRASES[key])


def has_telugu(text: str) -> bool:
    return any("\u0c00" <= letter <= "\u0c7f" for letter in text)


def clinic_name(name: str) -> str:
    return "బ్రైట్ స్మైల్ దంత క్లినిక్" if name == "BrightSmile Dental Clinic" else name


def service_title(name: str) -> str:
    labels = SERVICES.get(name)
    return labels[0] if labels else name


def clock_label(value: time) -> str:
    period = "ఉదయం" if value.hour < 12 else "మధ్యాహ్నం" if value.hour < 16 else "సాయంత్రం"
    if value.hour >= 20 or value.hour < 5:
        period = "రాత్రి"
    hour = str(value.hour % 12 or 12)
    minutes = f":{value.minute:02d}" if value.minute else ""
    return f"{period} {hour}{minutes}"


def number_words(value: int) -> str:
    if value < 20:
        return SMALL_NUMBERS[value]
    if value < 100:
        tens, units = divmod(value, 10)
        return f"{TENS[tens]} {SMALL_NUMBERS[units]}" if units else TENS[tens]
    if value < 1000:
        hundreds, rest = divmod(value, 100)
        if hundreds == 1:
            prefix = "నూట" if rest else "వంద"
        else:
            prefix = f"{number_words(hundreds)} {'వందల' if rest else 'వందలు'}"
        return f"{prefix} {number_words(rest)}" if rest else prefix
    if value < 100000:
        thousands, rest = divmod(value, 1000)
        prefix = "వెయ్యి" if thousands == 1 else f"{number_words(thousands)} {'వేల' if rest else 'వేలు'}"
        return f"{prefix} {number_words(rest)}" if rest else prefix
    divisor, singular, plural = (10000000, "కోటి", "కోట్లు") if value >= 10000000 else (100000, "లక్ష", "లక్షలు")
    groups, rest = divmod(value, divisor)
    prefix = singular if groups == 1 else f"{number_words(groups)} {plural}"
    return f"{prefix} {number_words(rest)}" if rest else prefix


def spoken_date(value: date) -> str:
    return f"{MONTHS[value.month - 1]} {number_words(value.day)}"


def load_pronunciations(directory: Path, business_name: str, spoken_name: str | None) -> dict[str, str]:
    pronunciations = {business_name: spoken_name} if spoken_name else {}
    path = directory / "pronunciations.te.json"
    if path.is_file():
        overrides = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(overrides, dict) or any(
            not isinstance(value, str) or not key.strip() or not has_telugu(value) for key, value in overrides.items()
        ):
            raise ValueError("pronunciations.te.json must map written terms to Telugu-script pronunciations.")
        pronunciations.update(overrides)
    return pronunciations


def for_speech(message: str, pronunciations: dict[str, str] | None = None) -> str:
    def reference(match: re.Match) -> str:
        letters = (SMALL_NUMBERS[int(char)] if char.isdigit() else HEX_LETTERS[char] for char in match[1])
        return "వీ డీ, " + ", ".join(letters)

    def clock(match: re.Match) -> str:
        period, hour, minute, at, range_word = match.groups()
        hour, minute = int(hour), int(minute or 0)
        if minute:
            ending = "నిమిషాలకు" if at else "నిమిషాల" if range_word else "నిమిషాలు"
            label = f"{period} {number_words(hour)} గంటల {number_words(minute)} {ending}"
        else:
            ending = " గంటలకు" if at else "" if range_word else " గంటలు"
            label = f"{period} {number_words(hour)}{ending}"
        return label + (f" {range_word}" if range_word else "")

    def quantity(match: re.Match) -> str:
        integral, _, fraction = match[1].replace(",", "").partition(".")
        words = number_words(int(integral))
        words = re.sub(r"(వంద|వే)లు$", r"\1ల", words)
        unit = match[2] if match.lastindex == 2 else "రూపాయలు"
        paise = f" {number_words(int(fraction.ljust(2, '0')))} పైసలు" if fraction and int(fraction) else ""
        return f"{words} {unit}{paise}"

    def calendar_date(match: re.Match) -> str:
        try:
            day = date.fromisoformat(match[0])
        except ValueError:
            return match[0]
        return f"{spoken_date(day)}, {number_words(day.year)}"

    def named_date(match: re.Match) -> str:
        month, day, year, suffix = match.groups()
        if not 1 <= int(day) <= 31:
            return match[0]
        prefix = f"{number_words(int(year))} " if year else ""
        return f"{prefix}{month} {number_words(int(day))} {'తేదీన' if suffix else 'తేదీ'}"

    def phone(match: re.Match) -> str:
        value = match[0]
        digits = re.sub(r"[^0-9]", "", value)
        if not 10 <= len(digits) <= 15:
            return value
        groups = re.findall(r"[0-9]+", value)
        if len(groups) == 1:
            groups = [digits[:-6], digits[-6:-3], digits[-3:]]
        spoken = ", ".join(" ".join(SMALL_NUMBERS[int(digit)] for digit in group) for group in groups)
        return ("ప్లస్ " if value.startswith("+") else "") + spoken

    if pronunciations:
        words = {key.casefold(): value for key, value in pronunciations.items()}
        terms = "|".join(re.escape(key) for key in sorted(words, key=len, reverse=True))
        message = re.sub(r"(?<![a-z0-9])(?:" + terms + r")(?![a-z0-9])",
                         lambda match: words[match[0].casefold()], message, flags=re.I)

    message = message.translate(DIGITS)
    message = re.sub(r"\bVD-([0-9A-F]{12})\b", reference, message)
    message = re.sub(r"(?<![0-9])[0-9]{4}-[0-9]{2}-[0-9]{2}(?![0-9])", calendar_date, message)
    message = re.sub(r"(" + "|".join(MONTHS) + r") ([0-9]{1,2})(?:,? ([0-9]{4}))?(న)?(?![0-9])", named_date, message)
    message = CLOCK.sub(clock, message)
    message = re.sub(r"₹\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)(?![0-9]|[.,][0-9])", quantity, message)
    message = re.sub(r"(?<![\d,.])([0-9][0-9,]*(?:\.[0-9]{1,2})?) (రూపాయలు|నిమిషాలు)", quantity, message)
    return PHONE.sub(phone, message)
