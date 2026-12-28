"""Rebuild the public practice kit from the existing authorized recording fixture.

Run from any directory: python scripts/build_practice_kit.py
No network, synthesis or transcription. No private files.
"""
from pathlib import Path
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
FIXTURE = PUBLIC / "fixtures" / "meghalaya_recorded_demo.json"
OUT = PUBLIC / "practice"


def practice_files():
    analysis = json.loads(FIXTURE.read_text(encoding="utf-8"))["analysis"]
    # WAV is already a public fixture. Preserve original SRT verbatim,
    # including millisecond timestamps and existing trailing newline.
    return {
        "meghalaya_sample.wav": (PUBLIC / "audio" / "meghalaya_sample.wav").read_bytes(),
        "meghalaya_original.srt": analysis["srt_text"].encode("utf-8"),
        "meghalaya_intended.txt": (analysis["intended_script"] + "\n").encode("utf-8"),
    }


def build():
    OUT.mkdir(exist_ok=True)
    files = practice_files()
    for name in ("meghalaya_original.srt", "meghalaya_intended.txt"):
        (OUT / name).write_bytes(files[name])
    # Stored entries are deterministic across Python/zlib versions.
    with zipfile.ZipFile(OUT / "meghalaya-practice-kit.zip", "w") as kit:
        for name, data in files.items():
            entry = zipfile.ZipInfo(name, date_time=(2026, 12, 25, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_STORED
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            kit.writestr(entry, data)
    print("Practice kit rebuilt from public WAV and fixture.")


if __name__ == "__main__":
    build()
