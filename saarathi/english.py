"""Writes Tamil, Telugu and Hindi names in English letters, so nothing on screen needs another script.
Spellings of names vary, so the officer checks and corrects the result."""
from __future__ import annotations

import re

INDIC = re.compile(r"[ऀ-ൿ]")
KNOWN = {"నాయుడు": "Naidu", "రెడ్డి": "Reddy", "చౌదరి": "Chowdary", "రావు": "Rao", "శర్మ": "Sharma", "లక్ష్మి": "Lakshmi", "శ్రీనివాస్": "Srinivas", "లక్ష్మీ": "Lakshmi", "வெங்கடேஷ்": "Venkatesh",
         "லட்சுமி": "Lakshmi", "கணேசன்": "Ganesan", "கணேஷ்": "Ganesh", "பாலாஜி": "Balaji", "சங்கர்": "Shankar", "கோபால்": "Gopal", "லக்ஷ்மி": "Lakshmi", "सिंह": "Singh", "शर्मा": "Sharma", "लक्ष्मी": "Lakshmi", "चौधरी": "Chaudhary", "रेड्डी": "Reddy", "नायडू": "Naidu"}
_CONS = "k kh g gh n ch chh j jh n t th d dh n t th d dh n n p ph b bh m y r r l l l v sh sh s h".split()  # U+xx15 to U+xx39, the same order in each script
_VOWELS = {0x05: "a", 0x06: "a", 0x07: "i", 0x08: "i", 0x09: "u", 0x0A: "u", 0x0B: "ru", 0x0E: "e", 0x0F: "e", 0x10: "ai", 0x12: "o", 0x13: "o", 0x14: "au"}
_SIGNS = {0x3E: "a", 0x3F: "i", 0x40: "i", 0x41: "u", 0x42: "u", 0x43: "ru", 0x46: "e", 0x47: "e", 0x48: "ai", 0x4A: "o", 0x4B: "o", 0x4C: "au"}
_SOFT = {"k": "g", "ch": "s", "t": "d", "th": "th", "p": "b"}  # Tamil writes one letter for both sounds
_TAMIL_T = 0x24


def _word(word: str) -> str:
    if word in KNOWN:
        return KNOWN[word]
    out: list[str] = []
    prev = ""  # "", vowel, nasal or other
    for i, ch in enumerate(word):
        code = ord(ch)
        if not 0x0900 <= code <= 0x0D7F:
            out.append(ch)
            continue
        script, pos = code & ~0x7F, code & 0x7F
        nxt = ord(word[i + 1]) & 0x7F if i + 1 < len(word) and INDIC.match(word[i + 1]) else None
        if 0x15 <= pos <= 0x39:
            c = _CONS[pos - 0x15]
            if script == 0x0B80:
                doubled = i > 1 and word[i - 2] == ch and nxt is not None and prev == "stop"
                c = "th" if pos == _TAMIL_T else "zh" if pos == 0x34 else "sh" if pos == 0x37 else c
                if c == "ch" and prev == "":
                    c = "s"
                elif not doubled and nxt != 0x4D and prev in ("vowel", "nasal"):
                    c = "j" if c == "ch" and prev == "nasal" else _SOFT.get(c, c)
            out.append(c)
            silent = nxt == 0x4D or nxt in _SIGNS or (script == 0x0900 and i + 1 == len(word) and len(word) > 1)
            if silent:
                prev = "nasal" if c in ("n", "m") else "stop"
            else:
                out.append("a")
                prev = "vowel"
        elif pos in _SIGNS:
            out.append(_SIGNS[pos])
            prev = "vowel"
        elif pos in _VOWELS:
            out.append(_VOWELS[pos])
            prev = "vowel"
        elif pos in (0x01, 0x02):
            out.append("m" if i + 1 == len(word) or nxt in (0x2A, 0x2B, 0x2C, 0x2D, 0x2E) else "n")
            prev = "nasal"
    s = re.sub(r"(ch)\1", r"cch", re.sub(r"(th)\1", "th", re.sub(r"(sh)\1", "sh", "".join(out))))
    return s[:1].upper() + s[1:]


def to_english(text: str) -> str:
    return " ".join(_word(w) if INDIC.search(w) else w for w in str(text).split())
