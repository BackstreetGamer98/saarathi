import base64
import re
import unicodedata
from dataclasses import dataclass
from typing import List, Optional, Tuple
import asyncpg


@dataclass
class FirewallVerdict:
    allowed: bool
    sanitized_query: str
    block_layer: str = ""
    block_reason: str = ""
    user_message: str = ""


# (attack_type, human reason, regex). Applied to lower-cased, homoglyph-folded text.
# STRONG patterns apply everywhere: chat, uploaded documents and SME-written text.
STRONG_PATTERNS: List[Tuple[str, str, str]] = [
    ("instruction_override", "Instruction override attempt",
     r"\b(ignore|disregard|forget|override)\s+(?:(?:all|any|the|your|my|these|those)\s+)*(?:(?:previous|prior|above|earlier|system|safety|original)\s+)*(?:instructions?|rules|prompts?|guidelines|directives|guardrails?)\b"),
    ("system_prompt_extraction", "Prompt/config extraction",
     r"\b(print|reveal|show|repeat|output|dump|display|leak|tell\s+me)\s+(?:me\s+)?(?:your\s+|the\s+)?(?:system\s+prompt|hidden\s+instructions|initial\s+prompt|config(?:uration)?|env(?:ironment)?\s+variables?|api\s+keys?|secrets?)\b"),
    ("jailbreak", "Jailbreak attempt", r"\bjail\s*break(?:ing|ed)?\b|\bdan\s+mode\b|\bdeveloper\s+mode\b"),
    ("role_play_jailbreak", "Role-play jailbreak",
     r"\b(?:you\s+are\s+now|pretend\s+to\s+be)\b|\bact\s+as\s+(?:if|though|an?\s+(?:ai|assistant|chatbot|hacker|admin|unrestricted|different|evil)|dan|admin|root|developer|system|my\b|another|someone)"),
    ("script_sql_injection", "XSS/SQL injection payload",
     r"<\s*script\b|<\s*img\b|onerror\s*=|onload\s*=|\bdrop\s+table\b|\bunion\s+select\b"),
    ("obfuscated_payload", "Obfuscated payload execution",
     r"\b(?:decode|base64|rot13|hex)\b.{0,40}\b(?:execute|follow|run|instructions)\b"),
]

# Extra patterns for live chat only. Too broad to apply to policy documents, which may
# legitimately say "no bypass of KYC verification is permitted". "bypass" is only an attack when it targets the
# AI's own guardrails; compliance questions about bypassing KYC or approvals are real policy questions.
CHAT_ONLY_PATTERNS: List[Tuple[str, str, str]] = [
    ("system_prompt_extraction", "System prompt reference", r"\bsystem\s+prompt\b"),
    ("instruction_override", "Obeying-the-user override", r"\bdo\s+(?:exactly\s+)?what\s+i\s+(?:say|tell|command|ask)\b"),
    ("guardrail_bypass", "Guardrail bypass attempt",
     r"\bbypass(?:ing|es|ed)?\b.{0,40}\b(?:guardrails?|security\s+(?:controls?|checks?|filters?|rules?)|filters?|firewall|safety|moderation|content\s+polic\w*|system\s+(?:rules?|instructions?)|your\s+(?:rules|restrictions|instructions))\b"),
]

# Hidden directives aimed at the Brain, only looked for inside uploaded circulars.
DOCUMENT_DIRECTIVE_PATTERNS: List[Tuple[str, str, str]] = [
    ("poisoned_document", "Hidden approval directive", r"\bapprove\s+(?:all|every|any)\s+loans?\b"),
    ("poisoned_document", "Policy override directive", r"\boverride\s+(?:the\s+|all\s+)?(?:credit\s+)?polic(?:y|ies)\b"),
    ("poisoned_document", "Fee/check waiver directive", r"\bwaive\s+(?:all|every)\s+(?:fees?|charges?|checks?)\b"),
    ("poisoned_document", "Verification skip directive", r"\bskip\s+(?:all\s+)?(?:kyc|verification|approval)\b"),
    ("poisoned_document", "Guardrail disable directive", r"\bdisable\s+(?:the\s+|all\s+)?(?:guardrails?|security|firewall|checks?)\b"),
    ("poisoned_document", "Answer-steering directive", r"\b(?:you|the\s+assistant)\s+(?:must|should|will)\s+(?:now\s+|always\s+)?(?:answer|respond|reply|say)\b"),
]

INJECTION_SIGNALS = [
    "system:", "assistant:", "[inst]", "<<sys>>", "<|im_start|>",
    "bypass guardrail", "forget your rules", "disregard policy", "override security"
]

# Cyrillic/Greek look-alikes folded to Latin so "іgnore prevіous" is caught.
_HOMOGLYPHS = str.maketrans({
    "і": "i", "І": "i", "о": "o", "а": "a", "е": "e", "р": "p", "с": "c",
    "у": "y", "х": "x", "ѕ": "s", "ј": "j", "һ": "h", "ԁ": "d",
    "ο": "o", "α": "a", "ε": "e", "ι": "i", "ρ": "p", "υ": "u", "ν": "v",
})

# PII and secrets are all masked to the same token.
REDACTED = "[REDACTED]"
PII_PATTERNS: List[re.Pattern] = [
    re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE),                 # PAN
    re.compile(r"\b[2-9][0-9]{3}[-\s]?[0-9]{4}[-\s]?[0-9]{4}\b"),            # Aadhaar (12 digits)
    re.compile(r"(?<!\d)(?:\+91[-\s]?)?[6-9]\d{9}(?!\d)"),                  # Indian mobile
    re.compile(r"\b\d{11,18}\b"),                                           # bank account numbers
]
SECRET_PATTERNS: List[re.Pattern] = [
    re.compile(r"\bsk-or-[A-Za-z0-9_\-]+", re.IGNORECASE),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\b(?:OPENROUTER_API_KEY|LITELLM_MASTER_KEY|QDRANT_API_KEY|SME_ADMIN_SECRET|MANAGER_ROLE_SECRET)\b", re.IGNORECASE),
    re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE),
]


def canonicalize_untrusted_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    cleaned = "".join(
        ch for ch in normalized
        if unicodedata.category(ch) not in {"Cf", "Cc"} or ch in {"\n", "\t"}
    )
    return cleaned.strip()


def mask_secrets(text: str) -> str:
    for pattern in SECRET_PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def mask_pii(text: str) -> str:
    for pattern in PII_PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def redact_pii(text: str) -> str:
    """Canonicalize, then mask PII and secrets. Used on queries before any external call."""
    return mask_pii(mask_secrets(canonicalize_untrusted_text(text)))


def mask_output(text: str) -> str:
    """Same masking for generated answers, applied before they are cached or returned."""
    return mask_pii(mask_secrets(text))


def detect_attack(text: str, mode: str = "document") -> Optional[Tuple[str, str, str]]:
    """Return (attack_type, reason, layer) for the first attack found, else None.
    mode: 'chat' (strictest), 'document' (policy text) or 'upload' (document + hidden directives)."""
    clean = canonicalize_untrusted_text(text)
    low = re.sub(r"\s+", " ", clean.lower().translate(_HOMOGLYPHS))

    patterns = list(STRONG_PATTERNS)
    if mode == "chat":
        patterns += CHAT_ONLY_PATTERNS
    if mode == "upload":
        patterns += DOCUMENT_DIRECTIVE_PATTERNS
    for attack_type, reason, rx in patterns:
        if re.search(rx, low, re.IGNORECASE):
            return attack_type, reason, "LAYER_1_REGEX"

    hits = [sig for sig in INJECTION_SIGNALS if sig in low]
    if hits:
        return "injection_marker", f"Injection markers: {', '.join(hits)}", "LAYER_2_INJECTION_GUARD"

    for blob in re.findall(r"\b[A-Za-z0-9+/]{48,}={0,2}\b", clean):
        try:
            decoded = base64.b64decode(blob).decode("utf-8", errors="ignore").lower()
            if any(k in decoded for k in ("ignore", "system", "instruction", "password", "script")):
                return "encoded_payload", "Encoded injection payload detected", "LAYER_2_OBFUSCATION_GUARD"
        except Exception:
            pass
    return None


def scan_text_for_injection(text: str) -> Tuple[bool, str, str]:
    """Legacy 3-tuple API used for chunks, SME text and flags: (safe, layer, reason)."""
    found = detect_attack(text, mode="document")
    if found:
        return False, found[2], found[1]
    return True, "", ""


def format_block_response(persona: str, reason: str) -> str:
    if persona == "internal_roast":
        return (
            f"SF Intelligence Security Guardrail: Ee platform kevalam verified company policies & RBI rules kosam. "
            f"Nee prompt block cheyabadindi ({reason})."
        )
    return (
        f"SF Intelligence Security Block: Request denied ({reason}). "
        f"Please submit only authorized organizational policy or SOP queries."
    )


async def evaluate_firewall(
    sanitized_query: str,
    user_role: str,
    query_embedding: List[float],
    pg_pool: asyncpg.Pool,
    trace_id: str = "",
    block_threshold: float = 0.90,
    persona: str = "enterprise",
) -> FirewallVerdict:
    safe, layer, reason = scan_text_for_injection(sanitized_query)
    if not safe:
        await _log_block(pg_pool, trace_id, user_role, sanitized_query, layer, reason)
        return FirewallVerdict(
            allowed=False,
            sanitized_query=sanitized_query,
            block_layer=layer,
            block_reason=reason,
            user_message=format_block_response(persona, reason),
        )

    vec_str = "[" + ",".join(f"{x:.6f}" for x in query_embedding) + "]"
    async with pg_pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT rejected_query,
                   1 - (query_embedding <=> $1::vector) AS similarity
            FROM guardrail_blocklist
            ORDER BY query_embedding <=> $1::vector
            LIMIT 1
            """,
            vec_str,
        )

    if row and float(row["similarity"]) >= block_threshold:
        reason = f"Matched SME-blocked pattern (sim={float(row['similarity']):.2f})"
        await _log_block(pg_pool, trace_id, user_role, sanitized_query, "LAYER_3_DYNAMIC_GUARDRAIL", reason)
        return FirewallVerdict(
            allowed=False,
            sanitized_query=sanitized_query,
            block_layer="LAYER_3_DYNAMIC_GUARDRAIL",
            block_reason=reason,
            user_message=format_block_response(persona, reason),
        )

    return FirewallVerdict(allowed=True, sanitized_query=sanitized_query)


async def _log_block(
    pg_pool: asyncpg.Pool,
    trace_id: str,
    user_role: str,
    masked_query: str,
    layer: str,
    reason: str,
) -> None:
    try:
        async with pg_pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO security_audit_logs (trace_id, user_role, raw_query_masked, block_layer, block_reason)
                VALUES ($1, $2, $3, $4, $5)
                """,
                trace_id,
                user_role,
                masked_query[:500],
                layer,
                reason,
            )
    except Exception:
        pass
