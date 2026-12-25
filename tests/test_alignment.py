"""Fixture tests for Levenshtein WER calculation and script alignment."""

from bolobetter.alignment import POTENTIAL_MISMATCH_NOTE, align_scripts
from bolobetter.normalization import NormalizedWord, tokenize_script


def test_exact_match_has_zero_wer():
    ref = tokenize_script("नमस्ते दोस्तों, आज का वीडियो शुरू करते हैं।")
    hyp = [
        NormalizedWord(raw=t.raw, normalized=t.normalized, start=i * 0.4, end=(i + 1) * 0.4)
        for i, t in enumerate(ref)
    ]
    result = align_scripts(ref, hyp)
    assert result.metrics.wer == 0.0
    assert result.metrics.wer_percent == 0.0
    assert result.metrics.accuracy_percent == 100.0
    assert result.metrics.edit_distance == 0
    assert result.potential_issues == []


def test_missing_extra_and_changed_words_with_real_timestamps():
    # Intended: नमस्ते दोस्तों आज हम सब नया वीडियो देख रहे हैं (10 words)
    # Observed: नमस्ते दोस्तों आज हम पुराना वीडियो और देख रहे हैं
    # Missing: सब (D=1), Changed: नया->पुराना (S=1), Extra: और (I=1) => edits=3, WER=3/10=0.3
    ref = tokenize_script("नमस्ते दोस्तों आज हम सब नया वीडियो देख रहे हैं")
    hyp = [
        NormalizedWord("नमस्ते", "नमस्ते", 0.10, 0.40),
        NormalizedWord("दोस्तों", "दोस्तों", 0.45, 0.80),
        NormalizedWord("आज", "आज", 0.85, 1.10),
        NormalizedWord("हम", "हम", 1.12, 1.35),
        NormalizedWord("पुराना", "पुराना", 1.50, 1.95),
        NormalizedWord("वीडियो", "वीडियो", 2.00, 2.45),
        NormalizedWord("और", "और", 2.50, 2.75),
        NormalizedWord("देख", "देख", 2.80, 3.05),
        NormalizedWord("रहे", "रहे", 3.10, 3.35),
        NormalizedWord("हैं", "हैं", 3.40, 3.70),
    ]

    result = align_scripts(ref, hyp)
    assert result.metrics.reference_words == 10
    assert result.metrics.observed_words == 10
    assert result.metrics.matches == 8
    assert result.metrics.substitutions == 1
    assert result.metrics.deletions == 1
    assert result.metrics.insertions == 1
    assert result.metrics.edit_distance == 3
    assert result.metrics.wer == 0.3
    assert result.metrics.wer_percent == 30.0
    assert "not proven" in result.caution_note.lower() or "potential" in result.caution_note.lower()
    assert result.caution_note == POTENTIAL_MISMATCH_NOTE

    by_status = {item.status: item for item in result.potential_issues}
    assert set(by_status.keys()) == {"missing", "changed", "extra"}

    missing = by_status["missing"]
    assert missing.intended == "सब"
    assert missing.observed is None
    assert missing.start is None
    assert missing.end is None
    assert missing.nearest_spoken_anchor == 1.35  # anchor from preceding "हम"

    changed = by_status["changed"]
    assert changed.intended == "नया"
    assert changed.observed == "पुराना"
    assert changed.start == 1.50
    assert changed.end == 1.95

    extra = by_status["extra"]
    assert extra.intended is None
    assert extra.observed == "और"
    assert extra.start == 2.50
    assert extra.end == 2.75
