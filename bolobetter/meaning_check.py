"""Deterministic Hindi/Hinglish normalization and meaning-change classification (Phase 8).

Distinguishes harmless orthographic/numeral variants (e.g. तीन/3, नदियाँ/नदियां)
from potentially meaning-changing mismatches (₹15,000/₹50,000, जनवरी/फरवरी,
नहीं करना/करना) while preserving real ASR timestamps and never claiming
pronunciation correctness from ASR alone.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from .alignment import AlignedToken, AlignmentResult
from .normalization import normalize_unicode_text

MeaningSeverity = Literal["critical", "warning", "low"]
MeaningCategory = Literal[
    "numeric_currency_mismatch",
    "date_mismatch",
    "negation_mismatch",
    "orthographic_variant",
    "lexical_wording_change",
]

HONEST_LIMITATIONS = (
    "Deterministic rules cover curated Hindi/Hinglish numerals, currency amounts, "
    "months/dates, negation words, and Devanagari orthographic variants. "
    "ASR word mismatches alone never prove pronunciation correctness or error; "
    "complex idioms and multi-word paraphrasing require human listening."
)

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_NUKTA_RE = re.compile(r"\u093c")
_NUMERIC_TOKEN_RE = re.compile(r"^\d+(?:\.\d+)?$")
_DATE_SLASH_RE = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{2,4}))?$")
_YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")

_CURRENCY_MARKERS = {"₹", "rs", "rs.", "inr", "रुपये", "रुपए", "रुपया", "rupee", "rupees"}

_NEGATION_TOKENS = frozenset(
    {
        "नहीं",
        "नही",
        "ना",
        "मत",
        "बिना",
        "बगैर",
        "no",
        "not",
        "never",
        "none",
        "nahi",
        "nahin",
        "mat",
        "bina",
        "don't",
        "dont",
        "doesn't",
        "doesnt",
        "didn't",
        "didnt",
        "won't",
        "wont",
        "can't",
        "cant",
        "cannot",
    }
)

_MONTH_MAP: Dict[str, Tuple[int, str]] = {
    "जनवरी": (1, "January"),
    "january": (1, "January"),
    "jan": (1, "January"),
    "फरवरी": (2, "February"),
    "फ़रवरी": (2, "February"),
    "february": (2, "February"),
    "feb": (2, "February"),
    "मार्च": (3, "March"),
    "march": (3, "March"),
    "mar": (3, "March"),
    "अप्रैल": (4, "April"),
    "april": (4, "April"),
    "apr": (4, "April"),
    "मई": (5, "May"),
    "may": (5, "May"),
    "जून": (6, "June"),
    "june": (6, "June"),
    "jun": (6, "June"),
    "जुलाई": (7, "July"),
    "july": (7, "July"),
    "jul": (7, "July"),
    "अगस्त": (8, "August"),
    "august": (8, "August"),
    "aug": (8, "August"),
    "सितंबर": (9, "September"),
    "सितम्बर": (9, "September"),
    "september": (9, "September"),
    "sep": (9, "September"),
    "sept": (9, "September"),
    "अक्टूबर": (10, "October"),
    "अक्तूबर": (10, "October"),
    "october": (10, "October"),
    "oct": (10, "October"),
    "नवंबर": (11, "November"),
    "नवम्बर": (11, "November"),
    "november": (11, "November"),
    "nov": (11, "November"),
    "दिसंबर": (12, "December"),
    "दिसम्बर": (12, "December"),
    "december": (12, "December"),
    "dec": (12, "December"),
}

_NUMBER_WORDS: Dict[str, float] = {
    "शून्य": 0,
    "जीरो": 0,
    "zero": 0,
    "एक": 1,
    "one": 1,
    "ek": 1,
    "दो": 2,
    "two": 2,
    "do": 2,
    "तीन": 3,
    "three": 3,
    "teen": 3,
    "चार": 4,
    "four": 4,
    "char": 4,
    "पांच": 5,
    "पाँच": 5,
    "five": 5,
    "paanch": 5,
    "छह": 6,
    "छः": 6,
    "six": 6,
    "chhah": 6,
    "सात": 7,
    "seven": 7,
    "saat": 7,
    "आठ": 8,
    "eight": 8,
    "aath": 8,
    "नौ": 9,
    "nine": 9,
    "nau": 9,
    "दस": 10,
    "ten": 10,
    "das": 10,
    "ग्यारह": 11,
    "eleven": 11,
    "बारह": 12,
    "twelve": 12,
    "तेरह": 13,
    "thirteen": 13,
    "चौदह": 14,
    "fourteen": 14,
    "पंद्रह": 15,
    "पन्द्रह": 15,
    "fifteen": 15,
    "सोलह": 16,
    "sixteen": 16,
    "सत्रह": 17,
    "seventeen": 17,
    "अठारह": 18,
    "eighteen": 18,
    "उन्नीस": 19,
    "nineteen": 19,
    "बीस": 20,
    "twenty": 20,
    "पच्चीस": 25,
    "तीस": 30,
    "thirty": 30,
    "चालीस": 40,
    "forty": 40,
    "पचास": 50,
    "fifty": 50,
    "साठ": 60,
    "sixty": 60,
    "सत्तर": 70,
    "seventy": 70,
    "अस्सी": 80,
    "eighty": 80,
    "नब्बे": 90,
    "ninety": 90,
    "सौ": 100,
    "hundred": 100,
    "हजार": 1000,
    "हज़ार": 1000,
    "thousand": 1000,
    "hazaar": 1000,
    "लाख": 100000,
    "lakh": 100000,
    "करोड़": 10000000,
    "करोड": 10000000,
    "crore": 10000000,
}


@dataclass(frozen=True)
class NumericParse:
    value: Optional[float]
    has_currency: bool
    canonical: Optional[str]


def _clean_token(raw: Optional[str]) -> str:
    if not raw:
        return ""
    text = normalize_unicode_text(str(raw)).strip()
    text = text.translate(_DEVANAGARI_DIGITS)
    return text.strip(" \t\r\n.,।॥?!;:\"'()[]{}")


def parse_numeric_currency(raw: Optional[str]) -> NumericParse:
    """Parse Hindi/Hinglish digits, number words, and currency tokens."""
    cleaned = _clean_token(raw)
    if not cleaned:
        return NumericParse(value=None, has_currency=False, canonical=None)

    lowered = cleaned.lower()
    has_currency = "₹" in lowered
    stripped = lowered.replace("₹", "").replace(",", "").strip()
    for marker in ("rs.", "rs", "inr", "रुपये", "रुपए", "रुपया", "rupees", "rupee"):
        if stripped.startswith(marker):
            has_currency = True
            stripped = stripped[len(marker) :].strip()
        if stripped.endswith(marker):
            has_currency = True
            stripped = stripped[: -len(marker)].strip()

    if not stripped:
        return NumericParse(value=None, has_currency=has_currency, canonical=None)

    if _NUMERIC_TOKEN_RE.match(stripped):
        val = float(stripped)
        canon = str(int(val)) if val.is_integer() else f"{val:g}"
        return NumericParse(value=val, has_currency=has_currency, canonical=canon)

    if stripped in _NUMBER_WORDS:
        val = float(_NUMBER_WORDS[stripped])
        canon = str(int(val)) if val.is_integer() else f"{val:g}"
        return NumericParse(value=val, has_currency=has_currency, canonical=canon)

    nukta_stripped = _NUKTA_RE.sub("", stripped)
    if nukta_stripped in _NUMBER_WORDS:
        val = float(_NUMBER_WORDS[nukta_stripped])
        canon = str(int(val)) if val.is_integer() else f"{val:g}"
        return NumericParse(value=val, has_currency=has_currency, canonical=canon)

    return NumericParse(value=None, has_currency=has_currency, canonical=None)


def parse_date_token(raw: Optional[str]) -> Optional[str]:
    """Return canonical month/date key if token represents a calendar month, date, or year."""
    cleaned = _clean_token(raw).lower()
    if not cleaned:
        return None
    if cleaned in _MONTH_MAP:
        num, name = _MONTH_MAP[cleaned]
        return f"month:{num:02d}:{name}"
    nukta_stripped = _NUKTA_RE.sub("", cleaned)
    if nukta_stripped in _MONTH_MAP:
        num, name = _MONTH_MAP[nukta_stripped]
        return f"month:{num:02d}:{name}"
    m = _DATE_SLASH_RE.match(cleaned)
    if m:
        d, mo, yr = int(m.group(1)), int(m.group(2)), m.group(3) or ""
        return f"date:{d:02d}-{mo:02d}" + (f"-{yr}" if yr else "")
    if _YEAR_RE.match(cleaned):
        return f"year:{cleaned}"
    return None


def is_negation_token(raw: Optional[str]) -> bool:
    cleaned = _clean_token(raw).lower()
    if not cleaned:
        return False
    return cleaned in _NEGATION_TOKENS or _NUKTA_RE.sub("", cleaned) in _NEGATION_TOKENS


def orthographic_signature(raw: Optional[str]) -> Optional[str]:
    """Canonical signature for harmless orthographic/numeral/script variants."""
    cleaned = _clean_token(raw)
    if not cleaned:
        return None

    date_key = parse_date_token(cleaned)
    if date_key is not None:
        return date_key

    num = parse_numeric_currency(cleaned)
    if num.canonical is not None:
        return f"num:{num.canonical}"

    base = unicodedata.normalize("NFC", cleaned).lower()
    base = _NUKTA_RE.sub("", base)
    base = base.replace("\u0901", "\u0902")  # chandrabindu -> anusvara (नदियाँ == नदियां)
    return f"ortho:{base}"


@dataclass(frozen=True)
class DeterministicMeaningFinding:
    """Deterministic classification for a single alignment mismatch."""

    issue_index: int
    intended: Optional[str]
    observed: Optional[str]
    severity: MeaningSeverity
    category: MeaningCategory
    reason: str
    context_recommended: bool

    def to_dict(self) -> Dict[str, object]:
        return {
            "issue_index": self.issue_index,
            "intended": self.intended,
            "observed": self.observed,
            "severity": self.severity,
            "category": self.category,
            "reason": self.reason,
            "context_recommended": self.context_recommended,
        }


def classify_issue_meaning(
    issue: AlignedToken,
    *,
    issue_index: int = 0,
) -> DeterministicMeaningFinding:
    """Classify one aligned mismatch deterministically without calling any LLM."""
    intended = issue.intended
    observed = issue.observed

    intended_neg = is_negation_token(intended)
    observed_neg = is_negation_token(observed)
    if intended_neg != observed_neg:
        if intended_neg and not observed:
            reason = f"Negation '{intended}' was omitted in the transcript; polarity may reverse."
        elif observed_neg and not intended:
            reason = f"Negation '{observed}' appeared in the transcript; polarity may reverse."
        else:
            reason = f"Negation mismatch ('{intended}' vs '{observed}'); meaning may reverse."
        return DeterministicMeaningFinding(
            issue_index=issue_index,
            intended=intended,
            observed=observed,
            severity="critical",
            category="negation_mismatch",
            reason=reason,
            context_recommended=True,
        )

    intended_date = parse_date_token(intended)
    observed_date = parse_date_token(observed)
    if intended_date is not None or observed_date is not None:
        if intended_date is not None and intended_date == observed_date:
            return DeterministicMeaningFinding(
                issue_index=issue_index,
                intended=intended,
                observed=observed,
                severity="low",
                category="orthographic_variant",
                reason=f"Same calendar reference across scripts ('{intended}' vs '{observed}').",
                context_recommended=False,
            )
        return DeterministicMeaningFinding(
            issue_index=issue_index,
            intended=intended,
            observed=observed,
            severity="critical",
            category="date_mismatch",
            reason=f"Date or month changed ('{intended or 'Missing'}' vs '{observed or 'Omitted'}'); verify the recording.",
            context_recommended=True,
        )

    intended_num = parse_numeric_currency(intended)
    observed_num = parse_numeric_currency(observed)
    if intended_num.canonical is not None or observed_num.canonical is not None:
        if intended_num.canonical is not None and intended_num.canonical == observed_num.canonical:
            return DeterministicMeaningFinding(
                issue_index=issue_index,
                intended=intended,
                observed=observed,
                severity="low",
                category="orthographic_variant",
                reason=f"Same numeric value written differently ('{intended}' vs '{observed}').",
                context_recommended=False,
            )
        kind_label = "Currency/number" if (intended_num.has_currency or observed_num.has_currency) else "Numeric"
        return DeterministicMeaningFinding(
            issue_index=issue_index,
            intended=intended,
            observed=observed,
            severity="critical",
            category="numeric_currency_mismatch",
            reason=f"{kind_label} magnitude changed ('{intended or 'Missing'}' vs '{observed or 'Omitted'}'); check audio carefully.",
            context_recommended=True,
        )

    sig_intended = orthographic_signature(intended)
    sig_observed = orthographic_signature(observed)
    if sig_intended is not None and sig_intended == sig_observed:
        return DeterministicMeaningFinding(
            issue_index=issue_index,
            intended=intended,
            observed=observed,
            severity="low",
            category="orthographic_variant",
            reason=f"Harmless Devanagari orthographic variant ('{intended}' vs '{observed}'); same spoken form likely.",
            context_recommended=False,
        )

    return DeterministicMeaningFinding(
        issue_index=issue_index,
        intended=intended,
        observed=observed,
        severity="warning",
        category="lexical_wording_change",
        reason=f"Wording difference ('{intended or 'Extra'}' vs '{observed or 'Missing'}'); listen in context to confirm.",
        context_recommended=True,
    )


def assess_alignment_meaning(
    alignment: AlignmentResult,
    *,
    prism_advisories: Optional[Sequence[Dict[str, object]]] = None,
    prism_enabled: bool = False,
) -> Dict[str, object]:
    """Build deterministic meaning assessment + receipt summary, with optional Prism precedence."""
    prism_by_idx: Dict[int, Dict[str, object]] = {
        int(entry["issue_index"]): entry
        for entry in (prism_advisories or [])
        if isinstance(entry, dict) and "issue_index" in entry
    }

    assessed_items: List[Dict[str, object]] = []
    critical_count = 0
    warning_count = 0
    harmless_count = 0

    for idx, issue in enumerate(alignment.potential_issues):
        det = classify_issue_meaning(issue, issue_index=idx)
        prism = prism_by_idx.get(idx)
        final_severity: MeaningSeverity = det.severity
        precedence_applied = False

        if prism is not None and det.severity == "critical":
            prism_choice = str(prism.get("choice", ""))
            if prism_choice != "critical_meaning_change":
                precedence_applied = True

        if final_severity == "critical":
            critical_count += 1
        elif final_severity == "warning":
            warning_count += 1
        else:
            harmless_count += 1

        entry: Dict[str, object] = {
            **det.to_dict(),
            "final_severity": final_severity,
            "precedence_applied": precedence_applied,
            "start": issue.start,
            "end": issue.end,
            "nearest_spoken_anchor": issue.nearest_spoken_anchor,
            "prism": prism,
        }
        assessed_items.append(entry)

    return {
        "items": assessed_items,
        "summary": {
            "total_issues": len(assessed_items),
            "critical_count": critical_count,
            "warning_count": warning_count,
            "harmless_count": harmless_count,
            "prism_enabled": prism_enabled,
            "prism_advisory_count": len(prism_by_idx),
            "auto_correction_applied": False,
        },
        "honest_limitations": HONEST_LIMITATIONS,
    }
