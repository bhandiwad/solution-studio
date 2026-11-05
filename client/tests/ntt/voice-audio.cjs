const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const file=path.resolve(__dirname,'../../src/app/ntt/voice-audio.ts');
const compiled=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
const mod=new Module(file);mod._compile(compiled,file);const {encodeSpeechWav,signalLevel,prepareRecording,stopRecorder}=mod.exports;
const sound=(seconds=1,amplitude=.25)=>Float32Array.from({length:Math.floor(16000*seconds)},(_,i)=>amplitude*Math.sin(2*Math.PI*220*i/16000));
test('prepared audio is a complete mono 16 kHz PCM WAV with audible samples',async()=>{
 const blob=encodeSpeechWav(sound()),buffer=await blob.arrayBuffer(),view=new DataView(buffer);
 assert.equal(blob.type,'audio/wav');assert.equal(Buffer.from(buffer).toString('ascii',0,4),'RIFF');assert.equal(Buffer.from(buffer).toString('ascii',8,12),'WAVE');
 assert.equal(view.getUint16(20,true),1);assert.equal(view.getUint16(22,true),1);assert.equal(view.getUint32(24,true),16000);assert.equal(view.getUint16(34,true),16);
 assert.equal(view.getUint32(40,true),32000);assert.equal(view.getUint32(4,true)+8,buffer.byteLength);assert.ok(Math.abs(view.getInt16(100,true))>100);
});
test('silent, DC, short, invalid and overlong recordings cannot be uploaded',()=>{
 for(const samples of [new Float32Array(16000),new Float32Array(16000).fill(.5),sound(.2),sound(27),new Float32Array(16000).fill(NaN)])assert.throws(()=>encodeSpeechWav(samples));
 assert.equal(signalLevel(new Float32Array(16000).fill(.5)).rms,0);
});
test('quiet but audible recordings retain bounded gain and clipping stays bounded',async()=>{
 const quiet=await encodeSpeechWav(sound(1,.005)).arrayBuffer(),clipped=await encodeSpeechWav(sound(1,2)).arrayBuffer();
 const values=Array.from({length:16000},(_,i)=>new DataView(quiet).getInt16(44+i*2,true));assert.ok(Math.max(...values)>1000&&Math.max(...values)<1400);
 const clipValues=Array.from({length:16000},(_,i)=>new DataView(clipped).getInt16(44+i*2,true));assert.equal(Math.max(...clipValues),32767);assert.equal(Math.min(...clipValues),-32768);
});
test('empty and undecodable containers stop before provider upload',async()=>{
 await assert.rejects(()=>prepareRecording(new Blob([]),{}),/did not capture/);
 await assert.rejects(()=>prepareRecording(new Blob([new Uint8Array(512)]),{decodeAudioData:async()=>{throw new Error('decode failed');}}),/could not finish/);
});
test('stop asks recorder to finalize without stopping tracks early',()=>{
 const events=[];const recorder={state:'recording',stop(){events.push('recorder-stop');this.state='inactive';},stream:{getTracks(){throw new Error('Tracks must remain active through final dataavailable');}}};
 stopRecorder(recorder);stopRecorder(recorder);stopRecorder(null);assert.deepEqual(events,['recorder-stop']);
});

test('capture status distinguishes browser pause, muted device, disconnection and absent signal',()=>{
 const {microphoneStatus,meterLevel}=mod.exports,live={readyState:'live',muted:false,enabled:true};
 assert.match(microphoneStatus('suspended',live,5,false),/Resume audio/);
 assert.match(microphoneStatus('running',{...live,muted:true},5,false),/not receiving audio/);
 assert.match(microphoneStatus('running',{...live,readyState:'ended'},5,false),/disconnected/);
 assert.match(microphoneStatus('running',live,5,false),/No input signal/);
 assert.equal(microphoneStatus('running',live,5,true),'Receiving audio');
 assert.equal(meterLevel(0),0);assert.equal(meterLevel(0.00005),0);assert.ok(meterLevel(.001)>0);assert.ok(meterLevel(.001)<meterLevel(.1));assert.equal(meterLevel(1),100);
});
