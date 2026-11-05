"""Authenticated, bounded speech transcription; audio is never persisted."""
import os
import io
import math
import struct
import wave
import requests
from services.platform import workspaces as w

MAX_AUDIO=6*1024*1024
MODEL='saaras:v3'

def credential():
    if os.getenv('SARVAM_API_KEY'):return os.environ['SARVAM_API_KEY']
    from utils.secrets import get_secrets_backend
    backend=get_secrets_backend()
    # A worker may have initialized its shared client while Vault was sealed.
    from utils.secrets.vault_backend import VaultSecretsBackend
    if isinstance(backend,VaultSecretsBackend) and not backend.is_available():
        backend=VaultSecretsBackend()
    ref=os.getenv('NTT_SARVAM_SECRET_REF')
    if not ref and hasattr(backend,'mount_point'):ref=f'vault:kv/data/{backend.mount_point}/{backend.base_path}/ntt-sarvam-voice'
    try:return backend.get_secret(ref) if ref else None
    except Exception:
        raise w.Conflict('Voice transcription is temporarily unavailable because its credential store could not be reached. Ask the workspace administrator to check Vault, then retry.') from None

def validate_audio(audio,mime):
    if not audio or len(audio)>MAX_AUDIO:raise ValueError('Record between 1 and 25 seconds of speech (maximum 6 MB).')
    formats={'audio/webm':'webm','audio/mp4':'mp4','audio/ogg':'ogg','audio/wav':'wav','audio/mpeg':'mp3'}
    mime=mime.split(';')[0].strip().lower()
    if mime not in formats:raise ValueError('Use WebM, MP4, Ogg, WAV or MP3 audio.')
    if mime=='audio/wav':
        try:
            with wave.open(io.BytesIO(audio),'rb') as recording:
                channels,width,rate,frames=recording.getnchannels(),recording.getsampwidth(),recording.getframerate(),recording.getnframes()
                if width!=2 or channels not in (1,2) or not 8000<=rate<=48000:
                    raise ValueError('Use a 16-bit mono or stereo WAV recording at 8–48 kHz.')
                if frames/rate<0.6:raise ValueError('The recording was too short. Speak for at least one second, then stop.')
                if frames/rate>26:raise ValueError('Record up to 25 seconds at a time.')
                pcm=recording.readframes(frames)
                if len(pcm)!=frames*width*channels:raise ValueError('The recording is incomplete. Record again and wait until recording stops.')
        except (wave.Error,EOFError):
            raise ValueError('The browser sent an unreadable recording. Record again or continue by typing.') from None
        count=frames*channels;total=squares=0;peak=0
        for (sample,) in struct.iter_unpack('<h',pcm):
            peak=max(peak,abs(sample));total+=sample;squares+=sample*sample
        rms=math.sqrt(max(0,squares/count-(total/count)**2))/32768
        if peak/32768<0.001 or rms<0.0002:
            raise ValueError('The microphone captured silence. Check the selected microphone and its input volume, then speak until the input meter moves. You can also type your requirement.')
    return mime,formats[mime]


def transcribe(audio,mime):
    mime,extension=validate_audio(audio,mime)
    key=credential()
    if not key:raise w.Conflict('Voice transcription is not configured for this workspace.')
    try:
        response=requests.post('https://api.sarvam.ai/speech-to-text',headers={'api-subscription-key':key},files={'file':('speech.'+extension,audio,mime)},data={'model':MODEL,'mode':'transcribe','language_code':'unknown'},timeout=(5,25))
        response.raise_for_status();result=response.json()
    except requests.HTTPError as exc:
        status=exc.response.status_code if exc.response is not None else None
        if status in (401,403):raise w.Conflict('Sarvam did not authorize transcription. Ask the workspace administrator to check its voice credential. You can continue by typing.') from None
        if status==429:raise w.Conflict('Sarvam transcription is temporarily limited. Please retry shortly, or type your requirement.') from None
        if status in (400,422):raise ValueError('Sarvam could not read the recording. Record again and wait for it to finish, or continue by typing.') from None
        raise w.Conflict('The transcription service is unavailable. Please retry, or type your requirement.') from None
    except requests.Timeout:raise w.Conflict('Speech transcription timed out. Please retry, or type your requirement.') from None
    except (requests.RequestException,ValueError):raise w.Conflict('Speech transcription could not complete. Retry or type your message.') from None
    if not isinstance(result,dict):raise w.Conflict('The transcription service returned an invalid response. Please retry, or type your requirement.')
    text=result.get('transcript','')
    if not isinstance(text,str) or not text.strip():raise ValueError('Sarvam received the audio but returned no speech. Play back your recording, check the microphone and input volume, then try again. You can also type your requirement.')
    if len(text)>1500:raise ValueError('The transcript exceeds the chat limit. Record a shorter message.')
    from .service import chat_text
    return {'transcript':chat_text(text),'provider':'Sarvam','model':MODEL}
