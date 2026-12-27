"use strict";
const $ = id => document.getElementById(id);
const money = n => new Intl.NumberFormat("en-IN", {style:"currency", currency:"INR", maximumFractionDigits:0}).format(n);
const state = {token: sessionStorage.getItem("twiggy-token"), conversation: sessionStorage.getItem("twiggy-conversation"), account:null, cart:null, stage:null, confirmationExpiresAt:null, confirmationKind:"none", busy:false, authMode:"login"};
let toastTimer;
const recentKey="twiggy-recent-chats";
let recentChats=[];
try { recentChats=JSON.parse(sessionStorage.getItem(recentKey)||"[]"); if(!Array.isArray(recentChats)) recentChats=[]; } catch {}
function renderRecent(){
  const root=$("recentChats");
  root.replaceChildren();
  if(!recentChats.length){root.append(el("p","","No conversations yet"));return;}
  for(const chat of recentChats){
    if(!chat || typeof chat.id!=="string" || typeof chat.title!=="string")continue;
    const button=el("button","recent-chat",chat.title);
    button.type="button";button.title=chat.title;
    button.setAttribute("aria-current",String(chat.id===state.conversation));
    button.disabled=state.busy||!state.token;
    button.onclick=()=>openRecent(chat.id);
    root.append(button);
  }
}
function rememberChat(id,title){
  if(!id)return;
  const old=recentChats.find(c=>c?.id===id);
  recentChats=[{id,title:old?.title||title.slice(0,100)},...recentChats.filter(c=>c?.id!==id)].slice(0,6);
  sessionStorage.setItem(recentKey,JSON.stringify(recentChats));renderRecent();
}
async function openRecent(id){
  if(!state.token||state.busy||id===state.conversation)return;
  state.busy=true;controls();
  try{
    const history=await api("/api/genie/conversations/"+encodeURIComponent(id));
    stopTracking();voice.stop();voice.stopSpeaking();setConversation(id);
    $("messages").replaceChildren();show("welcome",!history.messages.length);
    renderHistoryMessages(history);
    renderCart(history.cart);setStage(history.confirmation_stage,history.confirmation_expires_at);
    if(history.last_order)attachTracking(history.last_order,$("messages"));
    if(history.messages[0]?.text)rememberChat(id,history.messages[0].text);
  }catch(e){toast(e.message);}
  finally{state.busy=false;controls();scrollChat();}
}
const shell=document.querySelector(".app-shell");
let dark=false;try{dark=localStorage.getItem("twiggy-theme")==="dark";}catch{}
function applyTheme(){
  document.documentElement.dataset.theme=dark?"dark":"light";
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content",dark?"#111b18":"#f8f7f3");
  $("themeToggle").setAttribute("aria-pressed",String(dark));
  $("themeToggle").setAttribute("aria-label",dark?"Light theme":"Dark theme");
  $("themeToggle").title=dark?"Light theme":"Dark theme";
  $("themeToggle").textContent=dark?"☀":"☾";
}
$("themeToggle").onclick=()=>{dark=!dark;applyTheme();try{localStorage.setItem("twiggy-theme",dark?"dark":"light");}catch{}};
applyTheme();
$("toggleSidebar").onclick=()=>{
  const collapsed=shell.classList.toggle("sidebar-collapsed");
  $("toggleSidebar").setAttribute("aria-expanded",String(!collapsed));
  $("toggleSidebar").setAttribute("aria-label",collapsed?"Expand sidebar":"Collapse sidebar");
};

const trackingCards=new Map();
const voice=GenieVoice.createVoice({
  onDraft:text=>{
    if(!state.token||state.busy)return;
    const input=$("chatInput");
    input.value=(input.value.trim() ? input.value.trim()+" "+text : text).slice(0,2000);
    input.focus();
    $("voiceStatus").textContent="Voice draft ready. Review it before sending.";
    show("voiceStatus",true);
  },
  onState:mode=>{
    $("micBtn").setAttribute("aria-pressed",String(mode!=="idle"));
    $("micBtn").textContent=mode==="idle"?"Mic":"Stop";
    $("micBtn").setAttribute("aria-label",mode==="idle"?"Start voice input":"Stop voice input");
    if(mode!=="idle"){
      $("voiceStatus").textContent=mode==="listening"?"Listening... Speak your request.":"Starting microphone...";
      show("voiceStatus",true);
    }else if($("voiceStatus").textContent.startsWith("Listening")||$("voiceStatus").textContent.startsWith("Starting")){
      show("voiceStatus",false);
    }
  },
  onError:(message,code)=>{ showVoiceError(message,code); }
});
function showVoiceError(message,code){
  const status=$("voiceStatus");status.textContent=message;show("voiceStatus",true);
  if(!["network","service-not-allowed","local-unavailable"].includes(code))return;
  status.append(el("span","voice-help"," You can use keyboard dictation (Windows + H on a PC, or your phone keyboard mic)."));
  if(!voice.canLocal||code==="local-unavailable")return;
  // On-device processing is optional and never downloads a pack or opens the mic automatically.
  const lang="en-US";
  function action(label,handler){
    const button=el("button","voice-fallback",label);button.type="button";
    button.onclick=async()=>{
      if(state.busy||!state.token||voice.listening)return;
      const token=state.token;button.disabled=true;
      const current=()=>button.isConnected&&!status.classList.contains("hidden")&&state.token===token&&!state.busy;
      try{await handler(current,button);}finally{if(button.isConnected)button.disabled=false;}
    };status.append(button);return button;
  }
  function ready(current,button){
    if(!current())return;button.remove();
    status.append(el("span","voice-help"," On-device English (US) is ready."));
    action("Start local mic",()=>{voice.stopSpeaking();voice.start(lang,true);});
  }
  action("Check on-device voice",async(current,button)=>{
    const availability=await voice.localAvailability(lang);
    if(!current())return;
    if(availability==="available"){ready(current,button);return;}
    button.remove();
    if(availability==="downloadable"||availability==="downloading"){
      status.append(el("span","voice-help"," Your browser needs an English (US) speech pack."));
      action("Install voice pack",async(isCurrent,installButton)=>{
        const installed=await voice.installLocal(lang);
        if(!isCurrent())return;
        if(installed)ready(isCurrent,installButton);
        else{installButton.remove();status.append(el("span","voice-help"," The speech pack could not be installed. Use keyboard dictation instead."));}
      });
    }else status.append(el("span","voice-help"," On-device speech is unavailable in this browser."));
  });
}
function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}
function foodIndicator(type){
  const label=type==="veg"?"Vegetarian":type==="egg"?"Contains egg":"Non-vegetarian";
  const indicator=el("span","food-dot"+(type==="veg"?"":type==="egg"?" nonveg egg":" nonveg"));
  indicator.setAttribute("role","img");
  indicator.setAttribute("aria-label",label);
  indicator.title=label;
  return indicator;
}
function show(id, visible) { $(id).classList.toggle("hidden", !visible); }
function toast(message) {
  $("toast").textContent = message; show("toast", true);
  clearTimeout(toastTimer); toastTimer = setTimeout(() => show("toast", false), 5000);
}
function setConversation(id) {
  state.conversation = id;
  if (id) sessionStorage.setItem("twiggy-conversation", id);
  else sessionStorage.removeItem("twiggy-conversation");
}
function resetSession() {
  cartDrawer.close({restore:false});
  stopTracking();voice.stop();voice.stopSpeaking();show("voiceStatus",false);groupUI.reset();
  state.token = null; state.account = null; state.cart = null; recentChats=[];sessionStorage.removeItem(recentKey);renderRecent(); sessionStorage.removeItem("twiggy-token");
  setConversation(null); setStage(null); $("messages").replaceChildren(); show("welcome", true);
  $("accountName").textContent = "Guest"; $("accountCity").textContent = "Not signed in";
  $("locationText").textContent = "Choose your city"; renderCart(null);
  for (const id of ["profileDialog","ordersDialog"]) if ($(id).open) $(id).close();
  if (!$("authDialog").open) $("authDialog").showModal();
}
async function request(path, options = {}, auth = true) {
  const headers = {"Accept":"application/json", ...(options.headers || {})};
  if (options.body) headers["Content-Type"] = "application/json";
  const requestToken=state.token;
  if (auth && requestToken) headers.Authorization = "Bearer " + requestToken;
  const response = await fetch(path, {...options, headers});
  if (!response.ok) {
    if (response.status === 401 && auth && state.token===requestToken) resetSession();
    let message = "Request failed (" + response.status + ")";
    try {
      const detail = (await response.json()).detail;
      if (typeof detail === "string") message = detail;
      else if (detail?.message) message = detail.message;
      else if (Array.isArray(detail)) message = detail.map(x => x.msg).join("; ");
    } catch {}
    throw new Error(message);
  }
  return response;
}
async function api(path, method = "GET", body, auth = true) {
  const response = await request(path, {method, ...(body === undefined ? {} : {body:JSON.stringify(body)})}, auth);
  return response.status === 204 ? null : response.json();
}
function profileValues(prefix) {
  return {city:$(prefix+"City").value, diet:$(prefix+"Diet").value,
    allergens:$(prefix+"Allergens").value.split(",").map(x=>x.trim()).filter(Boolean),
    budget:$(prefix+"Budget").value ? Number($(prefix+"Budget").value) : null};
}
function accountUI() {
  const a = state.account;
  $("accountName").textContent = a.email ? a.email.split("@")[0] : "Demo guest";
  $("accountCity").textContent = a.profile.city + " / " + a.profile.diet;
  $("locationText").textContent = a.profile.city;
}
function authMode(mode) {
  state.authMode = mode;
  for (const m of ["login","signup","demo"]) {
    $(m+"Tab").classList.toggle("active", m===mode);
    $(m+"Tab").setAttribute("aria-selected", String(m===mode));
  }
  show("credentialFields", mode !== "demo"); show("authProfile", mode !== "login");
  $("email").required = $("password").required = mode !== "demo";
  $("password").minLength = mode === "signup" ? 8 : 1;
  $("password").autocomplete = mode === "signup" ? "new-password" : "current-password";
  $("authSubmit").textContent = {login:"Sign in", signup:"Create account", demo:"Start demo"}[mode];
  show("authError", false);
}
async function loadAccount() {
  state.account = await api("/api/profile"); accountUI();
  renderCart(await api("/api/cart"));
  if (state.conversation) {
    try {
      const history = await api("/api/genie/conversations/"+encodeURIComponent(state.conversation));
      $("messages").replaceChildren();
      renderHistoryMessages(history);
      if(history.messages[0]?.text)rememberChat(state.conversation,history.messages[0].text);
      renderCart(history.cart); setStage(history.confirmation_stage,history.confirmation_expires_at);
      if(history.last_order) attachTracking(history.last_order,$("messages"));
    } catch (error) { setConversation(null); setStage(null); toast(error.message); }
  }
}
$("authDialog").addEventListener("cancel", e=>e.preventDefault());
for (const m of ["login","signup","demo"]) $(m+"Tab").onclick = ()=>authMode(m);
$("authForm").onsubmit = async e => {
  e.preventDefault(); $("authSubmit").disabled = true; show("authError", false);
  try {
    const mode = state.authMode;
    const credentials = {email:$("email").value, password:$("password").value};
    const data = mode==="demo" ? profileValues("auth") : mode==="signup" ? {...credentials, profile:profileValues("auth")} : credentials;
    const result = await api(mode==="demo" ? "/api/eval/token" : "/api/auth/"+mode,"POST",data,false);
    state.token = result.token; sessionStorage.setItem("twiggy-token",result.token);
    setConversation(null); await loadAccount(); $("password").value = ""; $("authDialog").close();groupUI.maybeInvite();
  } catch (error) { $("authError").textContent=error.message; show("authError",true); }
  finally { $("authSubmit").disabled=false; }
};
function setStage(stage,expiresAt=null) {
  state.stage = stage || null;
  state.confirmationExpiresAt=Number.isFinite(expiresAt)?expiresAt:null;
  refreshConfirmation();
}
function refreshConfirmation() {
  const status=GenieStream.confirmationState(state.stage,state.confirmationExpiresAt,state.cart);
  const kind=status.kind, changed=kind!==state.confirmationKind;
  state.confirmationKind=kind;
  show("confirmation",kind!=="none");
  if(kind==="none")return kind;
  const title={first:"Ready to order?", "first-high":"High-value order", second:"Final high-value confirmation", expired:"Order preview expired"}[kind];
  const copy={first:"Review your demo order before placing it.", "first-high":"Step 1 of 2. This will not place the order.", second:"Step 2 of 2. Confirm again to place the demo order.", expired:"Review your bag again before confirming."}[kind];
  const label={first:"Confirm order", "first-high":"Continue",second:"Confirm again",expired:"Review again"}[kind];
  if(changed || $("confirmationTitle").textContent!==title) $("confirmationTitle").textContent=title;
  const total=copy+" Total: "+money(state.cart?.total||0)+(state.cart?.eta_minutes!=null?" · "+state.cart.eta_minutes+" min ETA":"")+".";
  if($("confirmationText").textContent!==total) $("confirmationText").textContent=total;
  const items=state.cart?.items||[], summary=items.slice(0,3).map(x=>x.quantity+" × "+x.dish.name).join(" · ")+(items.length>3?" · +"+(items.length-3)+" more":"");
  if($("confirmationItems").textContent!==summary) $("confirmationItems").textContent=summary;
  $("confirmBtn").textContent=label;
  $("declineBtn").textContent=kind==="expired"?"Dismiss":"Not yet";
  $("confirmation").dataset.kind=kind;
  const left=status.remaining;
  $("confirmationExpiry").textContent=kind!=="expired"&&left!==null?"Preview expires in "+Math.floor(left/60)+":"+String(left%60).padStart(2,"0"):"";
  return kind;
}
function controls() {
  for (const id of ["sendBtn","confirmBtn","declineBtn","newChat","mobileNewChat","logoutBtn","profileNav","mobileProfile","locationButton","profileLogout"]) if ($(id)) $(id).disabled = state.busy || !state.token;
  $("micBtn").disabled=state.busy || !state.token || !voice.canRecognize;
  $("micBtn").title=voice.canRecognize?"Voice input (browser speech service)":"Voice input unavailable; type your message";
  $("reviewBtn").disabled = state.busy || !state.cart?.checkout_ready;
  $("clearCart").disabled = state.busy || !state.cart?.items.length;
  $("cartBody").querySelectorAll("button").forEach(b=>b.disabled=state.busy);
  $("messages").querySelectorAll(".choice-add").forEach(b=>b.disabled=state.busy||!state.token||b.dataset.expired==="true");
  renderRecent();
  cartDrawer.ensureFocus();
}
function renderCart(cart) {
  if (state.cart && cart && state.cart.revision !== cart.revision) setStage(null);
  state.cart=cart;
  const lines=cart?.items || [], count=lines.reduce((n,x)=>n+x.quantity,0);
  $("cartCount").textContent = $("cartBadge").textContent = count;
  $("mobileBagCount").textContent=count;$("mobileBagTotal").textContent=money(cart?.total||0);show("mobileBagSummary",count>0);$("mobileCart").setAttribute("aria-label","Open bag, "+count+" items");
  $("subtotal").textContent=money(cart?.subtotal||0); $("cartTotal").textContent=money(cart?.total||0);
  $("cartEta").textContent=cart?.eta_minutes != null ? cart.eta_minutes+" min" : "-";
  const body=$("cartBody"); body.replaceChildren();
  if (!lines.length) {
    const div=el("div","cart-empty"); div.append(el("span","empty-icon","+"),el("strong","","Your cart is empty"),el("p","","Tell Genie what you'd like to eat to get started.")); body.append(div);
  }
  for (const line of lines) {
    const item=el("div","cart-line"), name=el("div","line-meta");
    name.append(foodIndicator(line.dish.veg_type),el("strong","",line.dish.name));
    const bottom=el("div","line-bottom"), stepper=el("div","stepper");
    const minus=el("button","","-"), plus=el("button","","+");
    minus.setAttribute("aria-label","Decrease "+line.dish.name); plus.setAttribute("aria-label","Increase "+line.dish.name);
    minus.onclick=()=>mutateCart("/api/cart/items/"+line.dish.id,"PATCH",{quantity:line.quantity-1});
    plus.onclick=()=>mutateCart("/api/cart/items/"+line.dish.id,"PATCH",{quantity:line.quantity+1});
    stepper.append(minus,el("span","",line.quantity),plus); bottom.append(stepper,el("strong","",money(line.line_total)));
    item.append(name,el("small","",money(line.dish.price)+" each / "+line.eta_minutes+" min"),bottom);
    body.append(item);
  }
  for (const issue of cart?.issues || []) body.append(el("div","cart-warning",issue.message));
  if (cart?.requires_extra_confirmation) body.append(el("div","cart-warning","Orders over INR 2,000 require two confirmations."));
  controls();
}
async function mutateCart(path, method, data) {
  if (state.busy) return;
  retireChoices();
  state.busy=true; controls();
  try { renderCart(await api(path,method,data)); setStage(null); }
  catch (e) { toast(e.message); }
  finally { state.busy=false; controls(); }
}
function scrollChat() { $("chatScroll").scrollTop=$("chatScroll").scrollHeight; }
function appendMessage(role,text) {
  show("welcome",false);
  const message=el("article","message "+role);
  if (role==="assistant") {
    const textNode=el("div","assistant-text",text), trace=el("div","trace"), content=el("div","assistant-content");
    const details=el("details","trace-details"),summary=el("summary","trace-summary","Tool activity");
    details.hidden=true;details.append(summary,trace);
    content.append(textNode,details); message.append(el("span","genie-avatar","G"),content);
    $("messages").append(message); scrollChat(); return {text:textNode,trace,content};
  }
  message.append(el("div","user-text",text)); $("messages").append(message); scrollChat(); return {};
}
function retireChoices(){
  $("messages").querySelectorAll(".choice-add").forEach(b=>{b.dataset.expired="true";b.disabled=true;});
}
function renderHistoryMessages(history){
  let last=null;
  for(const m of history.messages){const bubble=appendMessage(m.role,m.text);if(m.role==="assistant"){addReadAloud(bubble,m.text);last=bubble;}}
  if(last)renderChoices(last,history.suggestions);
}
function renderChoices(bubble,suggestions){
  if(!Array.isArray(suggestions)||!suggestions.length)return;
  // The structured cards already show all prices and names; keep the text intro concise.
  const intro=bubble.text.textContent.split(":",1)[0];
  bubble.text.textContent=intro+". Choose a dish or type its option number to add it to your bag.";
  if(intro.includes("Open-Meteo")){
    const credit=el("a","weather-credit","Weather data: Open-Meteo (CC BY 4.0)");
    credit.href="https://open-meteo.com/en/license";credit.target="_blank";credit.rel="noopener noreferrer";
    bubble.content.append(credit);
  }
  const list=el("div","dish-choices");
  for(const [index,dish] of suggestions.entries()){
    const card=el("div","dish-choice"),info=el("div","dish-choice-info"),heading=el("div","dish-choice-heading");
    heading.append(el("span","choice-index",index+1),foodIndicator(dish.veg_type),el("strong","",dish.name));
    info.append(heading,el("small","",dish.restaurant),el("small","",money(dish.price*dish.quantity)+(dish.quantity>1?" · "+dish.quantity+" portions":"")+" · "+dish.eta_minutes+" min"));
    const button=el("button","choice-add","Add to bag");button.type="button";
    button.setAttribute("aria-label","Add "+dish.quantity+" "+dish.name+" from "+dish.restaurant+" to bag");
    button.onclick=()=>sendMessage("Add "+dish.quantity+" × "+dish.name+" from "+dish.restaurant,dish.selection_id);
    card.append(info,button);list.append(card);
  }
  bubble.content.append(list);controls();
}
function updateTrace(container,data) {
  let chip = [...container.children].reverse().find(x=>x.dataset.name===data.name && x.dataset.status==="running");
  if (!chip || data.status==="running") {chip=el("span","trace-chip"); container.append(chip);}
  chip.dataset.name=data.name; chip.dataset.status=data.status;
  chip.className="trace-chip "+data.status;
  chip.textContent=(data.status==="success"?"Done: ":data.status==="error"?"Failed: ":"Running: ")+GenieStream.toolLabel(data.name);
  chip.title=data.name+" — "+(data.summary || data.status)+(Number.isFinite(data.latency_ms)?" ("+data.latency_ms+" ms)":"");
  const operations=[...container.children],completed=operations.filter(c=>c.dataset.status==="success").length,failed=operations.filter(c=>c.dataset.status==="error").length,running=operations.filter(c=>c.dataset.status==="running").length;
  const details=container.parentElement;details.hidden=false;
  details.querySelector("summary").textContent=[completed?completed+" completed":"",running?running+" running":"",failed?failed+" failed":""].filter(Boolean).join(" · ")+" — Tool activity";
}
async function sendMessage(text,selectionId=null) {
  text=text.trim();
  if (!text || state.busy || !state.token) return;
  voice.stop();voice.stopSpeaking();show("voiceStatus",false);
  retireChoices();
  state.busy=true; controls(); $("chatInput").value=""; setStage(null);
  appendMessage("user",text); const bubble=appendMessage("assistant","Understanding your request…");
  bubble.text.classList.add("thinking");
  let done=false, streamed=false;
  const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),65000);
  try {
    const response=await request("/api/genie/chat/stream", {method:"POST",signal:controller.signal,headers:{Accept:"text/event-stream"},body:JSON.stringify({message:text,conversation_id:state.conversation,...(selectionId?{selection_id:selectionId}:{})})});
    if (!response.body) throw new Error("Streaming unavailable");
    const reader=response.body.getReader(), decoder=new TextDecoder();
    const parser=GenieStream.createParser((event,data)=>{
      if (event==="tool") {
        updateTrace(bubble.trace,data);
        if(!streamed&&data.status==="running") bubble.text.textContent=GenieStream.toolLabel(data.name)+"…";
      }
      if (event==="delta") { if (!streamed) {bubble.text.textContent="";bubble.text.classList.remove("thinking");} streamed=true; bubble.text.append(document.createTextNode(data.text)); }
      if (event==="done") {
        done=true; bubble.text.classList.remove("thinking");bubble.text.textContent=data.text; setConversation(data.conversation_id);rememberChat(data.conversation_id,text);
        renderCart(data.cart); setStage(data.confirmation_stage,data.confirmation_expires_at);
        if(data.planner_status!=="not_needed"){
          $("modeBadge").textContent=data.mode==="llm"?"AI planner":data.planner_status==="not_configured"?"Rule-based Genie":"Rule fallback";
          $("modeBadge").title=data.planner_status==="provider_ok"?"Valid model plan":"Planner: "+(data.planner_status||"deterministic");
        }
        addReadAloud(bubble,data.text);
        renderChoices(bubble,data.suggestions);
        if(data.order) attachTracking(data.order,bubble.content);
      }
      if (event==="error") throw new Error(data.message || "Chat failed");
      scrollChat();
    });
    try {
      for (;;) {
        const part=await reader.read();
        if (part.done) break;
        parser.push(decoder.decode(part.value,{stream:true}));
      }
      parser.push(decoder.decode()); parser.finish();
    } finally { reader.releaseLock(); }
    if (!done) throw new Error("Response interrupted");
  } catch (error) {
    controller.abort();
    if (!done) {
      bubble.text.classList.remove("thinking");
      bubble.text.textContent=(error.name==="AbortError"?"Connection timed out. The server may still have processed your request":error.message)+". Check your cart and orders before retrying.";
      if(state.token) try {const cartResponse=await request("/api/cart",{signal:AbortSignal.timeout(8000)});renderCart(await cartResponse.json());}catch{}
    }
  } finally {clearTimeout(timeout);state.busy=false; controls(); scrollChat();}
}
let voiceConsent=false;
$("micBtn").onclick=()=>{
  if(!state.token||state.busy||!voice.canRecognize)return;
  if(voice.listening){voice.stop();return;}
  if(!voiceConsent){
    if(!confirm("Voice input uses your browser's speech recognition service, which may process audio online. Twiggy receives only the edited text you send. Continue?"))return;
    voiceConsent=true;
  }
  voice.stopSpeaking();
  voice.start("en-IN");
};
function addReadAloud(bubble,text){
  if(!voice.canSpeak||!bubble.content||!text)return;
  const button=el("button","read-aloud","Read aloud");
  button.type="button";button.setAttribute("aria-pressed","false");
  button.onclick=()=>{
    if(button.getAttribute("aria-pressed")==="true"){voice.stopSpeaking();return;}
    voice.stop();
    const reset=()=>{button.textContent="Read aloud";button.setAttribute("aria-pressed","false");};
    button.textContent="Stop reading";button.setAttribute("aria-pressed","true");
    if(!voice.speak(text,reset))reset();
  };
  bubble.content.append(button);
}
window.addEventListener("pagehide",()=>{voice.stop();voice.stopSpeaking();stopTracking();});
$("chatForm").onsubmit=e=>{e.preventDefault();sendMessage($("chatInput").value);};
$("chatInput").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("chatForm").requestSubmit();}};
document.querySelectorAll(".suggestion").forEach(b=>b.onclick=()=>sendMessage(b.dataset.prompt));
$("reviewBtn").onclick=()=>{closeCart();sendMessage("checkout");};
$("clearCart").onclick=()=>{if(confirm("Clear your cart?")) mutateCart("/api/cart","DELETE");};
$("confirmBtn").onclick=()=>{const before=state.confirmationKind,kind=refreshConfirmation();if(kind==="expired"){if(before==="expired")sendMessage("checkout");return;}if(kind!=="none")sendMessage("yes");};
$("declineBtn").onclick=()=>{if(refreshConfirmation()==="expired")setStage(null);else if(state.confirmationKind!=="none")sendMessage("no");};
setInterval(()=>{if(state.stage&&!state.busy)refreshConfirmation();},1000);
function newChat() {if(state.busy)return;stopTracking();voice.stop();voice.stopSpeaking();show("voiceStatus",false);setConversation(null);setStage(null);$("messages").replaceChildren();show("welcome",true);$("chatInput").focus();}
$("newChat").onclick=newChat;
if($("mobileNewChat"))$("mobileNewChat").onclick=newChat;
$("chatNav").onclick=()=> $("chatInput").focus(); $("mobileChat").onclick=()=> $("chatInput").focus();
$("logoutBtn").onclick=async()=>{if(state.busy)return;try{await api("/api/auth/logout","POST");resetSession();}catch(e){toast(e.message);}};
const cartDrawer=GenieDrawer.createCartDrawer({
  panel:$("cartPanel"),overlay:$("drawerOverlay"),closeButton:$("closeCart"),
  triggers:[$("mobileCart"),$("mobileBagSummary")],
  background:[document.querySelector(".sidebar"),document.querySelector(".chat-region")],
  desktop:()=>matchMedia("(min-width:1024px)").matches,
  isVisible:node=>node.getClientRects().length>0&&getComputedStyle(node).visibility!=="hidden",
  activeElement:()=>document.activeElement,
  expandDesktop:()=>shell.classList.remove("cart-collapsed"),
  focusFallback:()=>matchMedia("(min-width:1024px)").matches?$("closeCart"):$("chatInput")
});
function openCart(event){cartDrawer.open(event?.currentTarget);}
function closeCart(){cartDrawer.close();}
$("mobileCart").onclick=openCart;$("mobileBagSummary").onclick=openCart;
$("closeCart").onclick=()=>{if(matchMedia("(min-width:1024px)").matches){shell.classList.add("cart-collapsed");$("mobileCart").focus();}else closeCart();};
$("drawerOverlay").onclick=closeCart;
window.addEventListener("resize",()=>cartDrawer.onResize());
window.addEventListener("keydown",event=>cartDrawer.keydown(event));
function openProfile() {
  if(!state.account || state.busy)return;
  const p=state.account.profile;
  $("profileCity").value=p.city; $("profileDiet").value=p.diet; $("profileAddress").value=p.address || "";
  $("profileAllergens").value=p.allergens.join(", "); $("profileBudget").value=p.budget ?? "";
  show("profileError",false); $("profileDialog").showModal();
}
$("profileNav").onclick=openProfile; $("mobileProfile").onclick=openProfile; $("locationButton").onclick=openProfile; $("profileLogout").onclick=()=>{$("profileDialog").close();$("logoutBtn").click();};
$("closeProfile").onclick=()=> $("profileDialog").close();
$("profileForm").onsubmit=async e=>{
  e.preventDefault(); if(state.busy)return; state.busy=true;controls();
  try{
    const p={...profileValues("profile"),address:$("profileAddress").value.trim() || null};
    const old=state.account.profile;
    if(p.city===old.city && p.address===old.address){p.lat=old.lat;p.lng=old.lng;}
    state.account.profile=await api("/api/profile","PUT",p);accountUI();
    setStage(null);renderCart(await api("/api/cart"));$("profileDialog").close();toast("Preferences saved.");
  }catch(err){$("profileError").textContent=err.message;show("profileError",true);}
  finally{state.busy=false;controls();}
};
const steps=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"];
const terminalStatuses=new Set(["DELIVERED","CANCELLED"]);
const statusNames={PLACED:"Order placed",ACCEPTED:"Restaurant accepted",PREPARING:"Preparing your food",OUT_FOR_DELIVERY:"Out for delivery",DELIVERED:"Delivered",CANCELLED:"Cancelled"};
function stopTracking(){
  for(const entry of trackingCards.values()) entry.controller?.abort();
  trackingCards.clear();
}
function paintTracking(entry,status){
  if(terminalStatuses.has(entry.status) && status!==entry.status) return;
  if(status!=="CANCELLED" && steps.indexOf(status)<steps.indexOf(entry.status)) return;
  entry.status=status;
  entry.label.textContent=statusNames[status]||status;
  entry.progress.replaceChildren();
  if(status!=="CANCELLED"){
    steps.forEach((step,i)=>{
      const dot=el("span",i<=steps.indexOf(status)?"done":"",statusNames[step]);
      if(step===status) dot.setAttribute("aria-current","step");
      entry.progress.append(dot);
    });
  }
  entry.cancel.hidden=!["PLACED","ACCEPTED","PREPARING"].includes(status);
  entry.retry.hidden=true;
  entry.note.textContent=terminalStatuses.has(status)?"Demo order complete.":"Live updates · Accelerated simulator";
}
async function watchTracking(entry){
  if(entry.controller || terminalStatuses.has(entry.status)) return;
  const controller=new AbortController();
  entry.controller=controller;
  entry.retry.hidden=true;
  entry.note.textContent="Connecting to live tracking...";
  try{
    const response=await request("/api/orders/"+encodeURIComponent(entry.id)+"/stream",{signal:controller.signal,headers:{Accept:"text/event-stream"}});
    const reader=response.body.getReader(),decoder=new TextDecoder();
    const parser=GenieStream.createParser((event,data)=>{
      if(event==="order" && data.order_id===entry.id) paintTracking(entry,data.status);
      if(event==="error") throw new Error(data.message||"Tracking failed");
      if(event==="timeout") throw new Error("Tracking session expired");
    });
    try{
      while(true){
        const part=await reader.read();
        if(part.done) break;
        parser.push(decoder.decode(part.value,{stream:true}));
      }
      parser.push(decoder.decode());parser.finish();
    }finally{try{await reader.cancel();}catch{}reader.releaseLock();}
    if(!terminalStatuses.has(entry.status)) throw new Error("Live connection ended");
  }catch(error){
    if(!controller.signal.aborted && !terminalStatuses.has(entry.status)){
      entry.note.textContent="Live updates paused. Reconnect to refresh status.";
      entry.retry.hidden=false;
    }
  }finally{if(entry.controller===controller)entry.controller=null;}
}
function attachTracking(order,container){
  let entry=trackingCards.get(order.order_id);
  if(entry){paintTracking(entry,order.status);if(!terminalStatuses.has(entry.status))watchTracking(entry);return;}
  const card=el("section","tracking-card"),head=el("div","tracking-head");
  const label=el("strong","tracking-status"),note=el("small","tracking-note"),progress=el("div","tracking-steps");
  label.setAttribute("role","status");label.setAttribute("aria-live","polite");
  const cancel=el("button","outline-button","Cancel order"),retry=el("button","outline-button","Reconnect");
  const actions=el("div","tracking-actions");
  actions.append(cancel,retry);head.append(el("span","tracking-mark","✓"),label);
  card.append(head,el("small","tracking-id",order.order_id),
              el("div","order-lines",order.snapshot.cart.items.map(x=>x.quantity+" x "+x.dish.name).join(", ")),
              el("strong","",money(order.snapshot.cart.total)),progress,note,actions);
  container.append(card);
  entry={id:order.order_id,status:order.status,controller:null,label,note,progress,cancel,retry};
  trackingCards.set(entry.id,entry);
  retry.onclick=()=>watchTracking(entry);
  cancel.onclick=async()=>{
    if(!confirm("Cancel this order?"))return;
    cancel.disabled=true;
    try{const updated=await api("/api/orders/"+encodeURIComponent(entry.id)+"/cancel","POST");paintTracking(entry,updated.status);entry.controller?.abort();}
    catch(error){toast(error.message);if(state.token)try{const latest=await api("/api/orders/"+encodeURIComponent(entry.id));paintTracking(entry,latest.status);}catch{}}
    finally{cancel.disabled=false;}
  };
  paintTracking(entry,order.status);
  watchTracking(entry);
  scrollChat();
}
async function loadOrders() {
  const list=$("orderList");
  try{
    const orders=await api("/api/orders");
    list.replaceChildren();
    if(!orders.length) list.append(el("p","","No orders yet."));
    for(const order of orders){
      const card=el("article","order-card"), top=el("div","order-top");
      top.append(el("strong","",order.order_id),el("span","status-label",order.status.replaceAll("_"," ")));
      const details=el("div","order-lines",order.snapshot.cart.items.map(x=>x.quantity+" x "+x.dish.name).join(", "));
      card.append(top,details,el("strong","",money(order.snapshot.cart.total)));
      if(order.status!=="CANCELLED"){
        const timeline=el("div","timeline");
        steps.forEach((s,i)=>timeline.append(el("span",i<=steps.indexOf(order.status)?"done":"",s.replaceAll("_"," "))));
        card.append(timeline);
      }
      if(["PLACED","ACCEPTED","PREPARING"].includes(order.status)){
        const button=el("button","outline-button","Cancel order");
        button.onclick=async()=>{if(!confirm("Cancel this order?"))return;button.disabled=true;try{await api("/api/orders/"+encodeURIComponent(order.order_id)+"/cancel","POST");await loadOrders();}catch(e){toast(e.message);button.disabled=false;}};
        card.append(button);
      }
      list.append(card);
    }
  }catch(e){list.replaceChildren(el("p","",e.message));}
}
function openOrders(){if(!state.token)return;$("ordersDialog").showModal();loadOrders();}
$("ordersNav").onclick=openOrders;$("mobileOrders").onclick=openOrders;$("closeOrders").onclick=()=> $("ordersDialog").close();
setInterval(async ()=>{
  if(!state.token||state.busy)return;
  if($("ordersDialog").open) await loadOrders();
},5000);
const groupUI=GenieGroups.createGroupUI({api,renderCart,toast,hasSession:()=>!!state.token,onTransferred:()=>setStage(null)});
(async ()=>{
  authMode("login");controls();
  if(state.token){try{await loadAccount();groupUI.maybeInvite();}catch(e){resetSession();toast(e.message);}}
  else resetSession();
})();
