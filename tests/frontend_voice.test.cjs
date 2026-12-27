const {test}=require("node:test");
const assert=require("node:assert/strict");
const {createVoice}=require("../frontend/voice.js");
function setup(){
  let recognition;
  class Recognition{constructor(){recognition=this;}start(){this.onstart();}abort(){this.onend();}}
  const calls=[],errors=[],states=[],drafts=[];
  const env={webkitSpeechRecognition:Recognition,SpeechSynthesisUtterance:class{constructor(text){this.text=text;}},
    speechSynthesis:{speak(u){calls.push(u)},cancel(){calls.push("cancel")}}};
  const voice=createVoice({onDraft:t=>drafts.push(t),onError:e=>errors.push(e),onState:s=>states.push(s)},env);
  return {voice,calls,states,drafts,errors,get recognition(){return recognition;}};
}
test("microphone creates an editable draft and ignores interim results",()=>{
  const s=setup();assert.equal(s.voice.start(),true);
  assert.equal(s.recognition.lang,"en-IN");
  const interim=Object.assign([{transcript:"yes"}],{isFinal:false});
  const final=Object.assign([{transcript:"Order dosa"}],{isFinal:true});
  s.recognition.onresult({resultIndex:0,results:[interim,final]});
  assert.deepEqual(s.drafts,["Order dosa"]);
  s.recognition.onend();assert.equal(s.voice.listening,false);
});
test("stop ignores stale recognition events",()=>{
  const s=setup();s.voice.start();const old=s.recognition;s.voice.stop();s.voice.start();
  old.onresult({results:[Object.assign([{transcript:"confirm order"}],{isFinal:true})]});
  old.onend();assert.deepEqual(s.drafts,[]);assert.equal(s.voice.listening,true);
});
test("unsupported input and denial show explicit errors",()=>{
  const errors=[];const v=createVoice({onError:t=>errors.push(t)},{});assert.equal(v.start(),false);
  assert.match(errors[0],/not supported/);
  const s=setup();s.voice.start();s.recognition.onerror({error:"not-allowed"});
  assert.equal(s.voice.listening,false);assert.match(s.errors[0],/permission/);
});
test("speech output starts only by explicit call and cleans up on stop",()=>{
  const s=setup();assert.equal(s.calls.length,0);
  let ended=0;assert.equal(s.voice.speak("Cart preview",()=>ended++),true);
  assert.equal(s.calls[0].text,"Cart preview");s.voice.stopSpeaking();
  assert.deepEqual(s.calls.slice(1),["cancel"]);assert.equal(ended,1);
});
test("network errors identify browser service and do not retry",()=>{
  const s=setup();s.voice.start();const original=s.recognition;
  original.onerror({error:"network"});
  assert.equal(s.voice.listening,false);assert.equal(s.recognition,original);
  assert.match(s.errors[0],/browser's service/);
});
test("on-device voice pack check and install never start the microphone",async()=>{
  let current,started=0;const requests=[],drafts=[];
  class Recognition {
    constructor(){current=this;this.processLocally=false;}
    static async available(options){requests.push(["available",options]);return "downloadable";}
    static async install(options){requests.push(["install",options]);return true;}
    start(){started++;this.onstart();}
  }
  const voice=createVoice({onDraft:t=>drafts.push(t)},{SpeechRecognition:Recognition});
  assert.equal(voice.canLocal,true);
  assert.equal(await voice.localAvailability(),"downloadable");
  assert.equal(started,0);assert.equal(requests.length,1);
  assert.equal(await voice.installLocal(),true);assert.equal(started,0);
  assert.deepEqual(requests.map(x=>x[1]),[{langs:["en-US"],processLocally:true},{langs:["en-US"],processLocally:true}]);
  assert.equal(voice.start("en-US",true),true);assert.equal(started,1);assert.equal(current.processLocally,true);
  current.onresult({results:[Object.assign([{transcript:"order dosa"}],{isFinal:true})]});
  assert.deepEqual(drafts,["order dosa"]);
});
test("unsupported local mode never falls back to recording through online engine",async()=>{
  const s=setup();assert.equal(s.voice.canLocal,false);
  assert.equal(await s.voice.localAvailability(),"unavailable");assert.equal(await s.voice.installLocal(),false);
  assert.equal(s.voice.start("en-US",true),false);assert.equal(s.voice.listening,false);
  assert.match(s.errors[0],/not supported/);
});
