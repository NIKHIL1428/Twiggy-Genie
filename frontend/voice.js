(function(root){
  "use strict";
  function createVoice({onDraft=()=>{},onState=()=>{},onError=()=>{}}={},env=root){
    const Engine=env.SpeechRecognition || env.webkitSpeechRecognition;
    const synthesizer=env.speechSynthesis;
    const Utterance=env.SpeechSynthesisUtterance;
    const canLocal=!!Engine && typeof Engine.available==="function" && typeof Engine.install==="function";
    let active=null,spoken=null;
    // Each recognition has its own identity. Aborted or late events cannot change a new draft.
    function stop(){
      const current=active; active=null;
      if(current){ try{current.abort();}catch{} onState("idle"); }
    }
    async function localAvailability(lang="en-US"){
      if(!canLocal)return "unavailable";
      try{return await Engine.available({langs:[lang],processLocally:true});}catch{return "unavailable";}
    }
    async function installLocal(lang="en-US"){
      if(!canLocal)return false;
      try{return (await Engine.install({langs:[lang],processLocally:true}))===true;}catch{return false;}
    }
    function start(lang="en-IN",local=false){
      if(!Engine){onError("Voice input is not supported in this browser. You can type instead.");return false;}
      if(active){stop();return false;}
      let recognizer;
      try{
        recognizer=new Engine();
        if(local){
          if(!canLocal||!("processLocally" in recognizer)){onError("On-device recognition is not supported in this browser.","local-unavailable");return false;}
          recognizer.processLocally=true;
          if(recognizer.processLocally!==true){onError("Could not enable on-device recognition.","local-unavailable");return false;}
        }
        recognizer.lang=lang;recognizer.continuous=false;
        recognizer.interimResults=false;recognizer.maxAlternatives=1;
        active=recognizer;
        recognizer.onstart=()=>{if(active===recognizer)onState("listening");};
        recognizer.onresult=event=>{
          if(active!==recognizer)return;
          const parts=[];
          for(let i=event.resultIndex||0;i<event.results.length;i++){
            if(event.results[i].isFinal) parts.push(event.results[i][0].transcript);
          }
          const text=parts.join(" ").trim();
          if(text) onDraft(text.slice(0,2000)); // Never submit or confirm a transaction.
        };
        recognizer.onerror=event=>{
          if(active!==recognizer)return;
          active=null;onState("idle");
          const messages={"not-allowed":"Microphone permission was denied. Allow microphone access in browser site settings.","service-not-allowed":"Speech recognition service is unavailable.","no-speech":"No speech detected. Try again.","audio-capture":"No usable microphone found.","network":"Speech recognition could not connect to the browser's service."};
          if(event.error!=="aborted")onError(messages[event.error]||"Voice recognition failed.",local?"local-unavailable":event.error);
        };
        recognizer.onend=()=>{if(active===recognizer){active=null;onState("idle");}};
        onState("starting");recognizer.start();return true;
      }catch{
        active=null;onState("idle");onError("Could not start the microphone.");return false;
      }
    }
    function stopSpeaking(){
      const old=spoken;spoken=null;
      if(old){try{synthesizer.cancel();}catch{}old.onDone();}
    }
    function speak(text,onDone=()=>{}){
      if(!synthesizer||!Utterance){onError("Read aloud is not supported in this browser.");return false;}
      stopSpeaking();
      const utterance=new Utterance(String(text).slice(0,3000));
      utterance.lang="en-IN";utterance.rate=0.93;
      const current={utterance,onDone};
      spoken=current;
      const finish=()=>{if(spoken===current){spoken=null;onDone();}};
      utterance.onend=finish;
      utterance.onerror=()=>{if(spoken===current){finish();onError("Could not read this response aloud.");}};
      try{synthesizer.speak(utterance);return true;}
      catch{finish();onError("Could not read this response aloud.");return false;}
    }
    return {canRecognize:!!Engine,canSpeak:!!(synthesizer&&Utterance),canLocal,start,stop,speak,stopSpeaking,localAvailability,installLocal,
            get listening(){return !!active;},get speaking(){return !!spoken;}};
  }
  const api={createVoice};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.GenieVoice=api;
})(globalThis);
