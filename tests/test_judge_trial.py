"""Offline mocked route and provider tests; never access credentials or networks."""
import base64
import json
import struct
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from sarvamai.types import SpeechToTextResponse, TranslationResponse
from api.judge_trial import dispatch_get, dispatch_post
from bolobetter.judge_trial import TrialConfig, TrialLedger, digest

HOST = "judge-isolated-preview.vercel.app"
CODE = "A2vN1_4Rm9Pqz7KxF0Wj6BTuVYe3cL8H"
SECRET = "0123456789abcdef" * 4
ENV = {"BOLOBETTER_JUDGE_TRIAL_ENABLED":"true",
       "BOLOBETTER_JUDGE_TRIAL_RELEASE_APPROVED":"true",
       "BOLOBETTER_JUDGE_TRIAL_PREVIEW_HOST":HOST,
       "VERCEL":"1","VERCEL_ENV":"preview","VERCEL_BRANCH_URL":HOST,
       "VERCEL_GIT_COMMIT_REF":"feat/guarded-judge-stt-translation",
       "VERCEL_GIT_COMMIT_SHA":"a"*40,"BOLOBETTER_JUDGE_TRIAL_APPROVED_SHA":"a"*40,
       "BOLOBETTER_JUDGE_TRIAL_CAMPAIGN_ID":"68221a4c-4cb0-41bb-8a31-1b5d277ae34d",
       "BOLOBETTER_JUDGE_TRIAL_INVITE_CODE":CODE,
       "BOLOBETTER_JUDGE_TRIAL_HMAC_SECRET":SECRET,
       "BOLOBETTER_JUDGE_TRIAL_SARVAM_KEY":"demo-offline-provider-only",
       "BOLOBETTER_JUDGE_TRIAL_SUPABASE_URL":"https://rdavumhknphotgfdhchv.supabase.co",
       "BOLOBETTER_JUDGE_TRIAL_SUPABASE_SERVICE_ROLE_KEY":"demo-offline-database-only"}
HEADERS={"host":HOST,"x-forwarded-proto":"https","origin":"https://"+HOST,
         "sec-fetch-site":"same-origin","content-type":"application/json",
         "x-vercel-forwarded-for":"203.0.113.10"}


def wav(nframes=32000):
    pcm=b"\x00\x00"*nframes
    return struct.pack("<4sI4s4sIHHIIHH4sI",b"RIFF",36+len(pcm),b"WAVE",b"fmt ",16,1,1,
                       16000,32000,2,16,b"data",len(pcm))+pcm


def payload(**updates):
    fields={"audio_base64":base64.b64encode(wav()).decode(),"intended_script":"नमस्ते मित्र",
            "source_language_code":"hi-IN","target_language_code":"ta-IN","access_code":CODE,
            "consent":True,"rights_confirmed":True}
    fields.update(updates)
    return json.dumps(fields).encode()


def never(*args,**kwargs):
    raise AssertionError("Forbidden dependency invoked")


class MemoryGrant:
    """Mock only; not a substitute for testing the real durable database."""
    def __init__(self,grant=True):
        self.grant=grant
        self.lock=threading.Lock()
        self.reservations={}
    def status(self):
        return "unavailable" if not self.grant else "exhausted" if self.reservations else "available"
    def reserve(self,op,code,ip,fingerprint,timeout):
        with self.lock:
            ident=(code,ip,fingerprint)
            if not self.grant or op in self.reservations or op not in ("stt","translation"):
                return False
            if code!=digest(SECRET,"judge-code",CODE.encode()):
                return False
            if op=="translation" and self.reservations.get("stt")!=ident:
                return False
            self.reservations[op]=ident
            return True


class Provider:
    def __init__(self,ledger,*,fail=None):
        self.ledger=ledger; self.fail=fail; self.stt_calls=[]; self.translation_calls=[]
        self.speech_to_text=SimpleNamespace(transcribe=self.stt)
        self.text=SimpleNamespace(translate=self.translate)
    def stt(self,**kwargs):
        assert "stt" in self.ledger.reservations
        self.stt_calls.append(kwargs)
        if self.fail=="stt":
            raise RuntimeError("secret signed URL private transcript")
        language = {"language":"en-IN","language_missing":None}.get(self.fail,"hi-IN")
        return SpeechToTextResponse(transcript="different words" if self.fail=="words_mismatch" else "नमस्ते मित्र",request_id="private-request-id",
            language_code=language,words=[
                {"text":"नमस्ते","start":0.123,"end":0.7},
                {"text":"मित्र","start":0.8,"end":float('nan') if self.fail=="timing" else 1.25}])
    def translate(self,**kwargs):
        assert "translation" in self.ledger.reservations
        self.translation_calls.append(kwargs)
        if self.fail=="translation":
            raise RuntimeError("secret translation error")
        return TranslationResponse(translated_text="வணக்கம் நண்பரே",source_language_code="hi-IN",
                                   request_id="private-translation-id")


def post(grant,provider,body=None,env=ENV,headers=HEADERS,**kwargs):
    return dispatch_post(headers=headers,body=body if body is not None else payload(),environ=env,
                         ledger_factory=lambda _:grant,client_factory=lambda:provider,**kwargs)


def test_default_off_and_production_never_touch_dependencies():
    for env in ({},{**ENV,"VERCEL_ENV":"production"},{**ENV,"BOLOBETTER_JUDGE_TRIAL_RELEASE_APPROVED":"false"},
                {**ENV,"VERCEL_GIT_COMMIT_SHA":"b"*40}, {**ENV,"VERCEL_BRANCH_URL":"wrong.vercel.app"}):
        status,_,data=dispatch_get(headers=HEADERS,environ=env,ledger_factory=never)
        assert status==200 and data["status"] in ("disabled","unavailable")
        status,_,data=dispatch_post(headers=HEADERS,body=payload(),environ=env,ledger_factory=never,client_factory=never)
        assert status==503 and data["status"]=="rejected"


@pytest.mark.parametrize("body",[
    payload(consent=False),payload(consent="true"),payload(rights_confirmed=False),payload(extra="field"),
    payload(source_language_code="unknown"),payload(target_language_code="en-IN"),payload(intended_script="a"*251),
    payload(access_code="wrong"),payload(audio_base64="invalid"),payload(audio_base64=base64.b64encode(wav(15999)).decode()),
    payload(audio_base64=base64.b64encode(wav(160001)).decode()),
    payload(audio_base64=base64.b64encode(wav()+b"extra metadata").decode()),
    payload().replace(b'"consent": true',b'"consent": false, "consent": true'),
])
def test_invalid_input_never_reserves_or_calls(body):
    status,_,_=dispatch_post(headers=HEADERS,body=body,environ=ENV,ledger_factory=never,client_factory=never)
    assert 400<=status<500


@pytest.mark.parametrize("headers",[
    {**HEADERS,"origin":"https://attacker.test"},{**HEADERS,"host":"example.com"},
    {**HEADERS,"x-vercel-forwarded-for":""},{**HEADERS,"x-vercel-forwarded-for":"1.2.3.4, 5.6.7.8"},
    {**HEADERS,"sec-fetch-site":"cross-site"},
])
def test_origin_and_ip_fail_before_quota(headers):
    status,_,_=dispatch_post(headers=headers,body=payload(),environ=ENV,ledger_factory=never,client_factory=never)
    assert status==403


def test_success_exact_contract_times_and_no_replay():
    ledger=MemoryGrant(); provider=Provider(ledger)
    status,h,data=post(ledger,provider)
    assert status==200 and data["status"]=="completed" and h["Cache-Control"]=="no-store"
    assert data["source_srt"]=="1\n00:00:00,123 --> 00:00:01,250\nनमस्ते मित्र\n"
    assert data["target_srt"]=="1\n00:00:00,123 --> 00:00:01,250\nவணக்கம் நண்பரே\n"
    assert not any(s in str(data) for s in ("private-request-id","private-translation-id",CODE,SECRET))
    stt,=provider.stt_calls; translation,=provider.translation_calls
    assert stt["file"]==("judge_clip.wav",wav(),"audio/wav")
    assert (stt["model"],stt["mode"],stt["language_code"],stt["timestamp_granularity"])==("saaras:v4","transcribe","hi-IN","word")
    assert translation["input"]=="नमस्ते मित्र"
    assert (translation["model"],translation["source_language_code"],translation["target_language_code"],translation["mode"])==("mayura:v1","hi-IN","ta-IN","formal")
    assert all(x["request_options"]["max_retries"]==0 and 1<=x["request_options"]["timeout_in_seconds"]<=15 for x in (stt,translation))
    assert post(ledger,provider)[0]==429
    assert len(provider.stt_calls)==len(provider.translation_calls)==1


@pytest.mark.parametrize("failure",["stt","timing","words_mismatch","translation","language","language_missing"])
def test_error_ambiguity_no_fallback_or_refund(failure):
    ledger=MemoryGrant(); provider=Provider(ledger,fail=failure)
    status,_,data=post(ledger,provider)
    assert status==(502 if failure in ("stt","timing","words_mismatch") else 200)
    assert "secret" not in str(data) and "private-" not in str(data)
    assert len(provider.stt_calls)==1
    assert len(provider.translation_calls)==(1 if failure=="translation" else 0)
    assert post(ledger,provider)[0]==429


def test_no_explicit_grant_no_call():
    ledger=MemoryGrant(False); provider=Provider(ledger)
    assert post(ledger,provider)[0]==429
    assert not provider.stt_calls and not provider.translation_calls


def test_concurrent_replays_only_one_pair():
    ledger=MemoryGrant(); provider=Provider(ledger)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda _:post(ledger,provider),range(8)))
    assert sum(status==200 for status,_,_ in results)==1
    assert len(provider.stt_calls)==len(provider.translation_calls)==1


def test_deadline_no_calls_when_already_expired():
    ledger=MemoryGrant(); provider=Provider(ledger)
    assert post(ledger,provider,clock=lambda:100.0,deadline=101.0)[0]==429
    assert not ledger.reservations and not provider.stt_calls


def test_rpc_contract_invalid_response_and_no_retry():
    config=TrialConfig.from_env(ENV)
    calls=[]
    class RPC:
        def call_rpc(self,name,params,timeout):
            calls.append((name,params,timeout))
            return {"status":"OK"} if name.endswith("reserve") else "unknown"
    ledger=TrialLedger(config,RPC())
    assert ledger.status()=="unavailable"
    assert ledger.reserve("stt","a"*64,"b"*64,"c"*64,2) is False
    assert [i[0] for i in calls]==["bb_judge_trial_status","bb_judge_trial_reserve"]
