import asyncio
import base64
from types import SimpleNamespace

import pytest

from bolobetter.voice_agent import (
    VoiceAgentCoordinator, VoiceAgentQuotaError, VoiceAgentUnavailableError,
    VoiceAgentValidationError,
)

ENV = {
    "BOLOBETTER_VOICE_AGENT_ENABLED": "true",
    "BOLOBETTER_VOICE_AGENT_SAFE_APP": "true",
    "SARVAM_VOICE_AGENT_ORG_ID": "org",
    "SARVAM_VOICE_AGENT_WORKSPACE_ID": "workspace",
    "SARVAM_VOICE_AGENT_APP_ID": "app",
    "SARVAM_VOICE_AGENT_VERSION": "1",
    "SARVAM_VOICE_AGENT_API_KEY": "offline-fake-key",
}


def reserve(coordinator, env=ENV):
    return coordinator.start_session(consent_confirmed=True, mic_acknowledged=True, environ=env)


@pytest.mark.parametrize("missing", list(ENV))
def test_missing_config_fails_closed(missing):
    env = {key: value for key, value in ENV.items() if key != missing}
    coord = VoiceAgentCoordinator(sdk_available=lambda: True)
    assert not coord.get_status(env)["configured"]
    with pytest.raises(VoiceAgentUnavailableError):
        reserve(coord, env)
    assert coord.get_status(env)["sessions_used"] == 0


def test_disabled_sdk_and_cloud_mode():
    assert not VoiceAgentCoordinator(sdk_available=lambda: True).get_status({})["configured"]
    assert not VoiceAgentCoordinator(sdk_available=lambda: False).get_status(ENV)["configured"]
    assert not VoiceAgentCoordinator(sdk_available=lambda: True).get_status({**ENV, "VERCEL": "1"})["configured"]


@pytest.mark.parametrize("consent,mic", [(False, True), (True, False), ("false", True), (True, 1)])
def test_explicit_boolean_consent(consent, mic):
    coord = VoiceAgentCoordinator(sdk_available=lambda: True)
    with pytest.raises(VoiceAgentValidationError):
        coord.start_session(consent_confirmed=consent, mic_acknowledged=mic, environ=ENV)


def test_reservation_no_fake_active_no_key_quota_and_stop_token():
    coord = VoiceAgentCoordinator(sdk_available=lambda: True, max_sessions=1)
    info = reserve(coord)
    public = info.to_public_dict()
    assert public["active"] is False and public["state"] == "reserved"
    assert public["websocket_url"] == "/api/voice-agent/ws"
    assert info.session_token and "offline-fake-key" not in str(public)
    assert coord.get_status(ENV)["state"] == "reserved"
    assert info.session_token not in str(coord.get_status(ENV))
    assert not public["outbound_calls_allowed"] and not public["auto_send_transcripts"]
    with pytest.raises(VoiceAgentQuotaError):
        reserve(coord)
    with pytest.raises(VoiceAgentValidationError):
        coord.stop_session("wrong")
    assert coord.stop_session(info.session_token)["state"] == "ended"
    with pytest.raises(VoiceAgentQuotaError):
        reserve(coord)


class Socket:
    def __init__(self, token, frames=None, origin="http://localhost:8000"):
        self.headers = {"origin": origin, "host": "localhost:8000"}
        self.client = SimpleNamespace(host="127.0.0.1")
        self.auth = {"type": "auth", "token": token}
        self.frames = list(frames or [])
        self.sent = []
        self.closed = None

    async def accept(self):
        pass

    async def receive_json(self):
        return self.auth

    async def receive(self):
        if self.frames:
            return self.frames.pop(0)
        await asyncio.Event().wait()

    async def send_json(self, value):
        self.sent.append(value)

    async def send_bytes(self, value):
        self.sent.append(value)

    async def close(self, code):
        self.closed = code


class ServerInteractionConnectedEvent:
    pass


class Agent:
    def __init__(self, audio, event, *, fail=False, acknowledge=True, stop_fail=False):
        self.audio, self.event = audio, event
        self.fail, self.acknowledge, self.stop_fail = fail, acknowledge, stop_fail
        self.stopped = False
        self.frames = []

    async def start(self):
        if self.fail:
            raise RuntimeError("secret key signed URL transcript")
        if self.acknowledge:
            await self.event(ServerInteractionConnectedEvent())

    def is_connected(self):
        return True

    def get_interaction_id(self):
        return "secret-private-id" if self.acknowledge else None

    async def wait_for_disconnect(self):
        await asyncio.Event().wait()

    async def send_audio(self, data):
        self.frames.append(data)
        await self.audio(SimpleNamespace(format="audio/wav", sample_rate=16000,
                                         audio_base64=base64.b64encode(data).decode()))

    async def stop(self):
        self.stopped = True
        if self.stop_fail:
            raise RuntimeError("secret details")


def fake_coordinator(**kwargs):
    agents = []
    def factory(config, audio, event):
        assert config.app_id == "app" and config.version == 1
        agent = Agent(audio, event, fail=kwargs.get("fail", False),
                      acknowledge=kwargs.get("acknowledge", True), stop_fail=kwargs.get("stop_fail", False))
        agents.append(agent)
        return agent
    return VoiceAgentCoordinator(sdk_available=lambda: True, sdk_factory=factory, max_duration_seconds=kwargs.get("duration", 0.2)), agents


def test_invalid_origin_and_replayed_or_missing_auth_never_start_agent():
    async def scenario():
        coord, agents = fake_coordinator()
        info = reserve(coord)
        for socket in (Socket(info.session_token, origin="https://example.org"),
                       Socket("wrong"), Socket(None)):
            await coord.serve_websocket(socket)
            assert socket.closed == 1008
        assert not agents
        coord.stop_session(info.session_token)
    asyncio.run(scenario())


def test_real_ack_binary_audio_disconnect_and_no_tokens_in_results():
    async def scenario():
        coord, agents = fake_coordinator()
        info = reserve(coord)
        socket = Socket(info.session_token, [
            {"type": "websocket.receive", "bytes": b"\x00\x01"},
            {"type": "websocket.disconnect"},
        ])
        await coord.serve_websocket(socket)
        assert socket.sent[0] == {"type": "connected", "sample_rate": 16000}
        assert socket.sent[1] == b"\x00\x01"
        assert socket.sent[-1]["type"] == "ended"
        assert "secret-private-id" not in str(socket.sent)
        assert agents[0].frames == [b"\x00\x01"] and agents[0].stopped
        assert coord.get_status(ENV)["state"] == "ended"
        replay = Socket(info.session_token)
        await coord.serve_websocket(replay)
        assert replay.closed == 1008 and len(agents) == 1
    asyncio.run(scenario())


@pytest.mark.parametrize("fail,acknowledge", [(True, True), (False, False)])
def test_no_fake_connected_and_upstream_error_redaction(fail, acknowledge):
    async def scenario():
        coord, agents = fake_coordinator(fail=fail, acknowledge=acknowledge, duration=0.05)
        socket = Socket(reserve(coord).session_token)
        await coord.serve_websocket(socket)
        assert not any(isinstance(msg, dict) and msg.get("type") == "connected" for msg in socket.sent)
        assert "secret" not in str(socket.sent)
        assert socket.sent[-1]["type"] == "error"
        assert agents[0].stopped and coord.get_status(ENV)["state"] == "ended"
    asyncio.run(scenario())


def test_timeout_or_explicit_stop_closes_provider():
    async def scenario():
        coord, agents = fake_coordinator(duration=0.05)
        info = reserve(coord)
        socket = Socket(info.session_token)
        await asyncio.wait_for(coord.serve_websocket(socket), timeout=1)
        assert agents[0].stopped and coord.get_status(ENV)["state"] == "ended"
        coord, agents = fake_coordinator(duration=0.5)
        info = reserve(coord)
        task = asyncio.create_task(coord.serve_websocket(Socket(info.session_token)))
        for _ in range(50):
            if coord.get_status(ENV)["active"]:
                break
            await asyncio.sleep(0.001)
        assert coord.get_status(ENV)["active"]
        assert coord.stop_session(info.session_token)["state"] == "stopping"
        await asyncio.wait_for(task, timeout=1)
        assert agents[0].stopped and coord.get_status(ENV)["state"] == "ended"
    asyncio.run(scenario())


def test_invalid_audio_and_failed_cleanup_fail_closed():
    async def scenario():
        coord, agents = fake_coordinator(stop_fail=True)
        info = reserve(coord)
        socket = Socket(info.session_token, [{"type":"websocket.receive", "text":"private transcript"}])
        await coord.serve_websocket(socket)
        assert not agents[0].frames and agents[0].stopped
        assert socket.sent[-1]["type"] == "error"
        assert "private transcript" not in str(socket.sent)
        assert coord.get_status(ENV)["state"] == "cleanup_failed"
        with pytest.raises(VoiceAgentQuotaError):
            reserve(coord)
    asyncio.run(scenario())
