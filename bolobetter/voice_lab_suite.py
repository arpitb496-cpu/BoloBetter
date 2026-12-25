"""Curated Phase 3 Voice Quality Lab test suite and speaker presets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class VoiceLabTestCase:
    """One reproducible prompt covering Hindi/Hinglish, numbers, or proper names."""

    case_id: str
    title: str
    category: str
    language_code: str
    recommended_speaker: str
    script_text: str
    focus_points: List[str]
    pair_with_recorded_demo: bool = False

    def to_dict(self) -> Dict[str, object]:
        return {
            "case_id": self.case_id,
            "title": self.title,
            "category": self.category,
            "language_code": self.language_code,
            "recommended_speaker": self.recommended_speaker,
            "script_text": self.script_text,
            "char_count": len(self.script_text),
            "word_count": len(self.script_text.split()),
            "focus_points": list(self.focus_points),
            "pair_with_recorded_demo": self.pair_with_recorded_demo,
        }


CURATED_TTS_SPEAKERS: List[Dict[str, str]] = [
    {"id": "roopa_hi_narration", "label": "Roopa — Hindi Narration", "style": "narration"},
    {"id": "anand_hi_documentary", "label": "Anand — Hindi Documentary", "style": "documentary"},
    {"id": "anand_hi_news", "label": "Anand — Hindi News", "style": "news"},
    {"id": "ratan_hi_documentary", "label": "Ratan — Hindi Documentary", "style": "documentary"},
    {"id": "simran_hi_narration", "label": "Simran — Hindi Narration", "style": "narration"},
    {"id": "shreya_hi_news", "label": "Shreya — Hindi News", "style": "news"},
    {"id": "shruti_hi_edtech", "label": "Shruti — Hindi Explainer / EdTech", "style": "edtech"},
    {"id": "ishita_enhi_customer", "label": "Ishita — Hindi-English Code-Mixed", "style": "codemix"},
    {"id": "shubh_enhi_companion", "label": "Shubh — Hindi-English Companion", "style": "codemix"},
    {"id": "tanya_hi_narration", "label": "Tanya — Hindi Narration", "style": "narration"},
]


VOICE_LAB_TEST_SUITE: List[VoiceLabTestCase] = [
    VoiceLabTestCase(
        case_id="meghalaya_hindi",
        title="Meghalaya Hindi Narration (A/B Pair)",
        category="hindi_narration",
        language_code="hi-IN",
        recommended_speaker="roopa_hi_narration",
        script_text=(
            "सोचो, एक ऐसा पुल जो बनाया नहीं गया, बल्कि उगाया गया। "
            "मेघालय में नदियाँ तेज़ बहती हैं। "
            "खासी समुदाय ने रबर के पेड़ों की जड़ों को नदी के पार बढ़ने की दिशा दी। "
            "पीढ़ी दर पीढ़ी लोग उन जड़ों को आपस में बुनते रहे। "
            "समय के साथ पुल और भी मज़बूत होता गया। "
            "एक गाँव में तो ऐसे दो पुल एक के ऊपर एक हैं। "
            "यह कमाल इंसान और प्रकृति ने मिलकर किया।"
        ),
        focus_points=[
            "Matches existing meghalaya_sample.wav narration script verbatim (327 chars)",
            "Tests chandrabindu/anusvara (नदियाँ, गाँव) vs ASR orthographic mismatch",
            "Tests nukta consonants (तेज़, मज़बूत) and tribe/place names (मेघालय, खासी)",
        ],
        pair_with_recorded_demo=True,
    ),
    VoiceLabTestCase(
        case_id="hindi_hinglish_mix",
        title="Hindi / Hinglish Creator Workflow",
        category="hindi_hinglish",
        language_code="hi-IN",
        recommended_speaker="ishita_enhi_customer",
        script_text=(
            "दोस्तों, आज के creator workflow में आपका welcome है। "
            "हमारी नई AI pipeline आपके Hindi script और voiceover को 30 seconds में check करती है।"
        ),
        focus_points=[
            "Tests natural script transitions between Devanagari and Latin words",
            "Evaluates English loanword stress without Robotic pauses",
            "Distinguishes Devanagari transliteration mismatch in ASR from pronunciation quality",
        ],
    ),
    VoiceLabTestCase(
        case_id="numbers_dates_currency",
        title="Numbers, Dates & Currency",
        category="numbers",
        language_code="hi-IN",
        recommended_speaker="anand_hi_news",
        script_text=(
            "इस साल 15 अगस्त 2026 को सुबह 9 बजे लाइव सेशन होगा, "
            "जिसमें 2,450 क्रिएटर्स और 30 सेकंड के 120 क्लिप्स ₹500 बजट में टेस्ट किए जाएंगे।"
        ),
        focus_points=[
            "Checks Hindi verbalization of dates (15 अगस्त 2026) and currency (₹500)",
            "Checks grouped numerals (2,450) and counts (120, 30)",
            "Separates ASR digit-vs-word spelling differences from actual spoken number errors",
        ],
    ),
    VoiceLabTestCase(
        case_id="proper_names_places",
        title="Proper Names & Places",
        category="proper_names",
        language_code="hi-IN",
        recommended_speaker="ratan_hi_documentary",
        script_text=(
            "वाराणसी, मेघालय और चेरापूंजी से जुड़े इस एपिसोड में कालिदास, "
            "रवींद्रनाथ टैगोर और BoloBetter Studio का ज़िक्र किया गया है।"
        ),
        focus_points=[
            "Checks Indian city/state names in Devanagari (वाराणसी, मेघालय, चेरापूंजी)",
            "Checks historical & literary names (कालिदास, रवींद्रनाथ टैगोर)",
            "Checks mixed proper noun + nukta (BoloBetter Studio, ज़िक्र)",
        ],
    ),
]


def get_voice_lab_case(case_id: str) -> VoiceLabTestCase:
    for case in VOICE_LAB_TEST_SUITE:
        if case.case_id == case_id:
            return case
    raise KeyError(f"Unknown Voice Lab test case: {case_id}")
