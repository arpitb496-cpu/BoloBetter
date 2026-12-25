"""Fixture tests for observed SRT subtitle generation."""

from bolobetter.normalization import NormalizedWord
from bolobetter.srt import build_observed_cues, export_observed_srt, format_srt_timestamp


def test_format_srt_timestamp_handles_millisecond_rounding():
    assert format_srt_timestamp(0.0) == "00:00:00,000"
    assert format_srt_timestamp(0.9999) == "00:00:01,000"
    assert format_srt_timestamp(3661.25) == "01:01:01,250"
    assert format_srt_timestamp(-1.5) == "00:00:00,000"


def test_export_observed_srt_splits_on_pause_and_sentence_end():
    words = [
        NormalizedWord("नमस्ते", "नमस्ते", 0.12, 0.55),
        NormalizedWord("दोस्तों।", "दोस्तों", 0.60, 1.05),
        NormalizedWord("आज", "आज", 1.90, 2.20),
        NormalizedWord("हम", "हम", 2.24, 2.50),
        NormalizedWord("बोलेंगे", "बोलेंगे", 2.55, 3.05),
    ]
    cues = build_observed_cues(words)
    assert len(cues) == 2
    assert cues[0].text == "नमस्ते दोस्तों।"
    assert cues[1].text == "आज हम बोलेंगे"

    srt = export_observed_srt(words)
    assert "1\n00:00:00,120 --> 00:00:01,050\nनमस्ते दोस्तों।" in srt
    assert "2\n00:00:01,900 --> 00:00:03,050\nआज हम बोलेंगे" in srt


def test_export_observed_srt_never_invents_timestamps_for_all_untimed_words():
    words = [
        NormalizedWord("नमस्ते", "नमस्ते", None, None),
        NormalizedWord("दोस्तों", "दोस्तों", None, None),
    ]
    assert export_observed_srt(words) == ""
