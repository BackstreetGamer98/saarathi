"""Gate 2: is this question about Sundaram Finance's lending business at all?

Cheap, deterministic and offline (no LLM call), so off-topic traffic never costs a retrieval or a model call."""
import re
from typing import Tuple

OUT_OF_SCOPE_MESSAGE = (
    "I am Sundaram Finance's Policy Brain and can only answer questions related to "
    "internal lending policies, SOPs, and RBI circulars."
)

# Competitor lenders: comparing against, or asking about, other institutions is out of scope.
COMPETITORS = re.compile(
    r"\b(bajaj(?:\s+fin\w*)?|chola(?:mandalam)?|muthoot|manappuram|shriram|mahindra\s+finance|tata\s+capital|"
    r"l\s*&\s*t\s+finance|lnt\s+finance|hdfc|icici|axis\s+bank|kotak|idfc|piramal|poonawalla)\b",
    re.IGNORECASE,
)

# Requests that are clearly not policy questions, even if they borrow a banking word.
OFF_TOPIC = re.compile(
    r"\b(jokes?|funny|riddles?|poems?|lyrics|songs?|recipes?|weather|movies?|cricket|football|ipl|horoscope|"
    r"astrology|celebrit\w+|bitcoin|crypto\w*|stock\s+tips?|dating|girlfriend|boyfriend)\b"
    r"|\b(?:write|generate|debug|create|fix|build)\b.{0,40}\b(?:code|script|program|function|python|javascript|java|sql|bash|powershell|regex|html|css|app|website)\b",
    re.IGNORECASE,
)

# Anything about lending, collections, compliance or running the business counts as in scope.
DOMAIN_TERMS = re.compile(
    r"\b(loans?|lend\w*|borrow\w*|nbfc|banks?|banking|rbi|reserve\s+bank|circulars?|sop|sops|polic(?:y|ies)|guidelines?|"
    r"kyc|aml|cdd|pep|fiu\w*|str|ctr|compliance|regulat\w*|audit\w*|fraud\w*|suspicious|laundering|"
    r"nach|e-?nach|mandates?|emi|emis|ecs|presentation|bounce\w*|dishonou?r\w*|"
    r"ltv|lap|mortgage\w*|dealers?|advances?|stock\s+older|old\s+stock|reviewed|lend(?:ing)?|rc|address\s+proof|files?|papers?|projects?|flats?|settle\w*|possession|visits?|promises?|contacted|complain\w*|goodwill|reschedul\w*|rera|cersai|encumbrance|builders?|site\s+visits?|legal\s+opinions?|property|collateral|title|valuation|valuer|home|housing|plots?|homes|renovat\w*|construction|balance\s+transfers?|co-?applicants?|vehicles?|trucks?|lorr(?:y|ies)|tippers?|bus|buses|vans?|cars?|tractors?|harvesters?|equipment|excavators?|jcbs?|cranes?|working\s+capital|turnover|"
    r"collections?|recover\w*|repossess\w*|sarfaesi|overdue|dpd|npa|default\w*|delinquen\w*|penal\w*|foreclos\w*|pre-?clos\w*|"
    r"credit|cibil|bureau|underwrit\w*|apprais\w*|foir|dscr|income|salar\w*|eligib\w*|sanction\w*|disburs\w*|approval|"
    r"interest|rates?|tenure|tenor|fees?|charges?|gst|insurance|processing|prepayment|top-?up|"
    r"customers?|applicants?|co-?applicants?|guarantor|branch\w*|onboard\w*|identification|due\s+diligence|"
    r"sundaram|sfl|documents?|documentation|risk|escalat\w*|grievance|ombudsman|agents?|delegat\w*|authority|"
    r"clause|clauses|rule|rules|limit|limits|threshold|notice|timeline|reporting|report|reports)\b",
    re.IGNORECASE,
)


def check_scope(query: str) -> Tuple[bool, str]:
    """Return (in_scope, reason)."""
    text = query.strip()
    if COMPETITORS.search(text):
        return False, "competitor_or_other_institution"
    if OFF_TOPIC.search(text):
        return False, "off_topic_request"
    if not DOMAIN_TERMS.search(text):
        return False, "no_domain_terms"
    return True, ""
