"""Ingestion-time redaction (spec §7).

These identifiers are present in Form 26 and lawfully published, but carry no
product value and real liability. Strip them BEFORE the database write, not
before display -- a redacted DB cannot leak what it never stored.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

MASK = "[REDACTED:{rule}]"


@dataclass(frozen=True)
class Rule:
    name: str
    pattern: re.Pattern[str]
    note: str


# Ordered specific -> broad. BANK_ACCOUNT's bare digit-run is the greediest
# pattern, so it runs last or it mislabels phone and Aadhaar hits.
RULES: tuple[Rule, ...] = (
    Rule("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "Permanent Account Number"),
    Rule("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"), "bank branch code"),
    Rule(
        "VEHICLE_REG",
        re.compile(r"\b[A-Z]{2}[ -]?\d{1,2}[ -]?[A-Z]{1,3}[ -]?\d{1,4}\b"),
        "state vehicle registration",
    ),
    Rule("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), "contact email"),
    Rule("PHONE", re.compile(r"(?:\+91[ -]?)?(?<!\d)[6-9]\d{9}(?!\d)"), "mobile number"),
    Rule("AADHAAR", re.compile(r"(?<!\d)[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?!\d)"), "UID"),
    Rule(
        "ADDRESS",
        re.compile(
            r"\b(?:plot|survey|s\.?\s?no|block|flat|house|h\.?\s?no|door|khasra|khata|ward\s+no)"
            r"\.?\s*(?:no\.?|number)?\s*[:\-]?\s*[\w/\-]+",
            re.IGNORECASE,
        ),
        "residential address -- keep constituency/village only",
    ),
    Rule(
        "BANK_ACCOUNT",
        re.compile(
            r"(?:a/?c|acct|account|khata)\.?\s*(?:no\.?|number|#)?\s*[:\-]?\s*\d[\d ,/-]{6,}"
            # Bare digit runs start at 11: a 9-10 digit run is far more often a
            # rupee value, and silently masking asset values destroys the
            # financials this project exists to serve. Structured account
            # fields are caught by DROP_FIELDS instead.
            r"|(?<![\d.])\d{11,18}(?![\d.])",
            re.IGNORECASE,
        ),
        "account / deposit serial number",
    ),
)

# A bare postal code is deliberately NOT a rule. §7 protects the residential
# address, and every 6-digit number is not an address: LGD body codes, census
# codes and resource ids all match that shape, and masking them destroys join
# keys. Address context is caught by the ADDRESS rule instead.

# Predicates whose values are structured public identifiers, not free text.
# Facts under these names skip text redaction -- a code is not prose and
# scanning it can only produce false positives.
IDENTIFIER_PREDICATES: frozenset[str] = frozenset(
    {
        "lgd_local_body_code", "lgd_local_body_type", "lgd_village_code",
        "lgd_panchayat_code", "lgd_district_code", "lgd_state_code",
        "census_code", "constituency_number", "polling_station_count",
        "ogd_resource_id", "content_sha256",
    }
)


# Structured fields dropped wholesale -- never mapped to a column.
DROP_FIELDS: frozenset[str] = frozenset(
    {
        "pan", "pan_no", "pan_number",
        "aadhaar", "aadhar", "uid",
        "bank_account", "account_no", "account_number",
        "branch", "branch_name", "bank_branch",
        "deposit_serial", "serial_no", "policy_no",
        "vehicle_registration", "registration_no", "vehicle_no",
        "address", "residential_address", "permanent_address", "correspondence_address",
        "pincode", "pin_code",
        "phone", "mobile", "email",
    }
)


@dataclass
class RedactionResult:
    text: str
    hits: Counter[str] = field(default_factory=Counter)

    @property
    def redacted(self) -> bool:
        return bool(self.hits)


def redact_text(text: str | None) -> RedactionResult:
    """Mask every §7 identifier in a free-text line."""
    if not text:
        return RedactionResult(text or "")

    out = text
    hits: Counter[str] = Counter()
    for rule in RULES:
        out, n = rule.pattern.subn(MASK.format(rule=rule.name), out)
        if n:
            hits[rule.name] += n
    return RedactionResult(out, hits)


def redact_record(record: dict[str, object]) -> tuple[dict[str, object], Counter[str]]:
    """Drop banned keys, mask string values. Use on every extracted row."""
    clean: dict[str, object] = {}
    hits: Counter[str] = Counter()

    for key, value in record.items():
        if key.lower() in DROP_FIELDS:
            hits[f"FIELD_DROPPED:{key}"] += 1
            continue
        if isinstance(value, str):
            result = redact_text(value)
            clean[key] = result.text
            hits.update(result.hits)
        else:
            clean[key] = value

    return clean, hits


def assert_clean(text: str | None, *, where: str = "") -> None:
    """Publication-gate assertion. Raises if an identifier survived."""
    result = redact_text(text)
    if result.redacted:
        raise ValueError(f"unredacted identifiers {dict(result.hits)} in {where or 'value'}")
