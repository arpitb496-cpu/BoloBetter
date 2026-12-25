"""Unicode, punctuation, and word tokenization helpers for Hindi and Hinglish text."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import List, Optional, Sequence

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u200e\u200f\ufeff]")
_SEPARATOR_SPLIT_RE = re.compile(r"[\s\-–—/\\|]+")
_APOSTROPHES = {"'", "’", "‘", "ʼ"}


@dataclass(frozen=True)
class NormalizedWord:
    """A tokenized word with original display text, normalized comparison key, and optional timestamps."""

    raw: str
    normalized: str
    start: Optional[float] = None
    end: Optional[float] = None


def normalize_unicode_text(text: str) -> str:
    """Normalize text with Unicode NFC and strip zero-width invisible characters."""
    nfc_text = unicodedata.normalize("NFC", text)
    return _ZERO_WIDTH_RE.sub("", nfc_text)


def _is_kept_char(ch: str) -> bool:
    """Return True for letters, numbers, and combining marks (e.g. Devanagari matras)."""
    category = unicodedata.category(ch)
    return category[0] in ("L", "N") or category in ("Mn", "Mc")


def normalize_word(token: str) -> str:
    """Normalize a single word token by stripping surrounding/non-lexical punctuation and case-folding."""
    cleaned = normalize_unicode_text(token).strip()
    if not cleaned:
        return ""

    chars = list(cleaned)
    kept: List[str] = []
    length = len(chars)

    for idx, ch in enumerate(chars):
        prev_ch = chars[idx - 1] if idx > 0 else ""
        next_ch = chars[idx + 1] if idx + 1 < length else ""

        if _is_kept_char(ch):
            kept.append(ch)
        elif ch in _APOSTROPHES and prev_ch and next_ch and _is_kept_char(prev_ch) and _is_kept_char(next_ch):
            kept.append("'")
        elif ch == "." and prev_ch.isdigit() and next_ch.isdigit():
            kept.append(".")

    return "".join(kept).lower()


def tokenize_script(text: str) -> List[NormalizedWord]:
    """Tokenize an intended Hindi/Hinglish script into normalized words while preserving raw tokens."""
    normalized_text = normalize_unicode_text(text)
    tokens: List[NormalizedWord] = []

    for piece in _SEPARATOR_SPLIT_RE.split(normalized_text.strip()):
        if not piece:
            continue
        norm = normalize_word(piece)
        if norm:
            tokens.append(NormalizedWord(raw=piece, normalized=norm))

    return tokens


def tokenize_stt_words(
    words: Optional[Sequence[object]],
    fallback_transcript: str = "",
) -> List[NormalizedWord]:
    """Normalize word-level timestamps from Saaras v4 while preserving real timing metadata."""
    if not words:
        return tokenize_script(fallback_transcript)

    tokens: List[NormalizedWord] = []
    for item in words:
        raw_text = getattr(item, "text", None)
        if raw_text is None and isinstance(item, dict):
            raw_text = item.get("text")
            start = item.get("start")
            end = item.get("end")
        else:
            start = getattr(item, "start", None)
            end = getattr(item, "end", None)

        if not raw_text:
            continue

        normalized_piece = normalize_unicode_text(str(raw_text)).strip()
        sub_pieces = [p for p in _SEPARATOR_SPLIT_RE.split(normalized_piece) if p]
        for sub in sub_pieces:
            norm = normalize_word(sub)
            if norm:
                tokens.append(
                    NormalizedWord(
                        raw=sub,
                        normalized=norm,
                        start=float(start) if start is not None else None,
                        end=float(end) if end is not None else None,
                    )
                )

    return tokens
