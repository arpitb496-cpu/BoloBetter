# Invitation-only automatic Hindi → Tamil trial

**Candidate only. Disabled by default.** The ordinary public recorded examples and
browser-local editor remain independent. This new route is not the retired
Phase 7 endpoint, does not reset its counters, and does not expose the local
FastAPI app. There is no automatic TTS, Prism, 105B, dubbing, Voice Agents,
PDF, or other model route in this candidate.

## What one authorized attempt can do

- One canonical PCM16 mono 16 kHz WAV, 1–10 seconds, maximum 320,044 bytes.
- A short intended Hindi script, up to 250 characters, held only for local
  display/temporary server processing and a keyed request fingerprint. No
  intended script is sent to Sarvam.
- With explicit rights and consent, one Saaras v4 REST call in Hindi
  transcription mode, requesting real word timings. Only a validated complete
  timed cue is exported. Audio uses a generic filename.
- If the provider confirms Hindi and valid timed words whose text matches the
  transcript, one Mayura v1 formal Hindi-to-Tamil translation of the recognized
  text (at most 250 characters). No fallback or retries. Both single-cue SRTs
  retain the same first/last provider word times. A source-only response or
  rejected result remains honest; neither is a reason to retry.
- Maximum one reserved STT and one matching reserved translation per approved
  campaign, consumed before dispatch. No refunds, even on ambiguous failure.
  The durable ledger must reject absent, expired or replayed grants.
- Data is held temporarily in browser/server memory; only HMAC digests and
  reservation records persist in the separate ledger. Sarvam may retain its
  inputs under the workspace data policy. Do not submit sensitive recordings.
  Machine captions require human review and do not establish pronunciation.
- SDK retries are zero; timeout ≤15 seconds per provider request, function
  hard cap 35 seconds. Body limit 450,000 bytes, below Vercel Hobby's 4.5 MB.

## Estimated cost and approval

Published PAYG speech recognition is INR 0.49/minute billed by second; text
translation is INR 2/1,000 characters. A full 10 seconds plus 250 characters
is roughly INR 0.582 before GST. This is an estimate, not a provider spend
guarantee. Confirm actual current pricing, GST, available prepaid balance,
retention, and no top-up/overage before each authorized release. Require
separate owner approval for one campaign, a maximum existing-credit allowance
of INR 1 equivalent if the confirmed rates support it, and zero cash. Do not
proceed if any prerequisite is unclear.

Sources:
- https://docs.sarvam.ai/api/getting-started/pricing
- https://docs.sarvam.ai/api-reference/speech-to-text/transcribe
- https://docs.sarvam.ai/api-reference/text/translate-text
- https://docs.sarvam.ai/api/platform/data-retention
- https://vercel.com/docs/functions/limitations
- https://vercel.com/docs/environment-variables/system-environment-variables

## Activation checklist (not executed)

1. **Separate approval required.** Review the exact committed candidate and
   authorize isolated DB verification; do not alter the old Phase 7 schema,
   consumed quota, existing key, or production. Confirm Vercel/Supabase Free
   eligibility; no provisioning/payment unless separately approved.
2. Treat `docs/guarded-judge-trial-ledger.sql` as an unexecuted proposal, not a
   migration. On a separately approved isolated PostgreSQL/Supabase test
   instance verify SQL syntax, actual PostgREST role grants/RLS, security
   advisors, concurrent reservation, expiry, no replays/refunds, translation
   binding, no table access, and no-grant failure. No grant is created by
   installing the schema. Only after passing and separate owner approval,
   apply reviewed SQL to the dedicated quota project. No remote database test
   or migration was performed when this candidate was built.
3. Create a fresh UUIDv4 campaign, random URL-safe invite (32–128 characters),
   independent random 32-byte HMAC key encoded as 64 lower-case hex characters,
   and an explicit administrator-only grant expiring within 24 hours. Grant
   stores `digest(secret_hex, "judge-code", code.encode("ascii"))` from
   `bolobetter.judge_trial`, NOT plaintext. Never reuse old grant UUID/digest,
   change old counters, or issue access to people outside the approved audience.
4. Push/build only after separately authorized; keep Vercel preview Deployment
   Protection enabled. Limit access to the approved judge/owner. Confirm
   system environment variables exposed. Scope all trial configuration to
   the one candidate branch preview. Set these server-only vars (values
   supplied securely by the owner; never put in source code/browser):
   - BOLOBETTER_JUDGE_TRIAL_ENABLED=true **only at approved activation**
   - BOLOBETTER_JUDGE_TRIAL_RELEASE_APPROVED=true **only after all gates**
   - BOLOBETTER_JUDGE_TRIAL_PREVIEW_HOST=exact protected branch URL hostname
   - BOLOBETTER_JUDGE_TRIAL_APPROVED_SHA=exact reviewed 40-character Git SHA
   - BOLOBETTER_JUDGE_TRIAL_CAMPAIGN_ID=fresh approved UUIDv4
   - BOLOBETTER_JUDGE_TRIAL_INVITE_CODE=server-generated invitation
   - BOLOBETTER_JUDGE_TRIAL_HMAC_SECRET=independent 64-character hex secret
   - BOLOBETTER_JUDGE_TRIAL_SARVAM_KEY=dedicated revocable non-beta Models key
   - BOLOBETTER_JUDGE_TRIAL_SUPABASE_URL=existing dedicated HTTPS project origin
   - BOLOBETTER_JUDGE_TRIAL_SUPABASE_SERVICE_ROLE_KEY=its server-only credential
   All other feature flags remain unchanged/off. The handler requires
   VERCEL=1, VERCEL_ENV=preview, exact branch
   `feat/guarded-judge-stt-translation`, the approved commit SHA, and
   VERCEL_BRANCH_URL matching the configured hostname. Production cannot
   activate; public static demo remains available.
5. Before spending anything, verify the protected, default-OFF Preview
   deployment through a signed-in browser, including static/recorded and
   manual workflows and disabled trial. After approval + fresh grant,
   verify one authorized test; if any provider/config/retention/balance error
   or timeout, stop, do not retry. Confirm final durable state and usage.
6. Immediate rollback/cleanup after the one attempt or expiry: disable trial
   env, redeploy protected preview with it disabled, revoke dedicated Sarvam
   key, clear dedicated branch credentials/authorization, verify no new
   provider requests. Preserve append-only grant/reservation evidence; never
   reset the old or new budget. No production changes in this release.

## Scope of evidence

Mocked tests cover request shape, consent, malformed WAV, wrong origin,
default-OFF/production rejection, strict timed words, quota reservation and
concurrent replay, partial/error response and no retries. Browser fixture tests
cover the new separate entry, disabled status, complete/partial result,
interrupted request, subtitle downloads and responsive layout. They do not
prove real provider response, deployed Vercel cold start, or actual remote
database permissions and atomicity; those remain activation blockers.
