# Pre-publish Control Room · Local-only checkpoint

## Scope and status

Both Sarvam product integrations have offline regression tests using mocked provider responses. Neither agent was created or deployed by this implementation; no live turn, call, cost or model quality was verified. The hosted recorded demo is unchanged. These are optional local features, not a public service or a claim of production readiness.

### Release Assistant (Cowork / Managed Agents)

Uses a dedicated agent version and explicit owner configuration. Keep `BOLOBETTER_MANAGED_AGENT_ENABLED=false` by default. A future owner-authorized test requires `SARVAM_MANAGED_AGENT_ID`, a positive pinned `SARVAM_MANAGED_AGENT_VERSION`, and a valid server-side Sarvam key. The adapter checks the version configuration before making a bounded turn, disables tools, sends metadata-only counts rather than scripts/audio, and treats its output as advisory. One reservation per running process, no automatic create/turn retries. Never publish, edit or approve content automatically.

### Voice QA Coach (Voice Agents)

Keep `BOLOBETTER_VOICE_AGENT_ENABLED=false` by default. The official `sarvam-conv-ai-sdk` requires a compatible Python environment (3.11+ for the reviewed SDK version). A reviewed tool-free local web app must be explicitly approved with `BOLOBETTER_VOICE_AGENT_SAFE_APP=true` and configured with the server-side organization, workspace, app, pinned version and key. The browser requests permission only after consent and a deliberate Start action; capture stops when leaving, hiding or closing the view, or after the bounded 120-second session. The upstream connection must be confirmed before microphone frames are transmitted. No telephony, background mic or automatic start. The session indicator is decorative, not a calibrated amplitude meter. BoloBetter does not store recordings or transcripts; provider retention may apply.

## Verify without spending credits

Run the focused tests in the project environment with both optional features disabled:

```bash
BOLOBETTER_MANAGED_AGENT_ENABLED=false BOLOBETTER_VOICE_AGENT_ENABLED=false python -m pytest -q tests/test_managed_agent_phase11.py tests/test_voice_agent_phase11.py
```

Keep all actual keys and provider IDs out of the repository. The local process-level limits are not durable public quotas. Do not expose these routes to the internet.

Official references: [Managed Agents quickstart](https://docs.sarvam.ai/managed-agents/quickstart), [Voice Agents Python SDK](https://docs.sarvam.ai/voice-agents/deploy/sdks/python).
