# Pre-publish Control Room · Local-only checkpoint

## Scope and status

Both integrations remain experimental. The local bridge was tested offline. No completed live Voice Agents interaction or Managed Agents checklist has been verified. The static collection does not invoke either service. Separate Dec 28 [Cowork UI checklist and Voice Agents Canvas simulation observations](evaluation.md#dec-28-indus-cowork-ui-checklist) do not establish a live Control Room adapter integration.

### Release Assistant (Managed Agents)

Keep `BOLOBETTER_MANAGED_AGENT_ENABLED=false` and the agent owner-private. Its saved version included attachments and three opaque app references remain unresolved after draft cleanup. A catalog lookup failure cannot establish that an attachment is gone. Do not infer connector IDs or deploy this version.

A future review needs an authoritative mapping and a separately authorized, attachment-free snapshot. The adapter checks owner scope and the active version pin before reading the saved files. It rejects attachments, missing attachment fields and settings drift before reserving a turn. Only a bounded metadata summary could be sent with consent.

### Voice QA Coach (Voice Agents)

Keep `BOLOBETTER_VOICE_AGENT_ENABLED=false`. A previous attempt ended before a confirmed interaction. The cause is unresolved. Separate Analytics authentication failures cannot establish the signing endpoint’s response.

The server requires the dedicated `SARVAM_VOICE_AGENT_API_KEY` for the same workspace. The SDK sends English in the first WebSocket message. Signing, connection and acknowledgement share a 15-second budget within the session. The in-process diagnostic keeps a fixed stage and result, an optional HTTP status and acknowledgement and cleanup flags. It excludes raw errors, IDs and URLs. No automatic retry is made.

The official `sarvam-conv-ai-sdk` requires a compatible Python environment (3.11+ for the reviewed SDK version). A reviewed tool-free local web app must be explicitly approved with `BOLOBETTER_VOICE_AGENT_SAFE_APP=true` and configured with the server-side organization, workspace, app, pinned version and key. The browser requests permission only after consent and a deliberate Start action; capture stops when leaving, hiding or closing the view, or after the bounded 120-second session. The upstream connection must be confirmed before microphone frames are transmitted. No telephony, background mic or automatic start. The session indicator is decorative, not a calibrated amplitude meter. BoloBetter does not store recordings or transcripts; provider retention may apply.

## Verify without spending credits

Run the focused tests in the project environment with both optional features disabled:

```bash
BOLOBETTER_MANAGED_AGENT_ENABLED=false BOLOBETTER_VOICE_AGENT_ENABLED=false python -m pytest -q tests/test_managed_agent_phase11.py tests/test_voice_agent_phase11.py
```

Keep all actual keys and provider IDs out of the repository. The local process-level limits are not durable public quotas. Do not expose these routes to the internet.

Official references: [Managed Agents quickstart](https://docs.sarvam.ai/managed-agents/quickstart), [Voice Agents Python SDK](https://docs.sarvam.ai/voice-agents/deploy/sdks/python).
