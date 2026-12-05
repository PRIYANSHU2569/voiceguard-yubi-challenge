from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SensitiveSpan:
    entity_type: str
    start: int
    end: int
    value: str


_EMAIL = re.compile(r"(?<![\w.+-])[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}(?![\w-])", re.I)
_PAN = re.compile(r"(?<![A-Z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Z0-9])", re.I)
_AADHAAR_FORMATTED = re.compile(r"(?<!\d)\d{4}[ -]\d{4}[ -]\d{4}(?!\d)")
_DIGITS = re.compile(r"(?<!\d)(?:\+?91[ -]?)?(?:0[ -]?)?[6-9](?:[ -]?\d){9}(?!\d)")
_LONG_NUMBER = re.compile(r"(?<!\d)\d{8,18}(?!\d)")
_PHONE_CONTEXT = re.compile(r"\b(?:mobile|phone|contact|call|telephone)(?:\s+(?:number|no\.?))?\b", re.I)
_AADHAAR_CONTEXT = re.compile(r"\b(?:aadhaar|aadhar|uidai)\b", re.I)
_ACCOUNT_CONTEXT = re.compile(r"\b(?:bank\s+)?account(?:\s+(?:number|no\.?|#))?|\ba/c\b", re.I)


def _has_context(text: str, start: int, end: int, pattern: re.Pattern[str], radius: int = 48) -> bool:
    left, right = max(0, start - radius), min(len(text), end + radius)
    prefix = text[left:start]
    suffix = text[end:right]
    for boundary in ".!?;\n":
        prefix = prefix.rsplit(boundary, 1)[-1]
        suffix = suffix.split(boundary, 1)[0]
    return pattern.search(prefix + " " + suffix) is not None


def detect_pii(text: str) -> tuple[SensitiveSpan, ...]:
    """Find high-confidence PII spans; numeric candidates require format or nearby context."""
    if not isinstance(text, str) or not text:
        return ()

    candidates: list[SensitiveSpan] = []
    for entity_type, pattern in (("EMAIL", _EMAIL), ("PAN", _PAN), ("AADHAAR", _AADHAAR_FORMATTED)):
        candidates.extend(
            SensitiveSpan(entity_type, match.start(), match.end(), match.group())
            for match in pattern.finditer(text)
        )

    for match in _DIGITS.finditer(text):
        candidate = match.group()
        has_india_prefix = re.match(r"^\+?91\b", candidate) is not None
        formatted = bool(re.search(r"[ -]", candidate))
        if has_india_prefix or (formatted and _has_context(text, match.start(), match.end(), _PHONE_CONTEXT)):
            candidates.append(SensitiveSpan("INDIAN_MOBILE", match.start(), match.end(), candidate))
        elif _has_context(text, match.start(), match.end(), _PHONE_CONTEXT):
            candidates.append(SensitiveSpan("INDIAN_MOBILE", match.start(), match.end(), candidate))

    for match in _LONG_NUMBER.finditer(text):
        if _has_context(text, match.start(), match.end(), _AADHAAR_CONTEXT):
            candidates.append(SensitiveSpan("AADHAAR", match.start(), match.end(), match.group()))
        elif _has_context(text, match.start(), match.end(), _ACCOUNT_CONTEXT):
            candidates.append(SensitiveSpan("ACCOUNT_NUMBER", match.start(), match.end(), match.group()))

    # Keep overlapping matches once, favoring the more specific identifier classification.
    priority = {"PAN": 0, "AADHAAR": 1, "ACCOUNT_NUMBER": 2, "INDIAN_MOBILE": 3, "EMAIL": 4}
    selected: list[SensitiveSpan] = []
    for candidate in sorted(candidates, key=lambda span: (span.start, priority[span.entity_type], -span.end)):
        if selected and candidate.start < selected[-1].end:
            if priority[candidate.entity_type] < priority[selected[-1].entity_type]:
                selected[-1] = candidate
            continue
        selected.append(candidate)
    return tuple(selected)


def redact_pii(text: str, replacement: str = "[REDACTED:{entity_type}]") -> str:
    """Replace detected PII spans while preserving surrounding text."""
    spans = detect_pii(text)
    for span in reversed(spans):
        text = text[: span.start] + replacement.format(entity_type=span.entity_type) + text[span.end :]
    return text


def safe_evidence(text: str, start: int, end: int, limit: int = 180) -> str:
    """Return a short excerpt with every recognized PII span removed from its source turn."""
    left = max(0, min(start, len(text)) - limit // 2)
    right = min(len(text), max(end, start) + limit // 2)
    spans = [span for span in detect_pii(text) if span.start < right and span.end > left]
    excerpt = text[left:right]
    for span in reversed(spans):
        excerpt = (
            excerpt[: span.start - left]
            + f"[REDACTED:{span.entity_type}]"
            + excerpt[span.end - left :]
        )
    excerpt = " ".join(excerpt.split())
    if len(excerpt) > limit:
        excerpt = excerpt[: limit - 1].rstrip() + "…"
    return excerpt
