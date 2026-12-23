"""Turns one spoken sentence into form values, on this machine, with no AI model.

Numbers are read with their units (14 lakh, 14 లక్షల, 14 லட்சம், 14 लाख), then matched to a field by the nearest
keyword. A number with no keyword goes to the question that was just asked. Everything found is a guess until the
officer confirms it."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

from kural._detect import normalize
from kural.english import to_english

L = r"\wऀ-ൿ"  # letters plus the vowel signs that \w leaves out

FIELDS = {  # key: (label, kind, low, high)
    "applicant_name": ("Customer name", "text", 0, 0),
    "vehicle": ("Vehicle", "vehicle", 0, 0),
    "vehicle_year": ("Model year", "year", 1995, 2100),
    "asset_value": ("Vehicle price", "money", 50_000, 50_000_000),
    "loan_amount": ("Loan needed", "money", 50_000, 50_000_000),
    "tenure_months": ("Repay over (months)", "months", 6, 120),
    "monthly_income": ("Monthly income", "money", 5_000, 10_000_000),
    "existing_emi": ("EMIs paid now", "money", 0, 5_000_000),
    "experience_years": ("Years in business", "years", 0, 60),
}
REQUIRED = list(FIELDS)
VEHICLES = {"Tipper": "HCV", "Truck": "HCV", "Mini truck": "SCV", "Van": "LCV", "Bus": "Bus"}

_UNITS = {
    1e7: r"crores?|కోట్ల|కోటి|கோடி|करोड़|करोड़|koti|kodi|karod",
    1e5: r"laksh|latch|lakhs?|lacs?|లక్షల|లక్ష|லட்ச|लाख",
    1e3: r"thousand|velu|vela|veyyi|aayiram|ayiram|hazaar|hazar|hajar|వేల|వెయ్యి|ஆயிர|हज़ार|हज़ार|हजार",
    "year": r"years?|yrs?|samvatsar|varush|varud|aandu|andu|saal|సంవత్సర|ఏళ్ల|ఏళ్ళ|ఏళ్|ஆண்டு|வருட|வருஷ|साल|वर्ष",
    "month": r"months?|nela|maasa|masam|maadham|mahin|నెల|மாத|महीन|माह",
}
_NUM_WORDS = {
    "en": "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty",
    "te": "సున్నా ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది పదకొండు పన్నెండు పదమూడు పద్నాలుగు పదిహేను పదహారు పదిహేడు పద్దెనిమిది పంతొమ్మిది ఇరవై",
    "ta": "பூஜ்யம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது பத்து பதினொன்று பன்னிரண்டு பதிமூன்று பதினான்கு பதினைந்து பதினாறு பதினேழு பதினெட்டு பத்தொன்பது இருபது",
    "hi": "शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस",
}
WORD_VALUE = {w: i for words in _NUM_WORDS.values() for i, w in enumerate(words.split())}
WORD_VALUE.update({"ఒక": 1, "ஒரு": 1, "पांच": 5, "छः": 6})
_TENS = {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "ముప్పై": 30, "నలభై": 40, "యాభై": 50, "அறுபது": 60, "ముప్ఫై": 30,
         "முப்பது": 30, "நாற்பது": 40, "ஐம்பது": 50, "तीस": 30, "चालीस": 40, "पचास": 50, "साठ": 60, "అరవై": 60}
WORD_VALUE.update(_TENS)
WORD_VALUE.update({w: v for v, ws in {1: "okati ondru ek", 2: "rendu irandu", 3: "moodu mudu moondru moonu teen", 4: "nalugu naalugu naangu naalu chaar char", 5: "aidu ainthu anju paanch panch",
                                          6: "aaru chhe", 7: "yedu edu ezhu saat", 8: "enimidi ettu aath", 9: "tommidi thommidi onbathu onbadhu nau", 10: "padi pathu patthu das"}.items() for w in ws.split()})  # typed in English letters

_KEYS = {
    "existing_emi": r"\bemis?\b|instal?ments?|kisti|kist\b|ఈఎంఐ|ఇఎంఐ|కిస్తీ|வாயிதா|தவணை|இஎம்ஐ|ईएमआई|किस्त",
    "asset_value": r"price|cost|worth|value|dhara\b|vilai|keemat|kimat|daam\b|ధర|విలువ|ఖరీదు|விலை|மதிப்பு|कीमत|क़ीमत|दाम",
    "loan_amount": r"\bloan\b|\bappu\b|kadan\b|karz|లోన్|అప్పు|రుణ|கடன்|லோன்|लोन|कर्ज|ऋण",
    "monthly_income": r"income|earn|aadaya|adaya|sampad|varumana|sambala|kamai|kamaata|ఆదాయ|సంపాద|வருமான|சம்பாதி|कमाई|कमाता|कमाती|आमदनी",
    "experience_years": r"experience|in this business|anubha|anubava|అనుభవ|అనుభవం|அனுபவ|अनुभव",
    "tenure_months": r"repay|tenure|pay back|kadatha|kadtha|kattuv|chuka|కడతా|తిరిగి|కట్టే|கட்டுவே|திருப்பி|चुका|अवधि",
    "vehicle_year": r"model|మోడల్|மாடல்|मॉडल",
}
_NONE = r"\bno\b|\bnone\b|\bnothing\b|\bledu\b|\billai\b|\bnahi\b|\bnahin\b|లేదు|లేవు|இல்லை|नहीं|कोई नहीं"
_VEHICLE = {"Tipper": r"tipper|టిప్పర్|டிப்பர்|टिपर", "Mini truck": r"mini truck|మినీ ట్రక్|மினி டிரக்|मिनी ट्रक", "Truck": r"truck|lorry|లారీ|ట్రక్|லாரி|டிரக்|ट्रक|लॉरी",
            "Van": rf"(?<![{L}])(?:van|వ్యాన్|வேன்|वैन)(?![{L}])", "Bus": rf"(?<![{L}])(?:bus|బస్సు?|பஸ்|பேருந்து|बस)(?![{L}])"}
_NAME = [r"(?:my name is|name is|i am|naa? peru|en peyar|en per|mera naam)\s+(.+)", r"(?:నా\s+పేరు)\s+(.+)", r"(?:என்\s+பெயர்)\s+(.+)", r"(?:मेरा\s+नाम)\s+(.+)"]
_NAME_END = r"[,.;!?।\n]|\s(?:and|i want|i need|hai|है|और|మరియు|மற்றும்)(?=\s|$|[,.;])"


@dataclass
class Found:
    key: str
    value: object
    confidence: float
    snippet: str
    raw: str = ""  # the name as it was said, kept only so it can be hidden from AI models


@dataclass
class Num:
    value: float
    unit: str  # "", money, year, month
    start: int
    end: int


def _digits(text: str) -> str:
    def sub(m: re.Match) -> str:
        w = m.group(0)
        return str(WORD_VALUE[w.lower()]) if w.lower() in WORD_VALUE else w
    return re.sub(rf"[{L}]+", sub, text)


def numbers(text: str) -> list[Num]:
    raw: list[Num] = []
    for m in re.finditer(r"(?<![\w.])\d[\d,]*(?:\.\d+)?", text):
        value, unit, end = float(m.group(0).replace(",", "")), "", m.end()
        for scale, stem in _UNITS.items():
            u = re.match(rf"\s*(?:{stem})[{L}]*", text[end:], re.I)
            if u:
                end += u.end()
                if isinstance(scale, str):
                    unit = scale if value <= 360 else ""
                else:
                    value, unit = value * scale, "money"
                break
        raw.append(Num(value, unit, m.start(), end))
    out: list[Num] = []
    for n in raw:  # "18 lakh 50 thousand" is one amount
        p = out[-1] if out else None
        if p and p.unit == n.unit == "money" and n.value < p.value and re.fullmatch(r"\s*(?:and)?\s*", text[p.end:n.start]):
            p.value, p.end = p.value + n.value, n.end
        else:
            out.append(n)
    return out


def _fits(key: str, n: Num) -> object | None:
    _, kind, low, high = FIELDS[key]
    v = n.value
    if kind == "year":
        return int(v) if not n.unit and v.is_integer() and 1995 <= v <= time.localtime().tm_year + 1 else None
    if kind == "months":
        v = v * 12 if n.unit == "year" else v if n.unit == "month" else -1
    elif kind == "years":
        if n.unit not in ("year", ""):
            return None
    elif n.unit in ("year", "month"):
        return None
    if not low <= v <= high:
        return None
    return int(v) if float(v).is_integer() else round(v, 1)


def _clauses(text: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<!\d),|,(?!\d)|[.;!?।\n]+(?!\d)", text) if c.strip()]


def extract(text: str, asked: str | None = None) -> list[Found]:
    text = _digits(normalize(text).strip())
    found: dict[str, Found] = {}

    def add(key: str, value, conf: float, snippet: str) -> None:
        raw = str(value or "") if key == "applicant_name" else ""
        value = to_english(value) if raw else value
        if value not in (None, "") and (key not in found or conf > found[key].confidence):
            found[key] = Found(key, value, conf, snippet[:120], raw)

    for rx in _NAME:
        m = re.search(rx, text, re.I)
        if m:
            add("applicant_name", " ".join(re.split(_NAME_END, m.group(1), maxsplit=1, flags=re.I)[0].split()[:4]), 0.9, text)
            break
    else:
        if asked == "applicant_name" and 1 <= len(text.split()) <= 4 and not re.search(r"\d|[?]", text):
            add("applicant_name", text.strip(" .,।"), 0.6, text)
    for label, rx in _VEHICLE.items():
        if re.search(rx, text, re.I):
            add("vehicle", label, 0.9, text)
            break

    for clause in _clauses(text):
        spots = [(key, m.start(), m.end()) for key, rx in _KEYS.items() for m in re.finditer(rx, clause, re.I)]
        nums = numbers(clause)
        for n in nums:
            options = []
            for key, s, e in spots:
                value = _fits(key, n)
                if value is not None:
                    options.append((max(s - n.end, n.start - e, 0), key, value))
            if options:
                _, key, value = min(options)
                add(key, value, 0.9, clause)
            elif asked in FIELDS and not spots:
                add(asked, _fits(asked, n), 0.7, clause)
        if not nums and re.search(_NONE, clause, re.I) and (asked == "existing_emi" or any(k == "existing_emi" for k, _, _ in spots)):
            add("existing_emi", 0, 0.8, clause)
    return list(found.values())


def clean(key: str, value) -> object:
    """Checks a value typed by the officer. Raises ValueError with a sentence to show."""
    label, kind, low, high = FIELDS[key]
    if kind == "text":
        value = to_english(value)[:80]
        if len(value) < 2:
            raise ValueError(f"Enter the {label.lower()}.")
        return value
    if kind == "vehicle":
        if value not in VEHICLES:
            raise ValueError("Choose a vehicle from the list.")
        return value
    try:
        v = float(str(value).replace(",", "").replace("₹", "").strip())
    except ValueError:
        raise ValueError(f"{label} must be a number.") from None
    high = time.localtime().tm_year + 1 if kind == "year" else high
    if not low <= v <= high:
        raise ValueError(f"{label} must be between {low:,} and {high:,}.")
    return int(v) if v.is_integer() else round(v, 1)
