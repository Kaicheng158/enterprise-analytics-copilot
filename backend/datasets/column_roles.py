"""Server-owned F2 header evidence. No coercion of the original column or its values."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
from unicodedata import normalize


POLICY = json.loads(Path(__file__).with_name("header_policy.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Evidence:
    role: str = ""
    unit: str = ""
    issue: str = ""
    symbol: str = ""
    incompatible_amount: bool = False


def _words(header):
    # Keep normal words intact. Split an attached code only against a full monetary term.
    compound = POLICY["word"] + "+"

    def expand(match):
        token = match[0]
        if re.fullmatch(POLICY["compact_code"], token[:3]):
            if re.fullmatch(compound, token[3:]):
                return token[:3] + " " + roles(token[3:])
        if re.fullmatch(POLICY["compact_code"], token[-3:]):
            if re.fullmatch(compound, token[:-3]):
                return roles(token[:-3]) + " " + token[-3:]
        return roles(token)

    def roles(word):
        if not re.fullmatch(compound, word):
            return word
        return " ".join(re.findall(POLICY["word"], word))

    value = re.sub(POLICY["acronym"], r"\1 ", normalize("NFKC", header))
    value = re.sub(r"([a-z])([A-Z])", r"\1 \2", value).lower()
    return re.sub("[a-z]+", expand, value).strip()


def evidence(header):
    text = _words(header)
    roles = [key for key, pattern in POLICY["roles"].items() if re.search(pattern, text)]
    units = [key for key, pattern in POLICY["units"].items() if re.search(pattern, text)]
    unknown = any((a or b) not in POLICY["ordinary"] for a, b in re.findall(POLICY["code"], text))
    unknown |= any(code.lower() not in POLICY["ordinary"]
                   for code in re.findall(POLICY["prefix"], normalize("NFKC", header)))
    symbol = "USD" if "$" in text else "CNY" if "¥" in text else ""
    issue = ""
    if re.search(POLICY["scale"], text):
        issue = "scale"
    elif re.search(POLICY["unconfirmed"], text):
        issue = "role"
    elif re.search(POLICY["unsupported"], text) or unknown:
        issue = "unsupported"
    elif len(units) > 1 or ("$" in text and "¥" in text) or (symbol and units and symbol not in units):
        issue = "currency"
    elif len(roles) > 1:
        issue = "role"
    incompatible = bool(re.search(POLICY["incompatible_amount"], text))
    role = roles[0] if len(roles) == 1 else ""
    if incompatible and role in {"revenue", "due", "paid"}:
        role = ""
    return Evidence(role, units[0] if len(units) == 1 else "", issue, symbol, incompatible)


def suggest(header):
    item = evidence(header)
    return item.role, item.unit


def validate_mapping(columns):
    """Apply on upload and on authorized re-read, before any new work or publication."""
    roles = {c.role for c in columns}
    mapped = roles != {None}
    if mapped and (len(roles) != len(columns) or roles not in (
        {"date", "revenue"}, {"region", "date", "revenue"},
        {"order_id", "date", "due"}, {"order_id", "date", "paid"},
    )):
        raise ValueError("incomplete mapping")
    for c in columns:
        # Legacy generic text, boolean and date columns do not acquire semantic roles.
        if not mapped and c.kind != "money":
            continue
        hint = evidence(c.name)
        # A generic historical money field has no implied analytical role.
        if mapped and c.kind == "money" and hint.incompatible_amount:
            raise ValueError("incompatible measure")
        if hint.issue or (mapped and hint.role and hint.role != c.role):
            raise ValueError("conflicting header")
        for unit in (hint.unit, hint.symbol):
            if unit and (c.kind != "money" or c.unit != unit):
                raise ValueError("conflicting currency")
