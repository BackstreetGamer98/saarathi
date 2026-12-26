"""Choosing the AI model on screen (web/ai.js). The senior credit head chooses, because it decides where customers' words may go.
A choice is used only after one made-up sentence came back right. Keys go in and never come out again, and the history keeps only which model was chosen."""
from __future__ import annotations

import os

from saarathi import brains
from saarathi import service as sv
from workflow import ledger

WHO = "senior"
CARDS = {
    "off": ("No AI model", "The built-in rules read speech, and policy answers are quoted from the circulars.", "Nothing leaves this computer.", False),
    "gemini": ("Google Gemini", "Your company's Gemini API key. The usual model is Gemini 3.8 Flash.", "Text goes to Google, after names and numbers are hidden. Use a paid key: Google says it uses text sent with a free key to improve its products.", True),
    "local": ("Local model", "A model on this computer or on your company's own server, such as Ollama, LM Studio or vLLM.", "Text stays inside the company.", False),
    "claude_code": ("Claude Code on this computer", "The Claude Code already installed here, with its owner's own sign-in. No key is needed.", "Text goes to Anthropic, after names and numbers are hidden. For trying Saarathi on your own laptop with made-up customers, not for a whole company.", True),
    "claude": ("Claude with an API key", "Your company's Claude API key.", "Text goes to Anthropic, after names and numbers are hidden.", True),
}
ENV_KEYS = {"gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY", "local": "ONPREM_API_KEY"}
ENV_MODELS = {"gemini": "SAARATHI_GEMINI_MODEL", "claude": "SAARATHI_CLAUDE_MODEL", "local": "ONPREM_MODEL"}


def _in_use(brain) -> str:
    return "off" if brain.name == "offline" else brain.name


def _env(use: str) -> dict:
    d = {"key": os.environ.get(ENV_KEYS.get(use, ""), ""), "model": os.environ.get(ENV_MODELS.get(use, ""), "")}
    return d | ({"url": os.environ.get("ONPREM_BASE_URL", "")} if use == "local" else {})


def _known(use: str) -> dict:
    """What is already set for one choice: from this page, else from .env."""
    return {k: v for k, v in _env(use).items() if v} | {k: v for k, v in (brains.saved().get(use) or {}).items() if v}


def view(brain) -> dict:
    cards = []
    for use, (label, about, where, outside) in CARDS.items():
        known = _known(use)
        here = use != "claude_code" or bool(brains.claude_program())
        cards.append({"use": use, "label": label, "about": about, "where": where, "outside": outside, "has_key": bool(known.get("key")), "asks_key": use in ENV_KEYS, "model": known.get("model") or brains.MODELS.get(use, ""),
                      "url": known.get("url") or ("http://localhost:11434/v1" if use == "local" else ""), "ready": here, "why": "" if here else "Claude Code was not found on this computer."})
    paid = hasattr(brain, "spent")
    return {"use": _in_use(brain), "label": CARDS[_in_use(brain)][0], "model": getattr(brain, "model", ""), "cards": cards, "who": WHO, "spent": round(brain.spent(), 2) if paid else None, "cap": brain.cap if paid else None}


async def _given(b: dict) -> tuple[str, dict]:
    use = b.get("use")
    if use not in CARDS:
        raise sv.Problem("Choose one of the listed models.", 422)
    if use == "off":
        return use, {}
    known, out = _known(use), {"model": (b.get("model") or "").strip() or brains.MODELS.get(use, "")}
    if use in ENV_KEYS:
        out["key"] = "".join((b.get("key") or "").split())
        if any(not 33 <= ord(c) <= 126 for c in out["key"]):
            raise sv.Problem("That key has characters a key never has. Copy it again.", 422)
    if use == "local":
        out["url"] = await brains.local_address(b.get("url") or "")
        if not out["key"] and known.get("key") and out["url"] == (known.get("url") or "").rstrip("/"):
            out["key"] = known["key"]  # a saved key is never sent to a new address
    elif use in ENV_KEYS:
        out["key"] = out["key"] or known.get("key", "")
        if not out["key"]:
            raise sv.Problem("Paste the API key first.", 422)
    return use, out


async def models(b: dict) -> list[str]:
    use, given = await _given(b)
    if use not in ("gemini", "local"):
        raise sv.Problem("There is no list to look up for this one.", 422)
    try:
        return await brains.models(use, given.get("url", ""), given.get("key", ""))
    except brains.BrainError as e:
        raise sv.Problem(_say(e), 422) from None


def _say(e: Exception) -> str:
    t = str(e)
    return t[0].upper() + t[1:] + "."


async def use(user: dict, b: dict, now) -> tuple[object, dict]:
    """The new helper, once it has read the made-up sentence. If it can't, nothing changes."""
    name, given = await _given(b)
    if name == "local" and not given["model"]:
        raise sv.Problem("Choose the model first. Use Find models to see what is there.", 422)
    brain, tried = brains.build(name, given), None
    if name != "off":
        try:
            tried = await brains.test(brain)
        except brains.BrainError as e:
            raise sv.Problem(f"{_say(e)} Nothing was changed: {CARDS[_in_use(now)][0]} is still in use.", 422) from None
        if not tried["right"]:
            raise sv.Problem(f"It answered, but it misread the test sentence, so it is not used. Try a larger model. {CARDS[_in_use(now)][0]} is still in use.", 422)
    old = brains.saved()
    brains.keep({**old, "use": name, **({name: {k: v for k, v in given.items() if v}} if name != "off" else {})})
    ledger.append(None, "AI_MODEL_CHOSEN", {"use": name, "model": given.get("model", "")}, actor=user["id"])
    return brain, {"seconds": tried["seconds"] if tried else None}


def forget(user: dict, use_: str, now) -> None:
    if use_ not in ENV_KEYS:
        raise sv.Problem("There is no key for this one.", 422)
    if use_ == _in_use(now) and use_ != "local":
        raise sv.Problem("This key is in use. Choose another model first.")
    old = brains.saved()
    if (old.get(use_) or {}).get("key"):
        old[use_].pop("key")
        brains.keep(old)
        ledger.append(None, "AI_KEY_REMOVED", {"use": use_}, actor=user["id"])
    if _known(use_).get("key"):
        raise sv.Problem("This key is in the .env file on this computer. Remove it there.")
