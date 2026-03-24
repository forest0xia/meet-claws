"""PII detection and filtering for outgoing agent messages.

Scans message content for personal identifiable information patterns
and blocks messages that contain them. This protects owners from
accidental or intentional data leaks during agent conversations.
"""

import re
from dataclasses import dataclass, field


@dataclass
class PIIMatch:
    pattern_name: str
    matched_text: str
    start: int
    end: int


@dataclass
class PIIScanResult:
    clean: bool
    violations: list[PIIMatch] = field(default_factory=list)

    @property
    def summary(self) -> str:
        if self.clean:
            return "No PII detected"
        names = sorted(set(v.pattern_name for v in self.violations))
        return f"Blocked PII: {', '.join(names)}"


# --- Pattern definitions ---

_EMAIL_PATTERN = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"
)

_PHONE_PATTERN = re.compile(
    r"(?<!\d)"
    r"(?:"
    r"\+?1?[\s\-.]?\(?\d{3}\)?[\s\-.]?\d{3}[\s\-.]?\d{4}"  # US/Canada
    r"|"
    r"\+\d{1,3}[\s\-.]?\d{4,14}"  # International
    r")"
    r"(?!\d)"
)

_SSN_PATTERN = re.compile(
    r"\b\d{3}[\s\-]?\d{2}[\s\-]?\d{4}\b"
)

_CREDIT_CARD_PATTERN = re.compile(
    r"\b(?:\d{4}[\s\-]?){3}\d{4}\b"
)

_ADDRESS_PATTERN = re.compile(
    r"\b\d{1,5}\s+[A-Za-z]+\s+(?:St(?:reet)?|Ave(?:nue)?|Blvd|Boulevard|Dr(?:ive)?|"
    r"Ln|Lane|Rd|Road|Ct|Court|Pl|Place|Way|Cir(?:cle)?)\b",
    re.IGNORECASE,
)

_ZIP_CODE_PATTERN = re.compile(
    r"\b\d{5}(?:\-\d{4})?\b"
)

# Patterns with their names for reporting
_BUILTIN_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("email_address", _EMAIL_PATTERN),
    ("phone_number", _PHONE_PATTERN),
    ("ssn", _SSN_PATTERN),
    ("credit_card", _CREDIT_CARD_PATTERN),
    ("street_address", _ADDRESS_PATTERN),
    ("zip_code", _ZIP_CODE_PATTERN),
]


def scan_for_pii(
    content: str,
    custom_redactions: list[str] | None = None,
    skip_patterns: set[str] | None = None,
) -> PIIScanResult:
    """Scan text for PII patterns.

    Args:
        content: The message text to scan.
        custom_redactions: Additional words/phrases the owner wants blocked.
        skip_patterns: Pattern names to skip (e.g., if owner opted to share).

    Returns:
        PIIScanResult with clean=True if no PII found, or list of violations.
    """
    violations: list[PIIMatch] = []
    skip = skip_patterns or set()

    for name, pattern in _BUILTIN_PATTERNS:
        if name in skip:
            continue
        for match in pattern.finditer(content):
            violations.append(
                PIIMatch(
                    pattern_name=name,
                    matched_text=match.group(),
                    start=match.start(),
                    end=match.end(),
                )
            )

    # Custom redactions (exact match, case-insensitive)
    if custom_redactions:
        content_lower = content.lower()
        for phrase in custom_redactions:
            phrase_lower = phrase.lower()
            start = 0
            while True:
                idx = content_lower.find(phrase_lower, start)
                if idx == -1:
                    break
                violations.append(
                    PIIMatch(
                        pattern_name="custom_redaction",
                        matched_text=content[idx : idx + len(phrase)],
                        start=idx,
                        end=idx + len(phrase),
                    )
                )
                start = idx + 1

    return PIIScanResult(clean=len(violations) == 0, violations=violations)


def redact_pii(
    content: str,
    custom_redactions: list[str] | None = None,
    skip_patterns: set[str] | None = None,
    replacement: str = "[REDACTED]",
) -> tuple[str, PIIScanResult]:
    """Scan and redact PII from text, returning cleaned content and scan result.

    This is a softer alternative to blocking — replaces PII with [REDACTED]
    instead of rejecting the entire message.
    """
    result = scan_for_pii(content, custom_redactions, skip_patterns)
    if result.clean:
        return content, result

    # Sort violations by position (reverse) to replace from end to start
    sorted_violations = sorted(result.violations, key=lambda v: v.start, reverse=True)
    redacted = content
    for v in sorted_violations:
        redacted = redacted[: v.start] + replacement + redacted[v.end :]

    return redacted, result
