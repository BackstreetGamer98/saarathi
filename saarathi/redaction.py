"""Hides names, ID numbers, phones and addresses before text goes to any AI model, and puts them back afterwards.
Fails closed: if something that looks like an identifier is still there after hiding, the text is not sent.
Limit: it only knows the names it is given, so another person's name said in passing can get through."""
from __future__ import annotations

import re
from dataclasses import dataclass

from saarathi import _detect as d
from saarathi.extract import WORD_VALUE

_DIGIT_WORDS = "|".join(sorted((re.escape(w) for w, v in WORD_VALUE.items() if v < 10), key=len, reverse=True))
_SPOKEN_ID = re.compile(rf"(?:(?:{_DIGIT_WORDS}|\d)[\s,\-]*){{8,}}", re.I)  # digits said one by one, any language
_LONG_NUMBER = re.compile(r"(?<![\d,.])\d(?:[ \-]?\d){8,}(?![\d,])")
_TOKEN = re.compile(r"\[[A-Z]+_\d+\]")


class RedactionError(RuntimeError):
    pass


@dataclass
class Redacted:
    text: str
    mapping: dict[str, str]


def _findings(text: str, people: list[str]) -> list[d.Finding]:
    out = d.rule_findings(text) + d.address_findings(text) + d.people_findings(text, people)
    out += d.people_findings(text, [w for p in people for w in p.split() if len(w) > 2])
    for rx in (_SPOKEN_ID, _LONG_NUMBER):
        out += [d.Finding(m.start(), m.start() + len(m.group(0).rstrip(" ,-")), "number", "pii", "ID", 60) for m in rx.finditer(text)]
    return d.resolve(out)


def _mask(text: str, findings: list[d.Finding]) -> tuple[str, dict[str, str]]:
    mapping: dict[str, str] = {}
    by_value: dict[str, str] = {}
    counts: dict[str, int] = {}
    out, last = [], 0
    for f in findings:
        value = text[f.start:f.end]
        token = by_value.get(value)
        if not token:
            counts[f.label] = counts.get(f.label, 0) + 1
            token = by_value[value] = f"[{f.label}_{counts[f.label]}]"
            mapping[token] = value
        out += [text[last:f.start], token]
        last = f.end
    return "".join(out) + text[last:], mapping


def redact(text: str, people: list[str]) -> Redacted:
    text = d.normalize(text)
    masked, mapping = _mask(text, _findings(text, people))
    if _findings(_TOKEN.sub(" ", masked), people):
        raise RedactionError("an identifier was still visible after hiding, so nothing was sent")
    return Redacted(masked, mapping)


def restore(text: str, mapping: dict[str, str]) -> str:
    return _TOKEN.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)
