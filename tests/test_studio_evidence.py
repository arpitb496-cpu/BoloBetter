"""Public Studio Evidence uses only the already-published fixture/measurement facts."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
HTML = (PUBLIC / "index.html").read_text(encoding="utf-8")
EVIDENCE = HTML.split('id="view-evidence"', 1)[1].split('id="view-script-review"', 1)[0]


def test_evidence_has_eight_records_and_working_local_destinations():
    assert re.findall(r'data-evidence-kind="(.*?)"', EVIDENCE) == [
        "try", "try", "try", "local", "local", "local", "local", "boundary",
    ]
    assert set(re.findall(r'data-evidence-filter="(.*?)"', EVIDENCE)) == {"all", "try", "local", "boundary"}
    for track in ("collection", "create", "script-review", "listen", "captions", "voice-lab", "report"):
        assert f'data-track="{track}"' in EVIDENCE
        if track != "listen":
            assert f'id="view-{track}"' in HTML
    assert 'id="browse-evidence"' in HTML and 'data-view="evidence"' in HTML
    assert '"evidence"' in (PUBLIC / "app.js").read_text(encoding="utf-8")


def test_closed_trial_matches_public_evaluation_and_stays_separate_from_saved_demos():
    trial = EVIDENCE.split('<aside class="ev-trial"', 1)[1].split("</aside>", 1)[0]
    report = (ROOT / "docs/evaluation.md").read_text(encoding="utf-8")
    section = report.split("## Dec 28 protected Preview trial", 1)[1].split("\n## ", 1)[0]
    for value in ("4.45 s", "0.14 existing credits", "₹0 cash spent", "bilingual reviewer"):
        assert value in section and value in trial
    timing = "00:00:00,072 --> 00:00:04,222"
    assert section.count(timing) == 2 and timing.replace("-->", "→") in trial
    assert "1 transcription · 1 translation · 0 retries" in trial
    assert "Protected trial · Closed" in trial and "Live access is off" in trial
    assert re.findall(r'href="([^"]+)"', trial) == [
        "https://github.com/arpitb496-cpu/BoloBetter/blob/main/docs/evaluation.md#dec-28-protected-preview-trial"
    ]
    assert not re.search(r'<(?:button|audio|form|input)\b|data-evidence-kind|data-track|/api/', trial)


def test_evidence_sources_are_public_and_distinct_from_live_services():
    hindi = json.loads((PUBLIC / "fixtures/meghalaya_recorded_demo.json").read_text(encoding="utf-8"))
    tamil = json.loads((PUBLIC / "fixtures/meghalaya_tamil_sentence_demo.json").read_text(encoding="utf-8"))
    issue, = hindi["analysis"]["alignment"]["potential_issues"]
    assert issue["intended"] in EVIDENCE and issue["observed"] in EVIDENCE
    assert "5.314–5.712" in EVIDENCE and "5.746–6.039" in EVIDENCE
    assert "controlled test" in EVIDENCE.lower() and "no new model error or call" in EVIDENCE.lower()
    assert len(tamil["translation"]["cues"]) == 6
    assert str(tamil["translation"]["source_char_count"]) in EVIDENCE
    for value in ("72/73", "1.37%", "0.95", "25.896 s", "24.10 s", "2,561.4 ms", "72/72",
                  "380/380", "4/4", "8.42 s", "706.33 ms", "9.6 s", "1,293.72 ms", "7.00 s",
                  "16.54 s", "2 cues", "one ambiguous start"):
        assert value.lower() in EVIDENCE.lower(), value
    assert "No independent listening score" in EVIDENCE
    assert "A saved configuration has unresolved attachments" in EVIDENCE
    assert "No API checklist run or deployment was verified" in EVIDENCE
    assert "Local adapters unverified live" in EVIDENCE
    assert "Cowork UI" in EVIDENCE and "5 items" in EVIDENCE
    assert "Human correction: the trial succeeded once, then closed" in EVIDENCE
    assert "Voice Canvas" in EVIDENCE and "1/1 passed" in EVIDENCE
    assert "greeting differed from the configured wording" in EVIDENCE
    assert "No phone, microphone, confirmed SDK session or production integration" in EVIDENCE
    assert "not a capture of the completed live job" in EVIDENCE
    assert (PUBLIC / "evidence/dubbing-room-local.png").read_bytes() == (ROOT / "docs/listening-room-dubbing-local.png").read_bytes()
    # Static view contains no uploads, media players, provider endpoints, network calls or forms.
    assert not re.search(r'<(?:input|audio|iframe|form)\b|/api/', EVIDENCE)
    script = (PUBLIC / "evidence.js").read_text(encoding="utf-8")
    assert not re.search(r'\b(?:fetch|XMLHttpRequest|WebSocket|localStorage|sessionStorage)\b', script)
    assert "prefers-reduced-motion" in (PUBLIC / "evidence.css").read_text(encoding="utf-8")
