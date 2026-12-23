"""Copied from Venus (redact/detect.py), which builds on Freefall (MIT). Apple-only name detection removed.


Everything works on normalised text (see `normalize`): format characters
such as zero-width spaces are removed, NFKC folds full-width forms, and
digits from any script (Telugu ౦-౯, Devanagari ०-९, ...) become ASCII. The
gateway sends the normalised text, so a secret cannot hide behind them.

Each Finding has a `group`:
  secret  never restored, never sent (keys, passwords, cards, IDs, OTPs)
  pii     replaced by a placeholder and restored locally before acting
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Finding:
    start: int
    end: int
    kind: str  # e.g. github_token, email, person
    group: str  # secret | pii
    label: str  # placeholder stem: SECRET, CARD, ID, EMAIL, PERSON ...
    priority: int = 50


def normalize(text: str) -> str:
    out = []
    for ch in unicodedata.normalize("NFKC", text or ""):
        cat = unicodedata.category(ch)
        if cat == "Cf":  # zero-width space/joiner, bidi marks, soft hyphen
            continue
        if cat == "Nd" and not ("0" <= ch <= "9"):
            try:
                out.append(str(unicodedata.digit(ch)))
                continue
            except ValueError:
                pass
        out.append(ch)
    return "".join(out)


def luhn_ok(digits: str) -> bool:
    ds = [int(c) for c in digits if c.isdigit()]
    if not 13 <= len(ds) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(ds)):
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


_VD = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_VP = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def verhoeff_ok(digits: str) -> bool:
    ds = [int(c) for c in digits if c.isdigit()]
    if not ds:
        return False
    c = 0
    for i, d in enumerate(reversed(ds)):
        c = _VD[c][_VP[i % 8][d]]
    return c == 0


def entropy(s: str) -> float:
    if not s:
        return 0.0
    counts: dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in counts.values())


_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DATE = (r"\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH + r"\.?,?\s+\d{2,4}"
         r"|" + _MONTH + r"\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{2,4}"
         r"|\d{4}[/\-.]\d{1,2}[/\-.]\d{1,2}"
         r"|\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}")

# UPI handles (bank and app suffixes). Any other "name@word" counts as UPI when a payment word is near.
_UPI_PSPS = [
    r"ok(?:icici|axis|sbi|hdfcbank)", "ybl", "ibl", "axl", "paytm", "pthdfc", "ptyes", "ptsbi", "ptaxis", "upi", "apl", "yapl",
    "fbl", "icici", "sbi", "hdfcbank", "axisbank", "axisb", "kotak", "kmbl", "yesbank", "yesbankltd", "ikwik", "freecharge",
    "jupiteraxis", "slice", "naviaxis", "waicici", "wahdfcbank", "waaxis", "wasbi", "airtel", "airtelpaymentsbank", "jio",
    "idfcbank", "idfcfirst", "idfc", "pnb", "fam", "barodampay", "unionbank", "unionbankofindia", "uboi", "dbs", "federal",
    "aubank", "rbl", "indus", "citi", "citigold", "hsbc", "scb", "sc", "boi", "cnrb", "mahb", "cboi", "centralbank", "iob",
    "indianbank", "idbi", "uco", "kbl", "kvb", "tjsb", "equitas", "ujjivan", "ippb", "postbank", "abfspay", "pingpay",
    "timecosmos", "superyes", "tapicici", "okbizaxis", "ezeepay", "dlb", "csbpay", "rajgovhdfcbank", "mobikwik", "ikwik",
    "amazonpay", "apay", "gpay", "phonepe", "bhim", "cred", "credpay", "fifederal", "jupiter", "niyoicici", "naviupi",
]
_UPI_GENERIC = re.compile(r"(?<![\w.\-@])([\w.\-]{2,})@([A-Za-z]{2,15})(?![\w\-@]|\.[A-Za-z0-9])")
_PAY_WORDS = re.compile(r"(?i)\b(?:pay|paid|paying|payment|upi|vpa|gpay|google\s*pay|phone\s*pe|phonepe|paytm|bhim|"
                        r"send|sent|transfer|transferred|rupees?|rs\.?|inr|collect|request\s+money|money)\b|₹")


def _upi_findings(text: str) -> list["Finding"]:
    out = []
    for m in _UPI_GENERIC.finditer(text):
        lo, hi = max(0, m.start() - 60), min(len(text), m.end() + 60)
        if _PAY_WORDS.search(text[lo:hi]):
            out.append(Finding(m.start(), m.end(), "upi", "pii", "UPI", 70))
    return out


# ---- digits said as words ("nine eight four eight ...") --------------------
_DIGIT_WORDS = {"zero": "0", "oh": "0", "o": "0", "nil": "0", "one": "1", "two": "2", "three": "3", "four": "4",
                "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
_REPEAT = {"double": 2, "triple": 3}
_SPOKEN_RUN = re.compile(r"(?i)\b(?:(?:zero|oh|nil|one|two|three|four|five|six|seven|eight|nine|double|triple|\d)"
                         r"(?:[\s,\-]+|$|(?=\W)))+")


def _spoken_map(text: str) -> tuple[str, list[int], list[int]]:
    """Rewrite runs of four or more spoken digits as digits. Returns the new
    text and, for every character of it, its start and end in `text`."""
    out: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    last = 0

    def keep(a: int, b: int) -> None:
        for i in range(a, b):
            out.append(text[i])
            starts.append(i)
            ends.append(i + 1)

    for m in _SPOKEN_RUN.finditer(text):
        words = list(re.finditer(r"[A-Za-z]+|\d", m.group(0)))
        digits: list[tuple[str, int, int]] = []
        pending = 1
        ok = True
        for w in words:
            low = w.group(0).lower()
            ws, we = m.start() + w.start(), m.start() + w.end()
            if low in _REPEAT:
                pending = _REPEAT[low]
                continue
            d = _DIGIT_WORDS.get(low, low if low.isdigit() else None)
            if d is None:
                ok = False
                break
            digits += [(d, ws, we)] * pending
            pending = 1
        spoken = sum(1 for w in words if not w.group(0).isdigit())
        if not ok or len(digits) < 4 or spoken < 2:
            continue
        first, lastw = m.start() + words[0].start(), m.start() + words[-1].end()
        keep(last, first)
        for d, ws, we in digits:
            out.append(d)
            starts.append(ws)
            ends.append(we)
        last = lastw
    keep(last, len(text))
    return "".join(out), starts, ends


def spoken_to_digits(text: str) -> tuple[str, list[int]]:
    """`text` with spoken digit runs written as digits, and the start in `text` of each character."""
    conv, starts, _ends = _spoken_map(text)
    return conv, starts


# ---- passwords said the way people say them --------------------------------
_PW_KW = re.compile(r"(?i)\b(?:wi-?fi\s+(?:key|pass(?:word|code)?)|login\s+password|pass\s*word|passwd|pwd|passcode|"
                    r"passphrase|pass|m?pin|upi\s+pin|atm\s+pin)\b(?!\s*code\b)")
_PW_SEPS = {"is", "was", "=", ":", "it's", "its", "it’s", "-", "are", "be"}
# Grammar words: never a password, and a passphrase stops at them.
_PW_FUNC = {"and", "but", "or", "then", "so", "please", "also", "because", "to", "for", "with", "in", "on", "at", "my",
            "the", "a", "an", "is", "was", "it", "thanks", "thank", "ok", "okay", "now", "if", "when", "that", "this",
            "not", "your", "his", "her", "our", "their", "of", "by", "from", "as", "you", "me", "we", "i", "he", "she",
            "they", "can", "will", "should", "do", "did", "does", "here", "there", "what", "which", "where", "how",
            "why", "who", "too", "very", "just", "only", "really", "already", "still", "been", "has", "have", "about",
            "into", "like", "more", "less", "all", "any", "some", "every", "each", "yes", "no", "are", "be", "being"}
# Words that describe a password ("is wrong", "is the same"): not the value unless part of a longer passphrase.
_PW_STATE = {"same", "new", "old", "reset", "change", "changed", "forgot", "forgotten", "wrong", "right", "correct",
             "incorrect", "below", "above", "expired", "expiring", "weak", "strong", "required", "invalid", "saved",
             "updated", "different", "set", "empty", "blank", "hidden", "case", "sensitive", "missing", "needed",
             "protected", "visible", "shown", "stored", "written", "somewhere", "something", "nothing", "none", "null",
             "true", "false", "long", "short", "easy", "hard", "simple", "secure", "safe", "unsafe", "known", "unknown",
             "mine", "yours", "hers", "ours", "theirs", "used", "fine", "ready", "done", "working", "good", "bad"}
_PW_STOP = _PW_FUNC | _PW_STATE
_TIMEISH = re.compile(r"(?i)^(?:\d{1,2}[:.]\d{2}(?:[ap]m)?|\d{1,2}(?:[ap]m)|\d{1,4}[/\-.]\d{1,2}(?:[/\-.]\d{1,4})?|"
                      r"[$₹€£]?\d[\d,]*(?:\.\d+)?%?|\d+(?:st|nd|rd|th|s|k|m|x))$")
_COMMON_WORDS: set[str] | None = None


def _common_word(w: str) -> bool:
    global _COMMON_WORDS
    if _COMMON_WORDS is None:
        try:
            with open("/usr/share/dict/words", encoding="utf-8") as f:
                _COMMON_WORDS = {x.strip().lower() for x in f if x[:1].islower()}
        except OSError:
            _COMMON_WORDS = set()
    return w.lower() in _COMMON_WORDS or w.lower() in _PW_STOP


def _pwlike(v: str) -> bool:
    """Has a digit or a symbol, and is not a time, date, amount or count."""
    if len(v) < 4 or _TIMEISH.match(v):
        return False
    if not re.fullmatch(r"[\w!@#$%^&*+=~?.\-]+", v):
        return False  # "|failed", "a/b", "(see" are text, not passwords
    return any(c.isdigit() for c in v) or any(c in "!@#$%^&*+=~?" for c in v[:-1])


_TRIM_L = "\"'“‘(<"
_TRIM_R = "\"'”’)>,.;!?}]\\"


def _password_findings(text: str) -> list["Finding"]:
    out: list[Finding] = []
    for k in _PW_KW.finditer(text):
        kw = re.sub(r"\s+", " ", k.group(0).lower())
        direct_only = kw == "pass"  # "pass the salt": only "pass <value>" or "pass: <value>"
        toks = list(re.finditer(r"\S+", text[k.end():k.end() + 160]))
        sep = False
        hard = False  # ":" or "=" - an explicit assignment, any value counts
        gap = 0
        i = 0
        while i < len(toks):
            t = toks[i]
            raw = t.group(0)
            ts, te = k.end() + t.start(), k.end() + t.end()
            # separators glued to the value: "password:hunter2", "pwd=abc"
            core_l = raw.lstrip(_TRIM_L)
            ts += len(raw) - len(core_l)
            if core_l[:1] in (":", "="):
                sep = hard = True
                core_l = core_l[1:].lstrip(_TRIM_L)
                ts = te - len(core_l)
            core = core_l.rstrip(_TRIM_R)
            te = ts + len(core)
            ended = bool(re.search(r"[.;!?][\"')”’]*$", raw))
            comma = raw.endswith(",")
            low = core.lower()
            nxt = toks[i + 1].group(0).lower().strip(_TRIM_L + _TRIM_R) if i + 1 < len(toks) else ""
            if not core:
                if ended:
                    break
                i += 1
                continue
            if low in _PW_SEPS or (low == "it" and nxt == "is"):
                sep = True
                hard = low in ("=", ":")
                if low == "it":
                    i += 1
                if comma or ended:
                    break
                i += 1
                continue
            if core.startswith("["):
                break  # already a placeholder
            if core[-1:] in (":", "=") and len(core) > 1:
                # "password strength: weak" - a word that ends in a colon names something; it is not the value
                if sep or direct_only or gap >= 6:
                    break
                sep = True
                gap += 1
                i += 1
                continue
            # a passphrase: "password: correct horse battery staple"
            end, words = te, 1
            if sep and re.fullmatch(r"[a-z]+", core) and not (comma or ended):
                for t2 in toks[i + 1:i + 6]:
                    w = t2.group(0)
                    wc = w.rstrip(_TRIM_R)
                    if not re.fullmatch(r"[a-z]+|\d+", wc) or wc in _PW_FUNC:
                        break
                    end = k.end() + t2.start() + len(wc)
                    words += 1
                    if w != wc:
                        break
            take = False
            if sep and gap == 0:
                take = len(core) >= 3 and (hard or low not in _PW_STOP or low not in _PW_FUNC and words >= 3)
            elif sep:
                take = len(core) >= 3 and (_pwlike(core) or not _common_word(core)
                                           or low not in _PW_FUNC and words >= 3)
            elif not (kw in ("pin", "mpin") and gap):
                take = (_pwlike(core) or gap == 0 and re.fullmatch(r"\d{4,12}", core) is not None) \
                    and not core.startswith("http")
            if take:
                if not sep:
                    end = te
                out.append(Finding(ts, end, "password_natural", "secret", "SECRET", 90))
                break
            if sep or direct_only or gap >= 6 or ended:
                break
            if comma and nxt not in _PW_SEPS and nxt != "it":
                break
            gap += 1
            i += 1
    # the other way round: "use Sunny@123 as the password", "Sunny@123 is my password"
    for m in _PW_REVERSED.finditer(text):
        v = m.group(1).strip(_TRIM_L + _TRIM_R)
        if len(v) >= 3 and not v.startswith("[") and (_pwlike(v) or not _common_word(v)):
            s = m.start(1) + m.group(1).index(v)
            out.append(Finding(s, s + len(v), "password_natural", "secret", "SECRET", 90))
    return out


_PW_REVERSED = re.compile(r"(?i)(?<!\S)(\S{3,})\s+(?:as|is|was|=)\s+(?:my|the|our|your|his|her|their)\s+(?:[\w\-]+\s+){0,2}?"
                          r"(?:password|passcode|passwd|pwd|pin|mpin|wi-?fi\s+(?:key|password))\b")


# (kind, label, group, priority, regex, value-group index or 0, validator)
_I = re.I
_S = re.S
RULES: list[tuple[str, str, str, int, re.Pattern[str], int, object]] = [
    ("private_key", "SECRET", "secret", 100,
     re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|$)", _S), 0, None),
    ("anthropic_key", "SECRET", "secret", 95, re.compile(r"sk-ant-[A-Za-z0-9_\-]{16,}"), 0, None),
    ("openai_key", "SECRET", "secret", 94, re.compile(r"\bsk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{20,}"), 0, None),
    ("aws_key", "SECRET", "secret", 94, re.compile(r"\b(?:AKIA|ASIA|AGPA|AIDA|AROA|ANPA)[A-Z0-9]{16}\b"), 0, None),
    ("aws_secret", "SECRET", "secret", 94, re.compile(r"(?i)aws.{0,25}?(?:secret|key).{0,10}?[:=]\s*\"?([A-Za-z0-9/+=]{40})"), 1, None),
    ("github_token", "SECRET", "secret", 94, re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"), 0, None),
    ("slack_token", "SECRET", "secret", 94, re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]{10,}"), 0, None),
    ("google_key", "SECRET", "secret", 94, re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"), 0, None),
    ("stripe_key", "SECRET", "secret", 94, re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}"), 0, None),
    ("hf_token", "SECRET", "secret", 94, re.compile(r"\bhf_[A-Za-z0-9]{30,}"), 0, None),
    ("jwt", "SECRET", "secret", 93, re.compile(r"\beyJ[A-Za-z0-9_\-]{5,}\.eyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{10,}"), 0, None),
    ("bearer", "SECRET", "secret", 92, re.compile(r"(?i)\b(?:bearer|basic|token)\s+([A-Za-z0-9._~+/=\-]{12,})"), 1, None),
    ("url_credentials", "SECRET", "secret", 92, re.compile(r"(?<=://)[^\s/:@]+:[^\s@]+(?=@)"), 0, None),
    ("password_assignment", "SECRET", "secret", 90,
     re.compile(r"(?i)\b(?:password|passwd|pwd|pass\s*word|passcode|passphrase|secret|api[\s_\-]?key|access[\s_\-]?key|token|pin|otp|cvv|cvc|mpin|upi\s*pin)\b"
                r"(?:\s+(?:is|was))?\s*[:=]\s*\"?([^\s\"',;]{3,})"), 1, None),
    # "my password is X": X is the value unless it is an ordinary word ("is wrong", "is the same"). Found in review:
    # "the" was taken as a secret and then every later "the" was hidden as a known value.
    ("password_assignment", "SECRET", "secret", 90,
     re.compile(r"(?i)\b(?:password|passwd|pwd|pass\s*word|passcode|passphrase|secret|api[\s_\-]?key|access[\s_\-]?key|token|pin|otp|cvv|cvc|mpin|upi\s*pin)\b"
                r"(?:\s+(?:is|was))?\s*(?:\bis\b|\bwas\b)\s*\"?([^\s\"',;]{3,})"), 1,
     lambda v: v.lower().rstrip(".!?") not in _PW_STOP),
    ("otp", "SECRET", "secret", 88,
     re.compile(r"(?i)\b(?:code|otp|one[\s\-]?time|verification|2fa|passcode|pin)\b\D{0,30}?(?<!\d)(\d{4,8})(?!\d)"), 1, None),
    # A PIN or code said in words ("my pin is four eight two one"), found by
    # the adversarial review: the plain rule took only the first word.
    ("spoken_digits", "SECRET", "secret", 91,
     re.compile(r"(?i)\b(?:password|passcode|pin|mpin|otp|code|cvv|pass\s*word)\b(?:\s+(?:is|was|number))?\s*[:=]?\s*"
                r"((?:(?:zero|oh|one|two|three|four|five|six|seven|eight|nine|double|triple|"
                r"సున్నా|ఒకటి|రెండు|మూడు|నాలుగు|ఐదు|ఆరు|ఏడు|ఎనిమిది|తొమ్మిది|"
                r"शून्य|एक|दो|तीन|चार|पांच|पाँच|छह|सात|आठ|नौ)[\s,\-]*){3,})"), 1, None),
    ("seed_phrase", "SECRET", "secret", 88,
     re.compile(r"(?i)\b(?:seed|recovery|mnemonic|backup|secret)\s+(?:phrase|words?)\b\D{0,20}?((?:[a-z]{3,8}\s+){11,23}[a-z]{3,8})"), 1, None),
    ("card", "CARD", "secret", 87, re.compile(r"(?<!\d)(?:\d[ \-]?){12,18}\d(?!\d)"), 0, luhn_ok),
    # grouped in fours with dots, double spaces or " - " between ("4111.1111.1111.1111")
    ("card", "CARD", "secret", 87, re.compile(r"(?<![\d.])\d{4}(?:[ .\-]{1,3}\d{4}){2,3}(?:[ .\-]{1,3}\d{1,4})?(?!\.?\d)"), 0, luhn_ok),
    ("cvv", "CARD", "secret", 87,
     re.compile(r"(?i)\b(?:cvv2?|cvc2?|cid|card\s+security\s+code|security\s+code)\b\D{0,12}?(?<!\d)(\d{3,4})(?!\d)"), 1, None),
    ("card_expiry", "CARD", "secret", 86,
     re.compile(r"(?i)\b(?:exp(?:iry|iration)?(?:\s+date)?|expires?(?:\s+on)?|valid\s+(?:thru|through|till|until|upto))\b"
                r"\D{0,8}?(?<!\d)(\d{1,2}\s*/\s*(?:\d{4}|\d{2}))(?!\d)"), 1, None),
    ("aadhaar", "ID", "secret", 86, re.compile(r"(?<!\d)[2-9]\d{3}[ \-]?\d{4}[ \-]?\d{4}(?!\d)"), 0, verhoeff_ok),
    ("aadhaar", "ID", "secret", 86, re.compile(r"(?<![\d.])[2-9]\d{3}[ .\-]{1,3}\d{4}[ .\-]{1,3}\d{4}(?!\.?\d)"), 0, verhoeff_ok),
    # PAN, also typed or transcribed in lower case ("my pan is abcpe1234f")
    ("pan", "ID", "secret", 86, re.compile(r"(?i)\b[A-Z]{3}[ABCFGHLJPT][A-Z]\d{4}[A-Z]\b"), 0, None),
    ("ssn", "ID", "secret", 85, re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"), 0, None),
    ("ssn", "ID", "secret", 85,
     re.compile(r"(?i)\b(?:ssn|social\s+security(?:\s+(?:number|no\.?|#))?)\b\D{0,12}?(?<!\d)(\d{3}[ .\-]{0,2}\d{2}[ .\-]{0,2}\d{4})(?!\d)"), 1, None),
    ("passport", "ID", "secret", 85, re.compile(r"(?i)passport\D{0,20}?\b([A-Z][0-9]{7})\b"), 1, None),
    # Voter ID (EPIC): three letters and seven digits
    ("epic", "ID", "secret", 85, re.compile(r"\b[A-Z]{3}\d{7}\b"), 0, None),
    ("epic", "ID", "secret", 85, re.compile(r"(?i)\b(?:voter(?:\s*id)?|epic)\b\D{0,20}?\b([a-z]{3}\d{7})\b"), 1, None),
    # Indian driving licence: state, RTO, year, serial ("TS0920190012345", "TS09 2019 0012345")
    ("driving_licence", "ID", "secret", 85,
     re.compile(r"(?i)\b[A-Z]{2}[ \-]?\d{2}[ \-]?(?:19|20)\d{2}[ \-]?\d{7}\b"), 0, None),
    ("driving_licence", "ID", "secret", 85,
     re.compile(r"(?i)\b(?:dl|driving\s+licen[cs]e|driver'?s?\s+licen[cs]e)\b(?:\s+(?:no\.?|number|#))?(?:\s+(?:is|was))?\W{0,4}"
                r"\b((?=[a-z0-9 \-]*\d{5})[a-z]{0,3}\d[a-z0-9]*(?:[ \-]\d[a-z0-9]*){0,3})"), 1, None),
    ("bank_account", "ACCT", "secret", 84,
     re.compile(r"(?i)\b(?:a/c|acct|acc|account|ac(?=\s*(?:no|num|#)))(?:\s*(?:no\.?|num(?:ber)?\.?|#))?\D{0,15}?"
                r"(?<![\d.])(\d(?:[ \-.]?\d){8,17})(?!\d)"), 1, None),
    # a long digit run said right before or after an IFSC is an account number
    ("bank_account", "ACCT", "secret", 84,
     re.compile(r"(?i)(?<![\d.])(\d(?:[ \-]?\d){8,17})(?!\d)(?=[^\n]{0,30}?\bifsc\b)"), 1, None),
    ("bank_account", "ACCT", "secret", 84,
     re.compile(r"(?i)\bifsc\b[^\n]{0,40}?(?<![\d.])(\d(?:[ \-]?\d){8,17})(?!\d)"), 1, None),
    ("iban", "ACCT", "secret", 84, re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,3})?\b"), 0, None),
    ("upi", "UPI", "pii", 70,
     re.compile(r"(?i)\b[\w.\-]{2,}@(?:" + "|".join(_UPI_PSPS) + r")(?![\w.\-]*\.?[A-Za-z0-9])"), 0, None),
    ("email", "EMAIL", "pii", 69, re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), 0, None),
    # spelled out to dodge filters: "pranav [at] gmail [dot] com", "pranav at gmail dot com"
    ("email", "EMAIL", "pii", 69,
     re.compile(r"(?i)\b[\w.%+\-]+\s*[\[({<]\s*at\s*[\])}>]\s*[\w\-]+(?:\s*(?:[\[({<]\s*dot\s*[\])}>]|\.)\s*[\w\-]+)+"), 0, None),
    ("email", "EMAIL", "pii", 69,
     re.compile(r"(?i)\b[\w.%+\-]+\s+at\s+[\w\-]+(?:\s+dot\s+[\w\-]+)*\s+dot\s+(?:com|in|org|net|co|io|edu|gov|me|ai|uk|us|info|biz|app|dev)\b"), 0, None),
    ("ifsc", "BANK", "pii", 66, re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"), 0, None),
    ("ifsc", "BANK", "pii", 66, re.compile(r"(?i)\bifsc(?:\s*code)?\b(?:\s+(?:is|was))?\W{0,4}\b([a-z]{4}0[a-z0-9]{6})\b"), 1, None),
    ("phone_in", "PHONE", "pii", 65, re.compile(r"(?<![\d+])(?:(?:\+|00)?91[\s\-]?)?0?[6-9]\d{4}[\s\-]?\d{5}(?!\d)"), 0, None),
    ("phone_intl", "PHONE", "pii", 64, re.compile(r"(?<![\w+])\+\d{1,3}[\s\-]?\(?\d{1,4}\)?(?:[\s\-]?\d{2,4}){2,4}(?!\d)"), 0, None),
    # North American numbers without +1: "(415) 555-2671", "415-555-2671", "415.555.2671"
    ("phone_us", "PHONE", "pii", 64,
     re.compile(r"(?<![\w+.\-])(?:\([2-9]\d{2}\)\s?|[2-9]\d{2}[\-.])[2-9]\d{2}[\-.]\d{4}(?![\w.\-]?\d)"), 0, None),
    # Indian landlines with an STD code: "040-23456789", "080 2345 6789"
    ("phone_landline", "PHONE", "pii", 63,
     re.compile(r"(?<![\w+.\-])0[1-9]\d{1,3}[\-\s](?:\d{6,8}|\d{3,4}[\-\s]\d{4})(?![\w.\-]?\d)"), 0,
     lambda v: 10 <= sum(c.isdigit() for c in v) <= 11),
    ("pincode", "PLACE", "pii", 60, re.compile(r"(?i)\b(?:pin\s*code|pincode|pin|postal\s*code|zip(?:\s*code)?)\b\D{0,5}?(?<!\d)(\d{6}|\d{5})(?!\d)"), 1, None),
    ("plate_in", "PLATE", "pii", 60, re.compile(r"\b[A-Z]{2}[ \-]?\d{1,2}[ \-]?[A-Z]{1,3}[ \-]?\d{4}\b"), 0, None),
    ("dob", "DOB", "pii", 60,
     re.compile(r"(?i)\b(?:dob|d\.o\.b\.?|date\s+of\s+birth|born(?:\s+on)?|birth\s*day|birth\s+date)\b"
                r"(?:\s+(?:is|was|on))?\W{0,6}?(" + _DATE + r")"), 1, None),
    ("coordinates", "PLACE", "pii", 58, re.compile(r"-?\d{1,2}\.\d{4,},\s*-?\d{1,3}\.\d{4,}"), 0, None),
]

# High-entropy blobs that match no known shape (unknown vendor keys).
_BLOB = re.compile(r"(?<![A-Za-z0-9+/_\-])[A-Za-z0-9+/_\-]{24,}={0,2}(?![A-Za-z0-9+/_\-])")

SENSITIVE_CONTEXT = re.compile(
    r"(?i)\b(?:1password|bitwarden|vaultwarden|lastpass|dashlane|keepass(?:xc)?|keychain\s+access|password\s+manager"
    r"|vault\s+export|passwords?\s+export|recovery\s+codes?|backup\s+codes?|private\s+key\s+file|\.ssh/id_|wallet\.dat)\b"
)

INDIC = "ऀ-ॿఀ-౿஀-௿ಀ-೿ഀ-ൿ"


def _spoken_findings(text: str) -> list[Finding]:
    """The rules again over the text with spoken digits written as digits, mapped back."""
    conv, starts, ends = _spoken_map(text)
    if conv == text:
        return []
    changed = [i for i in range(len(conv)) if ends[i] - starts[i] != 1 or conv[i] != text[starts[i]]]
    if not changed:
        return []
    out = []
    for kind, label, group, prio, rx, gi, check in RULES:
        for m in rx.finditer(conv):
            start, end = m.span(gi) if gi else m.span()
            if start < 0 or end <= start or not any(start <= c < end for c in changed):
                continue
            if check is not None and not check(conv[start:end]):  # type: ignore[operator]
                continue
            out.append(Finding(starts[start], ends[end - 1], kind, group, label, prio))
    return out


def rule_findings(text: str) -> list[Finding]:
    out: list[Finding] = []
    for kind, label, group, prio, rx, gi, check in RULES:
        for m in rx.finditer(text):
            start, end = m.span(gi) if gi else m.span()
            if start < 0 or end <= start:
                continue
            value = text[start:end]
            if value.startswith("[") and value.endswith("]"):
                continue  # already a placeholder
            if check is not None and not check(value):  # type: ignore[operator]
                continue
            out.append(Finding(start, end, kind, group, label, prio))
    out += _password_findings(text)
    out += _upi_findings(text)
    out += _spoken_findings(text)
    for m in _BLOB.finditer(text):
        tok = m.group(0)
        has_d = any(c.isdigit() for c in tok)
        has_l = any(c.isalpha() for c in tok)
        mixed = any(c.isupper() for c in tok) and any(c.islower() for c in tok)
        if has_d and has_l and (mixed or len(tok) >= 32) and entropy(tok) >= 3.6:
            out.append(Finding(m.start(), m.end(), "high_entropy", "secret", "SECRET", 80))
    return out


_ADDRESS = re.compile(
    r"(?i)\b(?:d\.?\s?no\.?|door\s+no\.?|h\.?\s?no\.?|house\s+no\.?|flat\s+(?:no\.?\s*)?|plot\s+(?:no\.?\s*)?)\s*[\w/\-]{1,12}"
    r"(?:[,\s]+[\w.\-]+){0,8}?(?:[,\s]+(?:road|rd|street|st|nagar|colony|layout|cross|main|lane|avenue|apartments?|enclave|"
    r"puram|peta|pet|palli|halli|guda|bad|abad|marg))\b"
)


def address_findings(text: str) -> list[Finding]:
    return [Finding(m.start(), m.end(), "address", "pii", "ADDRESS", 62) for m in _ADDRESS.finditer(text)]


def people_findings(text: str, people: list[str], label: str = "PERSON", kind: str = "person") -> list[Finding]:
    out: list[Finding] = []
    for name in people:
        name = normalize(name).strip()
        if len(name) < 2:
            continue
        indic = bool(re.search(f"[{INDIC}]", name))
        # Indic names take case suffixes (రవికి = "to Ravi"): extend to the word end.
        tail = f"[{INDIC}\\w]*" if indic else ""
        rx = re.compile(rf"(?<![\w{INDIC}]){re.escape(name)}{tail}(?![\w{INDIC}])", re.I)
        for m in rx.finditer(text):
            out.append(Finding(m.start(), m.end(), kind, "pii", label, 75))
    return out


def resolve(findings: list[Finding]) -> list[Finding]:
    """Merge overlapping findings into one span covering all of them (so no
    part of either value survives), labelled by the strongest: secrets first,
    then priority."""
    out: list[Finding] = []
    for f in sorted(findings, key=lambda f: (f.start, -f.end)):
        if out and f.start < out[-1].end:
            a = out[-1]
            best = min((a, f), key=lambda x: (x.group != "secret", -x.priority))
            out[-1] = Finding(a.start, max(a.end, f.end), best.kind, best.group, best.label, best.priority)
        else:
            out.append(f)
    return out
