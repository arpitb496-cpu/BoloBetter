"""Local, opt-in headless Sarvam Voice Agents browser bridge.

Contract: https://docs.sarvam.ai/voice-agents/deploy/sdks/python
Optional dependency: sarvam-conv-ai-sdk==1.1.1 (Python >=3.11).
No direct provider URLs/credentials in browser; no transcript callbacks.
"""
from __future__ import annotations

import asyncio
import base64
import importlib.metadata
import logging
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Mapping, Optional
from urllib.parse import urlsplit

VOICE_AGENT_MAX_DURATION_SECONDS = 120
VOICE_AGENT_MAX_SESSIONS_PER_APP = 3
VOICE_AGENT_TIMEOUT_SECONDS = 15.0
VOICE_AGENT_SAMPLE_RATE = 16000
_SDK_VERSION = "1.1.1"
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_MAX_PCM_BYTES = 32000  # at most one second of PCM16 mono per message


class VoiceAgentValidationError(ValueError):
    pass


class VoiceAgentUnavailableError(RuntimeError):
    pass


class VoiceAgentQuotaError(RuntimeError):
    pass


@dataclass(frozen=True)
class VoiceAgentSessionInfo:
    session_token: str = field(repr=False)
    websocket_url: str = "/api/voice-agent/ws"
    max_duration_seconds: int = VOICE_AGENT_MAX_DURATION_SECONDS

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "state": "reserved",
            "active": False,
            "session_token": self.session_token,
            "websocket_url": self.websocket_url,
            "max_duration_seconds": self.max_duration_seconds,
            "sample_rate": VOICE_AGENT_SAMPLE_RATE,
            "channel": "web",
            "outbound_calls_allowed": False,
            "phone_rental_allowed": False,
            "auto_send_transcripts": False,
        }


@dataclass(frozen=True)
class _Config:
    api_key: str = field(repr=False)
    org_id: str
    workspace_id: str
    app_id: str
    version: int


def is_voice_agent_enabled(environ: Optional[Mapping[str, str]] = None) -> bool:
    env = os.environ if environ is None else environ
    return str(env.get("BOLOBETTER_VOICE_AGENT_ENABLED", "false")).strip().lower() == "true"


def _sdk_available() -> bool:
    try:
        return importlib.metadata.version("sarvam-conv-ai-sdk") == _SDK_VERSION
    except importlib.metadata.PackageNotFoundError:
        return False


def _read_config(env: Mapping[str, str], sdk_available: Callable[[], bool]) -> _Config:
    if any(env.get(name) for name in ("VERCEL", "VERCEL_ENV", "AWS_LAMBDA_FUNCTION_NAME")):
        raise VoiceAgentUnavailableError("Voice QA Coach is local-only.")
    if not is_voice_agent_enabled(env):
        raise VoiceAgentUnavailableError("Voice QA Coach is disabled by default.")
    if env.get("BOLOBETTER_VOICE_AGENT_SAFE_APP", "").strip().lower() != "true":
        raise VoiceAgentUnavailableError("A dedicated committed web-only agent without tools, call transfer, or outbound actions must be configured and reviewed first.")
    values = [str(env.get("SARVAM_VOICE_AGENT_" + name, "") or "").strip() for name in ("ORG_ID", "WORKSPACE_ID", "APP_ID", "VERSION")]
    # Do not silently present a Models key to the Voice Agents service.
    key = str(env.get("SARVAM_VOICE_AGENT_API_KEY") or "").strip()
    if any(not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", part) for part in values[:3]):
        raise VoiceAgentUnavailableError("Voice Agents requires three plain dashboard IDs.")
    if not all(values) or not key or key.lower() in {"your_api_key_here", "your_sarvam_api_key_here", "your_api_key"}:
        raise VoiceAgentUnavailableError("A server-side Voice Agents key, organization, workspace, app, and committed version are required.")
    try:
        if not re.fullmatch(r"[1-9][0-9]{0,8}", values[3]):
            raise ValueError()
        version = int(values[3])
    except ValueError:
        raise VoiceAgentUnavailableError("A positive committed agent version is required.") from None
    if not sdk_available():
        raise VoiceAgentUnavailableError("The official Voice Agents SDK 1.1.1 is not available in this environment (requires Python 3.11+).")
    return _Config(key, *values[:3], version)


def _sdk_factory(config: _Config, audio_callback: Callable, event_callback: Callable) -> Any:
    # The official SDK logs raw transcripts and errors at DEBUG; prevent its
    # package logger from emitting anything in this privacy-sensitive bridge.
    for name in ("sarvam_conv_ai_sdk.conversation", "sarvam_conv_ai_sdk.messages", "websockets.client", "httpx", "httpcore"):
        logging.getLogger(name).disabled = True
    from pydantic import SecretStr
    from sarvam_conv_ai_sdk import AsyncSamvaadAgent, InteractionConfig, InteractionType
    from sarvam_conv_ai_sdk.messages.types import UserIdentifierType
    from sarvam_conv_ai_sdk.tool import SarvamToolLanguageName

    return AsyncSamvaadAgent(
        api_key=SecretStr(config.api_key),
        config=InteractionConfig(
            org_id=config.org_id,
            workspace_id=config.workspace_id,
            app_id=config.app_id,
            version=config.version,
            user_identifier_type=UserIdentifierType.CUSTOM,
            user_identifier="bolobetter-" + secrets.token_hex(12),
            interaction_type=InteractionType.CALL,
            initial_language_name=SarvamToolLanguageName.ENGLISH,
            sample_rate=VOICE_AGENT_SAMPLE_RATE,
        ),
        audio_callback=audio_callback,
        event_callback=event_callback,
    )


def _local_origin(socket: Any) -> bool:
    """Reject cross-origin browser sockets and non-loopback clients."""
    try:
        origin = urlsplit(socket.headers.get("origin", ""))
        host = urlsplit("http://" + socket.headers.get("host", ""))
        return (
            socket.client.host in _LOCAL_HOSTS
            and origin.scheme in ("http", "https")
            and origin.hostname in _LOCAL_HOSTS
            and origin.netloc == host.netloc
            and not origin.path and not origin.query and not origin.fragment
            and origin.username is None
        )
    except (AttributeError, ValueError):
        return False


def _transport_failure(exc: BaseException, stage: str) -> dict:
    """SDK 1.1.1 wraps signing errors. Never stringify exceptions or inspect bodies/URLs."""
    import httpx
    detail = {"stage": stage, "kind": "failure"}
    try:
        from websockets.exceptions import InvalidStatus
    except ImportError:  # optional transport
        InvalidStatus = ()
    for error in (exc, exc.__cause__, exc.__context__):
        if isinstance(error, httpx.HTTPStatusError):
            phase = "signing"
        elif isinstance(error, InvalidStatus):
            phase = "websocket"
        elif isinstance(error, (asyncio.TimeoutError, httpx.TimeoutException)):
            return {"stage": stage, "kind": "timeout"}
        else:
            continue
        status = getattr(error.response, "status_code", None)
        if type(status) is int and 100 <= status <= 599:
            return {"stage": phase, "kind": "http", "status": status}
    return detail


class VoiceAgentCoordinator:
    """One local session at a time, bounded quota and elapsed wall time."""

    def __init__(self, *, max_sessions: int = VOICE_AGENT_MAX_SESSIONS_PER_APP,
                 sdk_factory: Callable = _sdk_factory, sdk_available: Callable[[], bool] = _sdk_available,
                 max_duration_seconds: float = VOICE_AGENT_MAX_DURATION_SECONDS) -> None:
        self._lock = threading.Lock()
        self._max_sessions = max(1, min(max_sessions, VOICE_AGENT_MAX_SESSIONS_PER_APP))
        self._duration = max(0.01, min(max_duration_seconds, VOICE_AGENT_MAX_DURATION_SECONDS))
        self._sessions_used = 0
        self._state = "idle"
        self._token: Optional[str] = None
        self._deadline = 0.0
        self._config: Optional[_Config] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop: Optional[asyncio.Event] = None
        self._sdk_factory = sdk_factory
        self._sdk_available = sdk_available
        self._failure = ""
        self._diagnostic: Dict[str, Any] = {}

    def last_diagnostic(self) -> dict:
        """Local process only. Never returned by get_status or a browser route."""
        with self._lock:
            return dict(self._diagnostic)

    def _expire_reservation(self) -> None:
        if self._state == "reserved" and time.monotonic() >= self._deadline:
            self._clear("ended")

    def _clear(self, state: str) -> None:
        self._state = state
        self._token = None
        self._config = None
        self._loop = None
        self._stop = None

    def get_status(self, environ: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
        env = os.environ if environ is None else environ
        try:
            _read_config(env, self._sdk_available)
            reason = ""
        except VoiceAgentUnavailableError as exc:
            reason = str(exc)
        with self._lock:
            self._expire_reservation()
            return {
                "enabled": is_voice_agent_enabled(env),
                "configured": not reason,
                "state": self._state,
                "active": self._state == "active",
                "sessions_used": self._sessions_used,
                "max_sessions": self._max_sessions,
                "max_duration_seconds": self._duration,
                "sample_rate": VOICE_AGENT_SAMPLE_RATE,
                "unavailable_reason": reason or self._failure,
                "provider_retention_notice": "Live audio is sent to Sarvam; its configured retention policy may apply. BoloBetter does not store recordings or transcripts. Use only non-sensitive speech.",
            }

    def start_session(self, *, consent_confirmed: bool, mic_acknowledged: bool,
                      environ: Optional[Mapping[str, str]] = None) -> VoiceAgentSessionInfo:
        if consent_confirmed is not True or mic_acknowledged is not True:
            raise VoiceAgentValidationError("Explicit consent and microphone acknowledgement are required.")
        env = os.environ if environ is None else environ
        config = _read_config(env, self._sdk_available)
        with self._lock:
            self._expire_reservation()
            if self._state in ("reserved", "connecting", "active", "stopping", "cleanup_failed"):
                raise VoiceAgentQuotaError("A Voice QA Coach session is already pending or active, or cleanup needs review.")
            if self._sessions_used >= self._max_sessions:
                raise VoiceAgentQuotaError("Voice QA Coach session quota exhausted.")
            self._state = "reserved"
            self._sessions_used += 1  # No refunds on ambiguous upstream outcome.
            self._failure = ""
            self._diagnostic = {}
            self._token = secrets.token_urlsafe(32)
            self._deadline = time.monotonic() + self._duration
            self._config = config
            return VoiceAgentSessionInfo(session_token=self._token, max_duration_seconds=self._duration)

    def stop_session(self, session_token: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            self._expire_reservation()
            if self._state in ("reserved", "connecting", "active", "stopping"):
                if not isinstance(session_token, str) or not self._token or not secrets.compare_digest(session_token, self._token):
                    raise VoiceAgentValidationError("Session token required to stop the current session.")
                if self._state == "reserved":
                    self._clear("ended")
                else:
                    self._state = "stopping"
                    if self._loop and self._stop:
                        self._loop.call_soon_threadsafe(self._stop.set)
            return {"state": self._state, "active": False,
                    "sessions_used": self._sessions_used, "max_sessions": self._max_sessions}

    async def serve_websocket(self, socket: Any, token: Optional[str] = None) -> None:
        """Authenticate first browser message, then start, relay and always close.

        Socket input: auth JSON, then PCM16/16kHz mono binary frames only.
        Output: connected/ended/error/interrupt JSON and PCM16 binary frames.
        Token parameter deliberately not used (never accept URL query tokens).
        """
        if token is not None or not _local_origin(socket):
            await socket.close(code=1008)
            return
        await socket.accept()
        try:
            auth = await asyncio.wait_for(socket.receive_json(), timeout=5.0)
        except Exception:
            await socket.close(code=1008)
            return
        token_value = auth.get("token") if isinstance(auth, dict) and auth.get("type") == "auth" else None
        with self._lock:
            self._expire_reservation()
            valid = (isinstance(token_value, str) and len(token_value) <= 128
                     and self._state == "reserved" and self._token is not None
                     and secrets.compare_digest(token_value, self._token)
                     and self._config is not None)
            if valid:
                config = self._config
                deadline = self._deadline
                self._state = "connecting"
                self._loop = asyncio.get_running_loop()
                self._stop = stop = asyncio.Event()
        if not valid:
            await socket.close(code=1008)
            return
        agent = None
        started = asyncio.Event()
        connected = asyncio.Event()
        ready = False
        stage = "configuration"
        diagnostic = {}
        transport = {}

        def observe_transport(task):
            # 1.1.1 start() schedules a private task. Consume its exception so the
            # event loop cannot later log an unhandled exception with a signed URL.
            if not task.cancelled():
                error = task.exception()
                if error is not None:
                    transport.update(_transport_failure(error, "websocket"))
        tasks = []
        send_lock = asyncio.Lock()
        failure = ""
        pcm_sent = 0

        async def send_json(message):
            async with send_lock:
                await socket.send_json(message)

        async def on_event(event):
            name = type(event).__name__
            if name == "ServerInteractionConnectedEvent":
                connected.set()
            elif name == "ServerInteractionEndEvent":
                stop.set()
            elif name == "ServerUserInterruptEvent" and ready and not stop.is_set():
                await send_json({"type": "interrupt"})

        async def on_audio(msg):
            if not ready or stop.is_set() or time.monotonic() >= deadline:
                return
            try:
                # Verified fields in official SDK 1.1.1 ServerAudioChunkMsg.
                fmt = getattr(msg.format, "value", msg.format)
                if str(fmt).lower() != "audio/wav" or msg.sample_rate not in (None, VOICE_AGENT_SAMPLE_RATE):
                    stop.set()
                    return
                if not msg.audio_base64 or len(msg.audio_base64) > 512000:
                    return
                audio = base64.b64decode(msg.audio_base64, validate=True)
                if len(audio) % 2:
                    stop.set()
                    return
                async with send_lock:
                    await socket.send_bytes(audio)
            except Exception:
                stop.set()

        async def handshake():
            nonlocal stage
            stage = "signing"
            await agent.start()
            stage = "websocket_or_ack"
            ws_task = getattr(agent, "_ws_task", None)
            if isinstance(ws_task, asyncio.Task):
                ws_task.add_done_callback(observe_transport)
            started.set()
            await connected.wait()

        async def run():
            nonlocal agent, pcm_sent, ready, stage
            agent = self._sdk_factory(config, on_audio, on_event)
            # One timeout for signing + socket + server ACK, within the reservation.
            budget = min(VOICE_AGENT_TIMEOUT_SECONDS, deadline - time.monotonic())
            if budget <= 0:
                raise asyncio.TimeoutError()
            try:
                await asyncio.wait_for(handshake(), timeout=budget)
            except asyncio.TimeoutError:
                if stage == "websocket_or_ack" and agent.is_connected():
                    stage = "ack"
                raise
            stage = "ack"
            if (not agent.is_connected() or not agent.get_interaction_id()
                    or stop.is_set() or time.monotonic() >= deadline):
                raise VoiceAgentUnavailableError("No confirmed provider interaction.")
            with self._lock:
                if self._state != "connecting":
                    return
                self._state = "active"
                ready = True
                stage = "interactive"
            await send_json({"type": "connected", "sample_rate": VOICE_AGENT_SAMPLE_RATE})
            while not stop.is_set():
                message = await socket.receive()
                if stop.is_set() or time.monotonic() >= deadline or message.get("type") == "websocket.disconnect":
                    return
                frame = message.get("bytes")
                if not isinstance(frame, bytes) or not frame or len(frame) % 2 or len(frame) > _MAX_PCM_BYTES:
                    raise VoiceAgentValidationError("Only bounded PCM16 binary audio frames are accepted.")
                pcm_sent += len(frame)
                if pcm_sent > self._duration * VOICE_AGENT_SAMPLE_RATE * 2:
                    raise VoiceAgentValidationError("Session audio budget exceeded.")
                await agent.send_audio(frame)

        async def provider_disconnect():
            # Before start() the SDK returns immediately. After start(), watch
            # for an early handshake rejection even when no ACK ever arrives.
            await started.wait()
            if agent is not None:
                await agent.wait_for_disconnect()

        try:
            tasks = [asyncio.create_task(run()), asyncio.create_task(stop.wait()), asyncio.create_task(provider_disconnect())]
            done, _ = await asyncio.wait(tasks, timeout=max(0.0, deadline - time.monotonic()), return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
            if not ready and not stop.is_set():
                diagnostic = {"stage": stage, "kind": "disconnect" if done else "timeout"}
                failure = "Voice Agents did not confirm a live interaction."
        except asyncio.CancelledError:
            diagnostic = {"stage": stage, "kind": "cancelled"}
            raise
        except Exception as exc:
            diagnostic = _transport_failure(exc, stage)
            failure = "Voice Agents connection unavailable or invalid audio session; no live session success was assumed."
        finally:
            stop.set()
            for task in tasks:
                if not task.done():
                    task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            stopped = True
            if agent is not None:
                try:
                    await asyncio.wait_for(agent.stop(), timeout=5.0)
                except Exception:
                    stopped = False
                    failure = "Voice Agents cleanup could not be confirmed. No further sessions allowed until server review."
            with self._lock:
                self._diagnostic = {
                    **(transport or diagnostic or {"stage": stage, "kind": "ended"}),
                    "acknowledged": ready, "cleanup": stopped,
                }
                self._failure = failure
                self._clear("ended" if stopped else "cleanup_failed")
            try:
                await asyncio.wait_for(send_json({"type": "error" if failure else "ended", "message": failure}), timeout=1)
                await asyncio.wait_for(socket.close(code=1011 if failure else 1000), timeout=1)
            except Exception:
                pass
