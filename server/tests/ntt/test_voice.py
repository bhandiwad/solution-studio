import pytest
import requests
import io
import math
import struct
import wave
from services.ntt import voice
from services.platform import workspaces as w


def recording(seconds=1, amplitude=.2):
    output=io.BytesIO()
    with wave.open(output,'wb') as stream:
        stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(16000)
        stream.writeframes(b''.join(struct.pack('<h',round(amplitude*32767*math.sin(2*math.pi*220*i/16000))) for i in range(round(16000*seconds))))
    return output.getvalue()


def test_voice_is_bounded_and_requires_credential(monkeypatch):
    with pytest.raises(ValueError):voice.transcribe(b'x'*(voice.MAX_AUDIO+1),'audio/wav')
    with pytest.raises(ValueError):voice.transcribe(b'payload','text/html')
    monkeypatch.setattr(voice,'credential',lambda:None)
    with pytest.raises(w.Conflict):voice.transcribe(recording(),'audio/wav')


def test_voice_calls_provider_with_server_credential_and_cleans_text(monkeypatch):
    monkeypatch.setattr(voice,'credential',lambda:'server-only-token')
    class Response:
        def raise_for_status(self):pass
        def json(self):return {'transcript':' Add four VMs.\n'}
    def post(url,**kwargs):
        assert url=='https://api.sarvam.ai/speech-to-text'
        assert kwargs['headers']=={'api-subscription-key':'server-only-token'}
        assert kwargs['timeout']==(5,25)
        return Response()
    monkeypatch.setattr(voice.requests,'post',post)
    assert voice.transcribe(b'audio','audio/webm;codecs=opus')['transcript']=='Add four VMs.'


def test_voice_does_not_expose_provider_exception(monkeypatch):
    monkeypatch.setattr(voice,'credential',lambda:'server-only-token')
    def post(*a,**kw):raise requests.RequestException('server-only-token')
    monkeypatch.setattr(voice.requests,'post',post)
    with pytest.raises(w.Conflict) as error:voice.transcribe(recording(),'audio/wav')
    assert 'server-only-token' not in str(error.value)


def test_voice_distinguishes_secret_store_outage(monkeypatch):
    from utils import secrets
    monkeypatch.delenv('SARVAM_API_KEY',raising=False)
    monkeypatch.setenv('NTT_SARVAM_SECRET_REF','vault:kv/data/aurora/users/ntt-sarvam-voice')
    class Unavailable:
        def get_secret(self,ref):raise RuntimeError('private credential details')
    monkeypatch.setattr(secrets,'get_secrets_backend',lambda:Unavailable())
    with pytest.raises(w.Conflict) as error:voice.credential()
    assert 'credential store' in str(error.value)
    assert 'private credential' not in str(error.value)

def test_voice_retries_vault_client_after_initial_outage(monkeypatch):
    from utils import secrets
    from utils.secrets import vault_backend
    monkeypatch.delenv('SARVAM_API_KEY',raising=False)
    monkeypatch.setenv('NTT_SARVAM_SECRET_REF','vault:kv/data/aurora/users/ntt-sarvam-voice')
    class Vault:
        def __init__(self,stale=False):self.stale=stale
        def is_available(self):return not self.stale
        def get_secret(self,ref):
            if self.stale:raise RuntimeError('cached startup outage')
            return 'recovered-test-token'
    stale=Vault(stale=True)
    monkeypatch.setattr(vault_backend,'VaultSecretsBackend',Vault)
    monkeypatch.setattr(secrets,'get_secrets_backend',lambda:stale)
    assert voice.credential()=='recovered-test-token'


def test_wave_validation_blocks_empty_silent_short_and_truncated_audio_before_provider(monkeypatch):
    called=[]
    monkeypatch.setattr(voice,'credential',lambda:called.append('credential'))
    for audio in (recording(0),recording(amplitude=0),recording(.2),recording()[:-20],b'not-wave'):
        with pytest.raises(ValueError):voice.transcribe(audio,'audio/wav')
    assert not called


def test_provider_no_speech_and_error_statuses_explain_next_step_without_secrets(monkeypatch):
    monkeypatch.setattr(voice,'credential',lambda:'secret-token')
    class NoSpeech:
        def raise_for_status(self):pass
        def json(self):return {'transcript':''}
    monkeypatch.setattr(voice.requests,'post',lambda *args,**kwargs:NoSpeech())
    with pytest.raises(ValueError,match='Play back your recording'):voice.transcribe(recording(),'audio/wav')
    for status,message in ((403,'authorize'),(429,'limited'),(400,'could not read'),(503,'unavailable')):
        response=requests.Response();response.status_code=status
        def post(*args,**kwargs):raise requests.HTTPError('secret-token',response=response)
        monkeypatch.setattr(voice.requests,'post',post)
        with pytest.raises((w.Conflict,ValueError)) as error:voice.transcribe(recording(),'audio/wav')
        assert message in str(error.value) and 'secret-token' not in str(error.value)
