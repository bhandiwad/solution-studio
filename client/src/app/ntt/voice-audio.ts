export const MAX_RECORDING_SECONDS=25;
export const MIN_RECORDING_SECONDS=0.6;

export function microphoneStatus(engine:string,track:Pick<MediaStreamTrack,'readyState'|'muted'|'enabled'>,elapsed:number,receivedAudio:boolean){
 if(track.readyState==='ended')return 'The microphone disconnected. Stop and choose another microphone.';
 if(!track.enabled||track.muted)return 'The browser is not receiving audio from this microphone. Check its mute switch or choose another input.';
 if(engine!=='running')return 'The browser paused microphone audio. Select Resume audio below.';
 if(elapsed>=4&&!receivedAudio)return 'No input signal. Check the microphone selected above and its input volume in system settings.';
 return receivedAudio?'Receiving audio':'Speak and check that the meter moves';
}

export function meterLevel(rms:number){
 return rms>0.0001?Math.min(100,Math.max(1,Math.round((20*Math.log10(rms)+80)/.8))):0;
}

export function signalLevel(samples:Float32Array){
 let sum=0,squares=0,peak=0;
 for(const sample of samples){sum+=sample;squares+=sample*sample;peak=Math.max(peak,Math.abs(sample));}
 const mean=samples.length?sum/samples.length:0;
 return {peak,rms:Math.sqrt(Math.max(0,samples.length?squares/samples.length-mean*mean:0))};
}

export function encodeSpeechWav(samples:Float32Array,sampleRate=16000){
 const seconds=samples.length/sampleRate;
 if(!Number.isFinite(sampleRate)||sampleRate!==16000||seconds<MIN_RECORDING_SECONDS)throw new Error('The recording was too short. Speak for at least one second, then stop.');
 if(seconds>MAX_RECORDING_SECONDS+1)throw new Error('Record up to 25 seconds at a time.');
 if(samples.some(sample=>!Number.isFinite(sample)))throw new Error('The browser returned invalid audio. Please record again.');
 const {peak,rms}=signalLevel(samples);
 if(peak<0.001||rms<0.0002)throw new Error('The microphone captured silence. Check the selected microphone and its input volume, speak until the input meter moves, then stop. You can also type your requirement.');
 const gain=peak<0.05?Math.min(8,0.15/peak):1;
 const data=new ArrayBuffer(44+samples.length*2),view=new DataView(data);
 const label=(offset:number,value:string)=>{for(let i=0;i<value.length;i++)view.setUint8(offset+i,value.charCodeAt(i));};
 label(0,'RIFF');view.setUint32(4,36+samples.length*2,true);label(8,'WAVE');label(12,'fmt ');
 view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,1,true);view.setUint32(24,sampleRate,true);
 view.setUint32(28,sampleRate*2,true);view.setUint16(32,2,true);view.setUint16(34,16,true);label(36,'data');view.setUint32(40,samples.length*2,true);
 samples.forEach((sample,index)=>{const value=Math.max(-1,Math.min(1,sample*gain));view.setInt16(44+index*2,Math.round(value*(value<0?32768:32767)),true);});
 return new Blob([data],{type:'audio/wav'});
}

export async function prepareRecording(blob:Blob,context:AudioContext){
 if(blob.size<128)throw new Error('The browser did not capture any audio. Check the microphone and try again.');
 let decoded:AudioBuffer;
 try{decoded=await context.decodeAudioData(await blob.arrayBuffer());}
 catch{throw new Error('The browser could not finish the audio recording. Try again, or open this page in Chrome or Safari. You can continue by typing.');}
 if(decoded.duration<MIN_RECORDING_SECONDS)throw new Error('The recording was too short. Speak for at least one second, then stop.');
 if(decoded.duration>MAX_RECORDING_SECONDS+1)throw new Error('Record up to 25 seconds at a time.');
 const offline=new OfflineAudioContext(1,Math.ceil(decoded.duration*16000),16000);
 const source=offline.createBufferSource();source.buffer=decoded;source.connect(offline.destination);source.start();
 const rendered=await offline.startRendering();
 return encodeSpeechWav(rendered.getChannelData(0));
}

export function stopRecorder(recorder:MediaRecorder|null){
 // The final dataavailable event precedes stop. Tracks stay live until onstop.
 if(recorder?.state==='recording')recorder.stop();
}
