"""Turns one spoken sentence into form values, on this machine, with no AI model.

Numbers are read with their units (14 lakh, 14 లక్షల, 14 லட்சம், 14 लाख), then matched to a field by the nearest
keyword. A number with no keyword goes to the question that was just asked. Everything found is a guess until the
officer confirms it."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

from saarathi._detect import normalize
from saarathi.english import to_english
from saarathi.loans import FIELDS, LOANS, VEHICLES, Loan

L = r"\wऀ-ൿ"  # letters plus the vowel signs that \w leaves out

_UNITS = {
    1e7: r"crores?|కోట్ల|కోటి|கோடி|करोड़|करोड़|koti|kodi|karod",
    1e5: r"laksh|latch|lakhs?|lacs?|లక్షల|లక్ష|லட்ச|லாக்|லேக்|లాక్|लाख|लाग(?!त)",
    1e3: r"thousand|velu|vela|veyyi|aayiram|ayiram|hazaar|hazar|hajar|థౌజ|తౌస|தௌச|தவுச|थाउज|थाउस|వేల|వెయ్యి|ஆயிர|हज़ार|हज़ार|हजार",
    "year": r"years?|yrs?|samvatsar|varush|varud|aandu|andu|saal|సంవత్సర|ఏళ్ల|ఏళ్ళ|ఏళ్|ஆண்டு|வருட|வருஷ|साल|वर्ष",
    "acre": r"acres?|ekaraa?l?u?|ekaram|yekar|aekar|ఎకరా|ఎకర|ஏக்கர்|एकड़|एकड़",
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
    "joint_income": r"(?:co.?applicant|wife|husband|bhaarya|manaivi|patni|భార్య|భర్త|மனைவி|கணவ|पत्नी|पति)[^\d]{0,40}",
    "work_cost": r"(?:the )?(?:building )?work will cost|cost of (?:the )?(?:work|building)|estimate|kharchu|selavu|kharch|ఖర్చు|செலவு|खर्च|लागत",
    "old_balance": r"balance|outstanding|baaki|paakki|bakaya|బాకీ|மீதி|பாக்கி|बाकी|बकाया",
    "existing_emi": r"\bemis?\b|instal?ments?|kisti|kist\b|ఈఎంఐ|ఇఎంఐ|కిస్తీ|வாயிதா|தவணை|இஎம்ஐ|ईएमआई|किस्त",
    "asset_value": r"price|ప్రైస్|பிரைஸ்|ப்ரைஸ்|प्राइस|cost|worth|value|dhara\b|vilai|keemat|kimat|daam\b|ధర|విలువ|ఖరీదు|விலை|மதிப்பு|कीमत|क़ीमत|दाम",
    "loan_amount": r"\bloan\b|\bappu\b|kadan\b|karz|లోన్|లోం|అప్పు|రుణ|கடன்|லோன்|लोन|कर्ज|ऋण",
    "monthly_income": r"income|salary|ఇన్కమ|ఇంకమ|ఇంకం|శాలరీ|సాలరీ|జీతం|இன்கம்|இங்கம்|சாலரி|इनकम|इंकम|सैलरी|वेतन|earn|profit|labham|laabam|munafa|లాభ|லாப|लाभ|मुनाफ|aadaya|adaya|sampad|varumana|sambala|kamai|kamaata|ఆదాయ|సంపాద|வருமான|சம்பாதி|कमाई|कमाता|कमाती|आमदनी",
    "experience_years": r"experience|in this business|anubha|anubava|అనుభవ|అనుభవం|அனுபவ|अनुभव",
    "tenure_months": r"repay|tenure|pay back|kadatha|kadtha|kattuv|chuka|కడతా|తిరిగి|కట్టే|கட்டுவே|திருப்பி|चुका|अवधि",
    "yearly_sales": r"\bsales\b|turnover|vikray|ammakaa?l|virpanai|vitpanai|bikri|టర్నోవర్|అమ్మక|விற்பனை|டர்ன்|बिक्री|टर्नओवर",
    "age_years": r"\bage\b|years old|vayas|vayadh?u|umar|umr\b|వయస|வயது|उम्र|आयु",
    "land_acres": r"\bland\b|\bacres?|polam|nilam|zameen|పొలం|భూమి|நிலம்|ज़मीन|ज़मीन|जमीन|खेत",
    "vehicle_year": r"model|మోడల్|மாடல்|मॉडल",
}
_NONE = r"\bno\b|\bnone\b|\bnothing\b|\bledu\b|\billai\b|\bnahi\b|\bnahin\b|లేదు|లేవు|இல்லை|नहीं|कोई नहीं"
_W = rf"(?<![{L}])(?:%s)(?![{L}])"  # a whole word, for short words that also sit inside others
_CHOICE = {field: {option: re.compile(normalize(rx), re.I) for option, rx in options.items()} for field, options in {
    "vehicle": {  # the first match wins, so longer names come first
        "Tipper": r"tipper|టిప్పర్|டிப்பர்|टिपर", "Mini truck": r"mini truck|మినీ ట్రక్|மினி டிரக்|मिनी ट्रक", "Truck": r"truck|lorry|లారీ|ట్రక్|லாரி|டிரக்|ट्रक|लॉरी",
        "Van": _W % "van|వ్యాన్|வேன்|वैन", "Bus": _W % "bus|బస్సు?|பஸ்|பேருந்து|बस",
        "Hatchback": r"hatch\s?back|హ్యాచ్|హాచ్|ஹேட்ச்|हैचबैक", "Sedan": r"sedan|సెడాన్|செடான்|सेडान", "SUV": r"\bsuv\b|ఎస్\s?యూవీ|எஸ்\s?யூவி|एसयूवी", "MPV": r"\bm[pu]v\b|ఎంపీవీ|எம்பிவி|एमपीवी",
        "Harvester": r"harvester|హార్వెస్టర్|ஹார்வெஸ்டர்|அறுவடை|हार्वेस्टर", "Power tiller": r"power tiller|పవర్ టిల్లర్|பவர் டில்லர்|पावर टिलर", "Tractor": r"tractor|ట్రాక్టర్|டிராக்டர்|ट्रैक्टर",
        "Backhoe loader": r"back\s?hoe|\bjcb\b|జేసీబీ|ஜேசிபி|जेसीबी", "Excavator": r"excavator|ఎక్స్\s?కవేటర్|எக்ஸ்கவேட்டர்|एक्सकेवेटर|एक्सकैवेटर", "Crane": r"\bcranes?\b|క్రేన్|கிரேன்|क्रेन",
        "Road roller": r"\broller|రోలర్|ரோலர்|रोलर", "Concrete mixer": r"mixer|మిక్సర్|மிக்சர்|मिक्सर"},
    "condition": {"Used": r"\bused\b|second.?hand|(?<!years )\bold\b|paa?tha|pazhaya|palaya|purana|purani|పాత|செகண்ட்|பழைய|पुरान|सेकंड", "New": r"\bnew\b|kotha\b|puthu|pudhu|puthiya|pudhiya|\bnay[aei]\b|కొత్త|புதிய|புது|नया|नई|नए"},
    "home_use": {"Build a home": r"construct|\bbuild\b|kattukova|kattanum|banwa|కట్టుకో|నిర్మి|கட்ட வேண்டும்|கட்டணும்|बनवा", "Buy a resale home": r"resale|second.?hand|(?<!years )\bold\b|paa?tha|pazhaya|purana|పాత|பழைய|पुरान",
        "Buy a new home": r"\bnew\b|kotha\b|puthiya|\bnay[aei]\b|కొత్త|புதிய|புது|नया|नई"},
    "property_kind": {"Flat": r"\bflat\b|apartment|ఫ్లాట్|అపార్ట్|பிளாட்|ஃப்ளாட்|அபார்ட்|फ्लैट|फ़्लैट|अपार्टमेंट", "Plot and building": r"\bplot\b|sthalam|\bmanai\b|స్థలం|మనை|மனை|प्लॉट",
        "Factory": r"factory|ఫ్యాక్టరీ|தொழிற்சாலை|फैक्ट्री|फ़ैक्टरी|कारखान", "Office": r"\boffice\b|ఆఫీస్|ఆఫీసు|அலுவலக|ஆபீஸ்|ऑफिस|दफ़्तर|दफ्तर", "Shop": r"\bshop\b|dukaa?n|\bkadai\b|దుకాణ|షాపు?|கடை|दुकान",
        "House": r"\bhouse\b|\bhome\b(?! loan)|\billu\b|\bveedu\b|\bghar\b|makaan|ఇల్లు|ఇంటి|வீடு|வீட்டை|வீட்டில்|घर|मकान"},
    "business_kind": {"Manufacturing": r"manufactur|factory|తయారీ|ఫ్యాక్టరీ|உற்பத்தி|தொழிற்சாலை|बनाने|कारखान|फैक्ट्री|निर्माण", "Transport": r"transport|రవాణా|ట్రాన్స్|போக்குவரத்து|டிரான்ஸ்|ट्रांसपोर्ट|परिवहन",
        "Shop or trading": r"\bshop\b|\bstore\b|trad(?:e|ing)|kirana|dukaa?n|\bkadai\b|దుకాణ|షాపు?|కిరాణా|கடை|வணிக|दुकान|किराना|व्यापारी", "Services": r"services?\b|repair|salon|hotel|సేవ|సర్వీస్|சேவை|சர்வீஸ்|सेवा|सर्विस"},
    "purpose": {"Education": r"education|college|studies|school|చదువు|కాలేజ్|படிப்பு|கல்லூரி|पढ़ाई|पढ़ाई|कॉलेज", "Medical": r"medical|hospital|treatment|surgery|వైద్య|ఆసుపత్రి|மருத்துவ|इलाज|अस्पताल",
        "Marriage": r"marriage|wedding|పెళ్లి|పెళ్ళి|திருமண|கல்யாண|शादी", "Business": r"business|వ్యాపార|வியாபார|தொழில்|व्यापार|बिज़नेस|बिजनेस|कारोबार|धंध"},
    "work": {"Self-employed": r"self.?employed|own business|\bbusiness\b|farmer|స్వంత|సొంత|వ్యాపార|రైతు|சொந்த|வியாபார|விவசாய|அப்னா|अपना|व्यापार|बिज़नेस|किसान", "Salaried": r"salar|\bjob\b|employee|ఉద్యోగ|జీత|சம்பள|வேலை|नौकरी|वेतन|तनख्वाह"},
    "owns_home": {"No": rf"{_NONE}|வேண்டாம்|వద్దు|\bnot?\b", "Yes": r"\byes\b|\bown\b|avunu|\baam\b|\bhaan?\b|అవును|ఉంది|ஆமாம்|ஆம்|இருக்கிறது|हाँ|हां|जी"},
}.items()}
_NAME = [r"(?:my name is|name is|i am|naa? peru|en peyar|en per|mera naam)\s+(.+)", r"(?:నా\s+పేరు)\s+(.+)", r"(?:என்\s+பெயர்)\s+(.+)", r"(?:मेरा\s+नाम)\s+(.+)"]
_NAME_END = r"[,.;!?।\n]|\s(?=\d)|\s(?:నాకు|నాకి|నేను|మా|எனக்கு|நான்|मुझे|मुझी|मुझको|मैं|naaku|naku|nenu|enakku|mujhe)(?=\s|$)|\s(?:and|i want|i need|hai|है|और|మరియు|மற்றும்)(?=\s|$|[,.;])"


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
    unit: str  # "", money, year, month, acre
    start: int
    end: int


_ONES = "|".join(sorted((re.escape(w) for w, v in WORD_VALUE.items() if 0 < v < 10), key=len, reverse=True))
_PAIR = re.compile(rf"(?<![{L}])({'|'.join(sorted((re.escape(w) for w, v in WORD_VALUE.items() if v >= 20 and v % 10 == 0), key=len, reverse=True))})[\s-]+({_ONES})(?![{L}])", re.I)
_JOINED = re.compile(rf"(?<![{L}])({'|'.join(sorted((re.escape(w) for w in WORD_VALUE if not w.isascii()), key=len, reverse=True))})(?=(?:{'|'.join(_UNITS[u] for u in (1e7, 1e5, 1e3))}))", re.I)


def _digits(text: str) -> str:
    text = _PAIR.sub(lambda m: str(WORD_VALUE[m.group(1).lower()] + WORD_VALUE[m.group(2).lower()]), text)  # "twenty five"
    text = _JOINED.sub(lambda m: f"{WORD_VALUE[m.group(1)]} ", text)  # "பத்துலட்சம்", written as one word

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


def _fits(key: str, n: Num, loan: Loan) -> object | None:
    _, kind, low, high = loan.spec(key)
    v = n.value
    if kind == "year":
        return int(v) if not n.unit and v.is_integer() and 1995 <= v <= time.localtime().tm_year + 1 else None
    if kind == "months":
        v = v * 12 if n.unit == "year" else v if n.unit == "month" else -1
    elif kind == "paid":
        v = v * 12 if n.unit == "year" else v if n.unit in ("month", "") else -1
    elif kind in ("years", "age"):
        if n.unit not in ("year", ""):
            return None
    elif kind == "acres":
        if n.unit not in ("acre", ""):
            return None
    elif kind != "money" or n.unit in ("year", "month", "acre"):
        return None
    if not low <= v <= high:
        return None
    return int(v) if float(v).is_integer() else round(v, 1)


def _clauses(text: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<!\d),|,(?!\d)|[.;!?।\n]+(?!\d)", text) if c.strip()]


def _choices(text: str, loan: Loan, asked: str | None, known: set) -> list[tuple[str, str]]:
    """Choices named in the sentence. One already on the form is not replaced: "my other house" must not turn a flat into a house."""
    out = []
    for key in loan.fields:
        options = loan.options(key)
        if not options or key in known or (key == "owns_home") != (asked == "owns_home"):  # yes or no means something only as an answer
            continue
        if key == "work" and asked != "work" and not re.search(r"salar|self.?employ|\bjob\b|ఉద్యోగ|சம்பள|नौकरी", text, re.I):  # "to grow my business" is not about work
            continue
        hit = next((o for o, rx in _CHOICE[key].items() if o in options and rx.search(text)), None)
        if hit:
            out.append((key, hit))
    return out


def extract(text: str, asked: str | None = None, loan: Loan = LOANS["cv"], known: set | frozenset = frozenset()) -> list[Found]:
    text = _digits(normalize(text).strip())
    found: dict[str, Found] = {}

    def add(key: str, value, conf: float, snippet: str) -> None:
        raw = str(value or "") if key == "applicant_name" else ""
        value = to_english(value) if raw else value
        if value not in (None, "") and (key not in found or conf > found[key].confidence):
            found[key] = Found(key, value, conf, snippet[:120], raw)

    for rx in _NAME:
        m = re.search(rx, text, re.I)
        if m and not re.match(r"\s*(?:\d|an?\b|the\b|in\b|not\b|salar|self)", m.group(1), re.I):  # "I am 35", "I am a farmer"
            add("applicant_name", " ".join(re.split(_NAME_END, m.group(1), maxsplit=1, flags=re.I)[0].split()[:4]), 0.9, text)
            break
    else:
        if asked == "applicant_name" and 1 <= len(text.split()) <= 4 and not re.search(r"\d|[?]", text):
            add("applicant_name", text.strip(" .,।"), 0.6, text)
    for key, option in _choices(text, loan, asked, set(known)):
        add(key, option, 0.9, text)

    for clause in _clauses(text):
        spots = [(key, m.start(), m.end()) for key, rx in _KEYS.items() if key in loan.fields for m in re.finditer(rx, clause, re.I)]
        spots = [x for x in spots if not any(y is not x and y[1] <= x[1] and x[2] <= y[2] and y[2] - y[1] > x[2] - x[1] for y in spots)]  # "my wife earns" is about the wife
        nums = numbers(clause)
        for n in nums:
            options = []
            for key, s, e in spots:
                value = _fits(key, n, loan)
                if value is not None:
                    options.append((max(s - n.end, n.start - e, 0), key, value))
            if options:
                _, key, value = min(options)
                add(key, value, 0.9, clause)
            elif asked in loan.fields and not spots:
                add(asked, _fits(asked, n, loan), 0.7, clause)
        if not nums and re.search(_NONE, clause, re.I) and (asked == "existing_emi" or any(k == "existing_emi" for k, _, _ in spots)):
            add("existing_emi", 0, 0.8, clause)
        elif not nums and asked == "joint_income" and re.search(_NONE, clause, re.I):
            add("joint_income", 0, 0.8, clause)
    return list(found.values())


def clean(key: str, value, loan: Loan = LOANS["cv"]) -> object:
    """Checks a value typed by the officer. Raises ValueError with a sentence to show."""
    label, kind, low, high = loan.spec(key)
    if kind == "text":
        value = to_english(value)[:80]
        if len(value) < 2:
            raise ValueError(f"Enter the {label.lower()}.")
        return value
    if kind == "choice":
        if value not in loan.options(key):
            raise ValueError(f"{label}: choose one from the list.")
        return value
    try:
        v = float(str(value).replace(",", "").replace("₹", "").strip())
    except ValueError:
        raise ValueError(f"{label} must be a number.") from None
    high = time.localtime().tm_year + 1 if kind == "year" else high
    if not low <= v <= high:
        raise ValueError(f"{label} must be between {low} and {high}." if kind == "year" else f"{label} must be between {low:,} and {high:,}.")
    return int(v) if v.is_integer() else round(v, 1)
