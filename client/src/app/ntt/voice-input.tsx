'use client';
import {useEffect,useRef,useState} from 'react';
import {Mic,Square,LoaderCircle} from 'lucide-react';
import {errorMessage,type Role} from './types';
import {MAX_RECORDING_SECONDS,prepareRecording,signalLevel,stopRecorder,microphoneStatus,meterLevel} from './voice-audio';

function microphoneError(error:unknown){
 const name=error instanceof Error?error.name:'';
 if(name==='NotAllowedError'||name==='PermissionDeniedError')return 'Microphone access was denied. Allow the microphone for this site in your browser, and enable your browser under macOS System Settings → Privacy & Security → Microphone. If you are using an embedded browser, open this page in Chrome or Safari. Then reload and try Voice input again.';
 if(name==='NotFoundError')return 'No microphone was found. Connect a microphone and try again.';
 if(name==='NotReadableError')return 'The microphone could not be opened. Close other apps using it, check your microphone settings and try again.';
 if(name==='OverconstrainedError')return 'The selected microphone is no longer available. Choose another microphone and try again.';
 return error instanceof Error?error.message:'Microphone recording could not start. Please try again.';
}

export default function VoiceInput({role,disabled,onTranscript}:{role:Role;disabled:boolean;onTranscript:(text:string)=>void}){
 const [state,setState]=useState('idle'),[error,setError]=useState(''),[level,setLevel]=useState(0),[elapsed,setElapsed]=useState(0);
 const [devices,setDevices]=useState<MediaDeviceInfo[]>([]),[deviceId,setDeviceId]=useState(''),[deviceLabel,setDeviceLabel]=useState(''),[preview,setPreview]=useState('');
 const [captureMessage,setCaptureMessage]=useState(''),[enginePaused,setEnginePaused]=useState(false);
 const recorder=useRef<MediaRecorder|null>(null),stream=useRef<MediaStream|null>(null),context=useRef<AudioContext|null>(null),timer=useRef<ReturnType<typeof setTimeout>|null>(null),meter=useRef<ReturnType<typeof setInterval>|null>(null),mounted=useRef(true),busy=useRef(false),previewUrl=useRef(''),request=useRef<AbortController|null>(null);
 const clearTimers=()=>{if(timer.current)clearTimeout(timer.current);if(meter.current)clearInterval(meter.current);timer.current=null;meter.current=null;};
 const stop=()=>{clearTimers();stopRecorder(recorder.current);};
 const releaseMedia=()=>{stream.current?.getTracks().forEach(track=>track.stop());stream.current=null;};
 const closeContext=()=>{if(context.current){void context.current.close().catch(()=>{});context.current=null;}};
 useEffect(()=>{
  mounted.current=true;
  const updateDevices=()=>{void navigator.mediaDevices?.enumerateDevices().then(items=>{if(mounted.current)setDevices(items.filter(item=>item.kind==='audioinput'&&item.deviceId));}).catch(()=>{});};
  updateDevices();navigator.mediaDevices?.addEventListener('devicechange',updateDevices);
  return()=>{mounted.current=false;navigator.mediaDevices?.removeEventListener('devicechange',updateDevices);clearTimers();stopRecorder(recorder.current);releaseMedia();closeContext();request.current?.abort();if(previewUrl.current)URL.revokeObjectURL(previewUrl.current);};
 },[]);
 async function start(){
  if(busy.current)return;
  busy.current=true;setError('');setState('starting');setLevel(0);setElapsed(0);setCaptureMessage('Opening microphone…');setEnginePaused(false);
  if(previewUrl.current)URL.revokeObjectURL(previewUrl.current);previewUrl.current='';setPreview('');
  try{
   if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder||!window.AudioContext)throw new Error('Microphone recording is unavailable in this browser. Open this page in Chrome or Safari, or type your requirement.');
   const audioContext=new AudioContext();context.current=audioContext;void audioContext.resume().catch(()=>{});
   const media=await navigator.mediaDevices.getUserMedia({audio:deviceId?{deviceId:{exact:deviceId}}:true});
   if(!mounted.current){media.getTracks().forEach(track=>track.stop());closeContext();return;}
   stream.current=media;const track=media.getAudioTracks()[0];
   if(!track)throw new Error('The selected device did not provide a microphone track. Choose another microphone.');
   setDeviceLabel(track.label||'Default microphone');
   void navigator.mediaDevices.enumerateDevices().then(items=>{if(mounted.current)setDevices(items.filter(item=>item.kind==='audioinput'&&item.deviceId));}).catch(()=>{});
   const mime=['audio/webm;codecs=opus','audio/mp4','audio/ogg;codecs=opus','audio/webm'].find(type=>MediaRecorder.isTypeSupported(type));
   if(!mime)throw new Error('No supported audio recording format is available. Open this page in Chrome or Safari, or type your requirement.');
   const r=new MediaRecorder(media,{mimeType:mime});recorder.current=r;const chunks:BlobPart[]=[];let recordingError='';
   const analyser=audioContext.createAnalyser();analyser.fftSize=2048;
   const source=audioContext.createMediaStreamSource(media),silentOutput=audioContext.createGain();silentOutput.gain.value=0;
   source.connect(analyser);analyser.connect(silentOutput);silentOutput.connect(audioContext.destination);
   // Permission or device selection can suspend the context after its first resume.
   void audioContext.resume().catch(()=>{});
   const samples=new Float32Array(analyser.fftSize);let receivedAudio=false;
   r.ondataavailable=event=>{if(event.data.size)chunks.push(event.data);};
   r.onerror=()=>{recordingError='The microphone recording was interrupted. Check the selected microphone and try again.';stop();};
   r.onstop=async()=>{
    clearTimers();releaseMedia();recorder.current=null;
    if(!mounted.current){closeContext();busy.current=false;return;}
    setState('transcribing');setLevel(0);
    try{
     if(recordingError)throw new Error(recordingError);
     const blob=new Blob(chunks,{type:r.mimeType||mime});
     previewUrl.current=URL.createObjectURL(blob);setPreview(previewUrl.current);
     const wav=await prepareRecording(blob,audioContext);closeContext();
     if(!mounted.current)return;
     const data=new FormData();data.append('audio',wav,'speech.wav');data.append('role',role);
     request.current=new AbortController();const timeout=setTimeout(()=>request.current?.abort(),38000);
     try{
      const response=await fetch('/api/platform/ntt/voice',{method:'POST',body:data,signal:request.current.signal});
      const result=await response.json();if(!response.ok)throw new Error(errorMessage(result.error));
      if(typeof result.transcript!=='string'||!result.transcript.trim())throw new Error('Audio reached the transcription service, but it returned no text. Play back your recording, check your microphone, or type your requirement.');
      if(mounted.current)onTranscript(result.transcript);
     }finally{clearTimeout(timeout);request.current=null;}
    }catch(e){if(mounted.current)setError(e instanceof Error&&e.name==='AbortError'?'Transcription took too long. Please retry, or type your requirement.':microphoneError(e));}
    finally{closeContext();busy.current=false;if(mounted.current)setState('idle');}
   };
   r.start(250);const began=Date.now();setState('recording');
   meter.current=setInterval(()=>{
    if(!mounted.current)return;
    analyser.getFloatTimeDomainData(samples);const rms=signalLevel(samples).rms,seconds=Math.floor((Date.now()-began)/1000);
    receivedAudio=receivedAudio||rms>=0.0002;setLevel(meterLevel(rms));setElapsed(seconds);
    setEnginePaused(audioContext.state!=='running');setCaptureMessage(microphoneStatus(audioContext.state,track,seconds,receivedAudio));
    if(track.readyState==='ended'){recordingError='The microphone disconnected during recording. Choose an available microphone and try again.';stop();}
   },100);
   timer.current=setTimeout(stop,MAX_RECORDING_SECONDS*1000);
  }catch(e){clearTimers();releaseMedia();closeContext();busy.current=false;if(mounted.current){setState('idle');setError(microphoneError(e));}}
 }
 return <span className="ntt-voice" style={{display:'inline-flex',flexWrap:'wrap',alignItems:'center',gap:8}}>
  <button type="button" disabled={disabled&&state!=='recording'||['starting','transcribing'].includes(state)} onClick={()=>state==='recording'?stop():void start()}>{state==='recording'?<Square size={16}/>:state==='idle'?<Mic size={16}/>:<LoaderCircle size={16} className="ntt-spin"/>}{state==='recording'?'Stop recording':state==='transcribing'?'Transcribing…':state==='starting'?'Opening microphone…':'Voice input'}</button>
  {devices.length>0&&<select aria-label="Microphone" value={deviceId} disabled={state!=='idle'||disabled} style={{maxWidth:220}} onChange={event=>setDeviceId(event.target.value)}><option value="">Default microphone</option>{devices.map((device,index)=><option key={device.deviceId} value={device.deviceId}>{device.label||'Microphone '+(index+1)}</option>)}</select>}
  {state==='recording'&&<span style={{display:'inline-flex',flexWrap:'wrap',alignItems:'center',gap:8}}><meter min={0} max={100} value={level} aria-label="Microphone input level" style={{width:90}}/><small role="status">{elapsed}s / 25s · {captureMessage} · {deviceLabel}</small>{enginePaused&&<button type="button" onClick={()=>void context.current?.resume().catch(()=>setError('The browser could not resume audio. Stop recording, check microphone permission and try again.'))}>Resume audio</button>}<small>Audio sent to Sarvam after stopping</small></span>}
  {error&&<small role="alert" style={{flexBasis:'100%'}}>{error}</small>}
  {error&&preview&&<span style={{display:'flex',alignItems:'center',gap:8,flexBasis:'100%'}}><small>Check your recording</small><audio controls src={preview} aria-label="Recording playback" style={{height:32,maxWidth:260}}/></span>}
 </span>;
}
