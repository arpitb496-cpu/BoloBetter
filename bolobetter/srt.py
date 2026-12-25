"""SRT subtitle generation from observed spoken words and real word-level timestamps."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, List, Mapping, Optional, Sequence

from .normalization import NormalizedWord, normalize_word

if TYPE_CHECKING:
    from .alignment import AlignedToken
    from .review import MismatchReviewItem

_SENTENCE_END_CHARS = (".", "।", "॥", "?", "!")
_TRAILING_PUNCT_CHARS = (",", ".", "।", "॥", "?", "!", ";", ":")


@dataclass(frozen=True)
class SubtitleCue:
    """One timed caption cue derived from observed words."""

    index: int
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class CorrectedSrtResult:
    """Corrected SRT export built strictly from verified Saaras v4 timestamps."""

    srt_text: str
    applied_count: int
    skipped_untimed_issues: List[int]


def format_srt_timestamp(seconds: float) -> str:
    """Format seconds as `HH:MM:SS,mmm` safely without millisecond overflow."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _cue_has_timing(group: Sequence[NormalizedWord]) -> bool:
    return any(w.start is not None or w.end is not None for w in group)


def _group_end_time(group: Sequence[NormalizedWord]) -> Optional[float]:
    for w in reversed(group):
        if w.end is not None:
            return w.end
        if w.start is not None:
            return w.start
    return None


def _group_start_time(group: Sequence[NormalizedWord]) -> Optional[float]:
    for w in group:
        if w.start is not None:
            return w.start
        if w.end is not None:
            return w.end
    return None


def build_observed_cues(
    words: Sequence[NormalizedWord],
    *,
    max_words: int = 8,
    max_chars: int = 42,
    max_duration: float = 4.5,
    pause_threshold: float = 0.7,
) -> List[SubtitleCue]:
    """Group observed spoken words into readable subtitle cues using real timestamps."""
    if not words:
        return []

    groups: List[List[NormalizedWord]] = []
    current: List[NormalizedWord] = []

    for word in words:
        if not current:
            current.append(word)
            continue

        prev_end = _group_end_time(current)
        first_start = _group_start_time(current)
        projected_chars = sum(len(w.raw) for w in current) + len(current) + len(word.raw)

        gap = (
            word.start - prev_end
            if word.start is not None and prev_end is not None
            else 0.0
        )
        duration = (
            word.end - first_start
            if word.end is not None and first_start is not None
            else 0.0
        )
        prev_ended_sentence = current[-1].raw.endswith(_SENTENCE_END_CHARS) and len(current) >= 2

        should_break = (
            gap > pause_threshold
            or prev_ended_sentence
            or len(current) >= max_words
            or projected_chars > max_chars
            or duration > max_duration
        )

        if should_break and _cue_has_timing(current):
            groups.append(current)
            current = [word]
        else:
            current.append(word)

    if current:
        if not _cue_has_timing(current) and groups:
            groups[-1].extend(current)
        elif _cue_has_timing(current):
            groups.append(current)

    cues: List[SubtitleCue] = []
    last_end = 0.0
    for idx, group in enumerate(groups, start=1):
        starts = [w.start for w in group if w.start is not None]
        ends = [w.end for w in group if w.end is not None]
        if not starts and not ends:
            continue

        raw_start = min(starts) if starts else min(ends)  # type: ignore[arg-type]
        raw_end = max(ends) if ends else max(starts)  # type: ignore[arg-type]

        cue_start = max(last_end, raw_start)
        cue_end = max(cue_start + 0.05, raw_end)
        last_end = cue_end

        cues.append(
            SubtitleCue(
                index=idx,
                start=round(cue_start, 3),
                end=round(cue_end, 3),
                text=" ".join(w.raw for w in group),
            )
        )

    return cues


def export_observed_srt(words: Sequence[NormalizedWord]) -> str:
    """Export observed spoken words with real timestamps as valid SRT text."""
    cues = build_observed_cues(words)
    if not cues:
        return ""

    blocks = [
        f"{cue.index}\n{format_srt_timestamp(cue.start)} --> {format_srt_timestamp(cue.end)}\n{cue.text}"
        for cue in cues
    ]
    return "\n\n".join(blocks) + "\n"


def _preserve_trailing_punctuation(original_raw: str, suggestion: str) -> str:
    """Preserve trailing punctuation from observed token if suggestion omits it."""
    if not suggestion or suggestion.endswith(_TRAILING_PUNCT_CHARS):
        return suggestion
    trailing = ""
    idx = len(original_raw)
    while idx > 0 and original_raw[idx - 1] in _TRAILING_PUNCT_CHARS:
        idx -= 1
    if idx < len(original_raw):
        trailing = original_raw[idx:]
    return suggestion + trailing


def export_corrected_srt(
    observed_words: Sequence[NormalizedWord],
    *,
    potential_issues: Sequence[AlignedToken],
    reviews: Sequence[MismatchReviewItem],
    decisions: Mapping[int, str],
) -> CorrectedSrtResult:
    """Build corrected SRT by applying accepted suggestions while preserving verified timestamps."""
    review_by_index = {r.issue_index: r for r in reviews}
    word_overrides: dict[int, Optional[str]] = {}
    applied_count = 0
    skipped_untimed: List[int] = []

    for issue_idx, decision in sorted(decisions.items()):
        if decision != "accepted":
            continue
        if issue_idx < 0 or issue_idx >= len(potential_issues):
            continue
        issue = potential_issues[issue_idx]
        review = review_by_index.get(issue_idx)
        if review is None or review.suggested_caption_text is None:
            continue
        if issue.hyp_index is None or issue.start is None or issue.end is None:
            skipped_untimed.append(issue_idx)
            continue

        suggestion = review.suggested_caption_text.strip()
        if suggestion == "":
            word_overrides[issue.hyp_index] = None
        else:
            original_raw = observed_words[issue.hyp_index].raw
            word_overrides[issue.hyp_index] = _preserve_trailing_punctuation(
                original_raw, suggestion
            )
        applied_count += 1

    corrected_words: List[NormalizedWord] = []
    for hyp_idx, word in enumerate(observed_words):
        if hyp_idx in word_overrides:
            replacement = word_overrides[hyp_idx]
            if replacement is None:
                continue
            corrected_words.append(
                NormalizedWord(
                    raw=replacement,
                    normalized=normalize_word(replacement) or word.normalized,
                    start=word.start,
                    end=word.end,
                )
            )
        else:
            corrected_words.append(word)

    return CorrectedSrtResult(
        srt_text=export_observed_srt(corrected_words),
        applied_count=applied_count,
        skipped_untimed_issues=skipped_untimed,
    )
