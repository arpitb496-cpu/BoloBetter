"""Build the offline, deliberately altered example from the public recording."""

import json
from dataclasses import replace
from pathlib import Path

from .alignment import align_scripts
from .demo import load_meghalaya_recorded_demo
from .normalization import tokenize_script
from .srt import format_srt_blocks, parse_srt_cues, srt_timestamp_to_ms


def controlled_example():
    """The baseline is the saved transcript, so the spelling case stays separate."""
    original = load_meghalaya_recorded_demo().analysis
    source = original.observed_transcript
    assert source.count("तेज़") == 1
    script = source.replace("तेज़", "धीरे")
    alignment = align_scripts(tokenize_script(script), original.observed_words)
    issue, = alignment.potential_issues
    assert (issue.intended, issue.observed) == ("धीरे", "तेज़")
    cues = parse_srt_cues(original.srt_text)
    cue, = [cue for cue in cues if srt_timestamp_to_ms(cue.start_srt) <= issue.start * 1000
            and issue.end * 1000 <= srt_timestamp_to_ms(cue.end_srt)]
    start = srt_timestamp_to_ms(cue.start_srt) / 1000
    end = srt_timestamp_to_ms(cue.end_srt) / 1000
    draft = replace(cue, text=cue.text.replace(issue.observed, issue.intended, 1))
    return {
        "kind": "controlled_script_change",
        "method": "Word alignment with saved Saaras transcript. No model review.",
        "script": script,
        "metrics": alignment.metrics.to_dict(),
        "issue": issue.to_dict(),
        "cue": cue.index,
        "from": start,
        "to": end,
        "words": [w for w in original.to_dict()["observed_words"] if start <= w["start"] < end],
        "draft_srt": format_srt_blocks([draft if c == cue else c for c in cues]),
        "recording_srt": original.srt_text,
    }


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    data = json.dumps(controlled_example(), ensure_ascii=False, indent=2) + "\n"
    for directory in (root / "public/fixtures", root / "bolobetter/static"):
        (directory / "meghalaya_contrast.json").write_text(data, encoding="utf-8")
