"""Word-level edit-distance alignment and WER calculation for script vs spoken narration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from .normalization import NormalizedWord

AlignmentStatus = Literal["matched", "changed", "missing", "extra"]

POTENTIAL_MISMATCH_NOTE = (
    "Potential mismatch only — review the audio clip before treating this as a "
    "pronunciation error (differences can come from wording changes, Hinglish spelling, "
    "or transcription uncertainty)."
)


@dataclass(frozen=True)
class AlignedToken:
    """Single word-level alignment step between intended script and spoken transcript."""

    status: AlignmentStatus
    intended: Optional[str]
    observed: Optional[str]
    intended_normalized: Optional[str]
    observed_normalized: Optional[str]
    start: Optional[float]
    end: Optional[float]
    nearest_spoken_anchor: Optional[float]
    ref_index: Optional[int]
    hyp_index: Optional[int]

    def to_dict(self) -> Dict[str, object]:
        return {
            "status": self.status,
            "intended": self.intended,
            "observed": self.observed,
            "intended_normalized": self.intended_normalized,
            "observed_normalized": self.observed_normalized,
            "start": self.start,
            "end": self.end,
            "nearest_spoken_anchor": self.nearest_spoken_anchor,
            "ref_index": self.ref_index,
            "hyp_index": self.hyp_index,
            "is_potential_issue": self.status != "matched",
        }


@dataclass(frozen=True)
class AlignmentMetrics:
    """Standard Levenshtein word error rate summary."""

    wer: float
    wer_percent: float
    accuracy_percent: float
    reference_words: int
    observed_words: int
    matches: int
    substitutions: int
    deletions: int
    insertions: int
    edit_distance: int

    def to_dict(self) -> Dict[str, object]:
        return {
            "wer": self.wer,
            "wer_percent": self.wer_percent,
            "accuracy_percent": self.accuracy_percent,
            "reference_words": self.reference_words,
            "observed_words": self.observed_words,
            "matches": self.matches,
            "substitutions": self.substitutions,
            "deletions": self.deletions,
            "insertions": self.insertions,
            "edit_distance": self.edit_distance,
        }


@dataclass(frozen=True)
class AlignmentResult:
    """Complete alignment output containing metrics, aligned tokens, and flagged mismatches."""

    metrics: AlignmentMetrics
    items: List[AlignedToken]
    potential_issues: List[AlignedToken]
    caution_note: str = POTENTIAL_MISMATCH_NOTE

    def to_dict(self) -> Dict[str, object]:
        return {
            "metrics": self.metrics.to_dict(),
            "items": [item.to_dict() for item in self.items],
            "potential_issues": [item.to_dict() for item in self.potential_issues],
            "caution_note": self.caution_note,
        }


def _compute_edit_operations(
    reference: Sequence[NormalizedWord],
    hypothesis: Sequence[NormalizedWord],
) -> List[Tuple[str, Optional[int], Optional[int]]]:
    """Compute optimal word-level Levenshtein alignment, breaking ties to maximize matches."""
    n = len(reference)
    m = len(hypothesis)

    # Store (edit_distance, -match_count) so WER is strictly minimal while preserving matching anchors.
    dp: List[List[Tuple[int, int]]] = [[(0, 0)] * (m + 1) for _ in range(n + 1)]
    back: List[List[str]] = [[""] * (m + 1) for _ in range(n + 1)]

    for i in range(1, n + 1):
        dp[i][0] = (i, 0)
        back[i][0] = "D"
    for j in range(1, m + 1):
        dp[0][j] = (j, 0)
        back[0][j] = "I"

    for i in range(1, n + 1):
        ref_norm = reference[i - 1].normalized
        for j in range(1, m + 1):
            hyp_norm = hypothesis[j - 1].normalized
            is_match = ref_norm == hyp_norm

            prev_diag = dp[i - 1][j - 1]
            diag_score = (
                (prev_diag[0], prev_diag[1] - 1)
                if is_match
                else (prev_diag[0] + 1, prev_diag[1])
            )
            del_score = (dp[i - 1][j][0] + 1, dp[i - 1][j][1])
            ins_score = (dp[i][j - 1][0] + 1, dp[i][j - 1][1])

            best = min(diag_score, del_score, ins_score)
            dp[i][j] = best
            if best == diag_score:
                back[i][j] = "M" if is_match else "S"
            elif best == del_score:
                back[i][j] = "D"
            else:
                back[i][j] = "I"

    ops: List[Tuple[str, Optional[int], Optional[int]]] = []
    i, j = n, m
    while i > 0 or j > 0:
        op = back[i][j]
        if op in ("M", "S"):
            ops.append((op, i - 1, j - 1))
            i -= 1
            j -= 1
        elif op == "D":
            ops.append(("D", i - 1, None))
            i -= 1
        else:
            ops.append(("I", None, j - 1))
            j -= 1

    ops.reverse()
    return ops


def _nearest_anchor(
    hypothesis: Sequence[NormalizedWord],
    hyp_pos_before: Optional[int],
    hyp_pos_after: Optional[int],
) -> Optional[float]:
    """Find an approximate spoken timestamp anchor around an omitted intended word."""
    if hyp_pos_before is not None and 0 <= hyp_pos_before < len(hypothesis):
        word = hypothesis[hyp_pos_before]
        if word.end is not None:
            return word.end
        if word.start is not None:
            return word.start
    if hyp_pos_after is not None and 0 <= hyp_pos_after < len(hypothesis):
        word = hypothesis[hyp_pos_after]
        if word.start is not None:
            return word.start
        if word.end is not None:
            return word.end
    return None


def align_scripts(
    reference: Sequence[NormalizedWord],
    hypothesis: Sequence[NormalizedWord],
) -> AlignmentResult:
    """Align normalized intended script tokens against observed spoken words and compute WER."""
    ops = _compute_edit_operations(reference, hypothesis)

    last_hyp_before: List[Optional[int]] = [None] * len(ops)
    next_hyp_after: List[Optional[int]] = [None] * len(ops)

    seen_hyp: Optional[int] = None
    for idx, (_, _, hyp_idx) in enumerate(ops):
        last_hyp_before[idx] = seen_hyp
        if hyp_idx is not None:
            seen_hyp = hyp_idx

    upcoming_hyp: Optional[int] = None
    for idx in range(len(ops) - 1, -1, -1):
        next_hyp_after[idx] = upcoming_hyp
        hyp_idx = ops[idx][2]
        if hyp_idx is not None:
            upcoming_hyp = hyp_idx

    items: List[AlignedToken] = []
    matches = substitutions = deletions = insertions = 0

    for idx, (op, ref_idx, hyp_idx) in enumerate(ops):
        ref_word = reference[ref_idx] if ref_idx is not None else None
        hyp_word = hypothesis[hyp_idx] if hyp_idx is not None else None

        if op == "M":
            status: AlignmentStatus = "matched"
            matches += 1
        elif op == "S":
            status = "changed"
            substitutions += 1
        elif op == "D":
            status = "missing"
            deletions += 1
        else:
            status = "extra"
            insertions += 1

        anchor = (
            _nearest_anchor(hypothesis, last_hyp_before[idx], next_hyp_after[idx])
            if status == "missing"
            else (hyp_word.start if hyp_word is not None else None)
        )

        items.append(
            AlignedToken(
                status=status,
                intended=ref_word.raw if ref_word is not None else None,
                observed=hyp_word.raw if hyp_word is not None else None,
                intended_normalized=ref_word.normalized if ref_word is not None else None,
                observed_normalized=hyp_word.normalized if hyp_word is not None else None,
                start=hyp_word.start if hyp_word is not None else None,
                end=hyp_word.end if hyp_word is not None else None,
                nearest_spoken_anchor=anchor,
                ref_index=ref_idx,
                hyp_index=hyp_idx,
            )
        )

    edit_distance = substitutions + deletions + insertions
    ref_count = len(reference)
    if ref_count > 0:
        wer = edit_distance / ref_count
    else:
        wer = 1.0 if insertions > 0 else 0.0

    wer_rounded = round(wer, 4)
    wer_percent = round(wer * 100, 2)
    accuracy_percent = round(max(0.0, (1.0 - wer) * 100), 2)

    metrics = AlignmentMetrics(
        wer=wer_rounded,
        wer_percent=wer_percent,
        accuracy_percent=accuracy_percent,
        reference_words=ref_count,
        observed_words=len(hypothesis),
        matches=matches,
        substitutions=substitutions,
        deletions=deletions,
        insertions=insertions,
        edit_distance=edit_distance,
    )
    potential_issues = [item for item in items if item.status != "matched"]

    return AlignmentResult(
        metrics=metrics,
        items=items,
        potential_issues=potential_issues,
    )
