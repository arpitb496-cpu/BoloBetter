"""Fixture tests for Unicode, punctuation, and Hindi/Hinglish tokenization."""

from bolobetter.normalization import normalize_word, tokenize_script, tokenize_stt_words


def test_devanagari_nfc_and_nukta_normalization():
    precomposed = "\u0958ानून"
    decomposed = "\u0915\u093cानून"
    assert normalize_word(precomposed) == normalize_word(decomposed)
    assert normalize_word("हिंदी।") == "हिंदी"
    assert normalize_word("नमस्ते\u200b!!") == "नमस्ते"


def test_hinglish_punctuation_and_case_folding():
    tokens = tokenize_script("नमस्ते दोस्तों, आज हम BoloBetter-AI का 2.5 डेमो देख रहे हैं।")
    assert [t.normalized for t in tokens] == [
        "नमस्ते",
        "दोस्तों",
        "आज",
        "हम",
        "bolobetter",
        "ai",
        "का",
        "2.5",
        "डेमो",
        "देख",
        "रहे",
        "हैं",
    ]


def test_apostrophe_preserved_inside_english_words():
    tokens = tokenize_script("'Don't' skip हिंदी!")
    assert [t.normalized for t in tokens] == ["don't", "skip", "हिंदी"]


def test_tokenize_stt_words_preserves_timestamps_and_handles_nulls():
    raw_words = [
        {"text": "नमस्ते,", "start": 0.1, "end": 0.5},
        {"text": "AI-डेमो", "start": 0.6, "end": 1.2},
        {"text": "हैं।", "start": None, "end": None},
    ]
    tokens = tokenize_stt_words(raw_words)
    assert [(t.raw, t.normalized, t.start, t.end) for t in tokens] == [
        ("नमस्ते,", "नमस्ते", 0.1, 0.5),
        ("AI", "ai", 0.6, 1.2),
        ("डेमो", "डेमो", 0.6, 1.2),
        ("हैं।", "हैं", None, None),
    ]
