"""Customers and officers who mix Tamil, Telugu, Hindi and English. The idea comes from Venus (voice/language.py); Tamil was added.
It says which language a sentence is in, and turns a spoken visit note into plain English for the screen."""
from __future__ import annotations

import re

from saarathi.extract import _NONE, _clauses, _digits, extract
from saarathi.loans import Loan

_SCRIPT = {"ta": "[஀-௿]", "te": "[ఀ-౿]", "hi": "[ऀ-ॿ]"}
_ROMAN = {  # everyday words typed in English letters; money words are left out because English speakers use them too
    "ta": set("enna enakku ennoda naan neenga ungal venum vendum illai irukku aamaam romba eppo evvalavu mudiyum peyar kadan veedu".split()),
    "te": set("naaku naku nenu meeru kavali kaavali ledu undi avunu chala ela enti emiti ippudu repu cheppu peru appu illu nela".split()),
    "hi": set("mujhe mera meri mere hai hain nahi nahin haan chahiye kya kaise abhi bahut aap mein ghar naam kamai mahina".split()),
}


def detect(text: str) -> str | None:
    """None when there is nothing to go by, such as a bare number."""
    n = {k: len(re.findall(rx, text)) for k, rx in _SCRIPT.items()}
    if any(n.values()):
        return max(n, key=n.get)
    words = re.findall(r"[a-z]+", text.lower())
    hits = {k: len(set(words) & ws) for k, ws in _ROMAN.items()}
    best = max(hits, key=hits.get)
    if hits[best] >= 2 or hits[best] and hits[best] >= len(words) * 0.2:
        return best
    return "en" if len(words) >= 3 else None


def follow(heard: list[str], now: str) -> str:
    """The language to go on in: it changes only after two whole sentences in a row in another one."""
    return heard[-1] if len(heard) >= 2 and heard[-1] == heard[-2] != now else now


_SIGNS = (  # what an officer says in a visit note, and the English sentence for it
    (r"(?:చెక్|செக்|காசோலை|चेक).{0,12}(?:బౌన్స్|బోన్స్|బోంస్|బౌంస్|తిరిగి|பவுன்ஸ்|பௌன்ஸ்|போன்ஸ்|திரும்பி|बाउंस|बाउन्स|बौंस)", "A cheque bounced."),
    (r"గ్యార[ంెే]|హామీ|ஜாமீன்|உத்தரவாத|கேரண்ட|கேரன்ட|गारं?ट|गारन्ट|ज़मानत|जमानत", "A guarantor is ready."),
    (r"నగదు|క్యాష్|ரொக்க|கேஷ்|नकद|नगद|कैश", "Some of it is cash income."), (r"కోర్టు|కేసు|கோர்ட்|வழக்கு|कोर्ट|मुकदम", "There is a court case."),
    (r"ఆలస్య|లేట్|தாமத|லேட்|देरी|देर से|लेट", "There was a delay in payment."), (r"సమయానికి|సరిగ్గా కడ|சரியாக கட்ட|சரியான நேர|समय पर|वक्त पर", "Regular repayment so far."),
)
_LOANS = r"(?<![\d.,])([2-9])\s+(?:running |other |more )?(?:లోన్|అప్పు|கடன்|லோன்|लोन|कर्ज)"


def note_in_english(text: str, loan: Loan) -> dict:
    """The screen is in English, so a note in another language becomes the facts and signs that were understood."""
    language = detect(text) or "en"
    if language == "en":
        text = re.sub(r"\bcheck(?=s? bounce)", "cheque", text, flags=re.I)  # they sound the same
        text = re.sub(r"\b(two|three|four|five)(?= (?:running|existing|active|other)? ?loans\b)", lambda m: _digits(m.group(1)), text, flags=re.I)
        return {"text": text.strip(), "language": "en"}
    out = [f"{loan.label_of(f.key)}: {f.value:,}." for f in extract(text, None, loan) if isinstance(f.value, (int, float))]  # not choices: "went to the house" is about the visit
    for clause in _clauses(_digits(text)):
        if re.search(_NONE, clause):  # "no cheque bounced" is not a warning
            continue
        out += [said for rx, said in _SIGNS if re.search(rx, clause) and said not in out]
        m = re.search(_LOANS, clause)
        if m:
            out.append(f"Has {m.group(1)} running loans.")
    return {"text": " ".join(out), "language": language}
