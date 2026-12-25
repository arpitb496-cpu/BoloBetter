"""Minimal verification script for one real Sarvam AI API call."""

import sys

from bolobetter.sarvam_client import create_sarvam_client

SAMPLE_TEXT = "नमस्ते आप कैसे हैं"


def main() -> int:
    """Verify Sarvam API connectivity via the official text.identify_language call."""
    try:
        client = create_sarvam_client()
        response = client.text.identify_language(input=SAMPLE_TEXT)
    except Exception as exc:
        print(f"Sarvam verification failed: {exc}", file=sys.stderr)
        return 1

    print("Sarvam API verification succeeded.")
    print(f"request_id: {response.request_id}")
    print(f"language_code: {response.language_code}")
    print(f"script_code: {response.script_code}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
