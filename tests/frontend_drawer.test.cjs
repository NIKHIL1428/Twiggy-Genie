const {test}=require("node:test");
const assert=require("node:assert/strict");
const {createCartDrawer}=require("../frontend/drawer.js");
function setup(){
  let active,desktop=false,expanded=0;
  const element=(name)=>{
    const attrs={},classes=new Set();
    const node={name,attrs,classes,inert:false,isConnected:true,disabled:false,visible:true,tabIndex:0,
      focus(){active=node;},setAttribute(k,v){attrs[k]=v;},removeAttribute(k){delete attrs[k];},
      classList:{add:x=>classes.add(x),remove:x=>classes.delete(x)}};
    return node;
  };
  const opener=element("bag"),summary=element("summary"),closeButton=element("close"),review=element("review"),panel=element("panel"),overlay=element("overlay"),sidebar=element("sidebar"),chat=element("chat"),fallback=element("fallback");
  panel.querySelectorAll=()=>[closeButton,review];panel.contains=e=>[closeButton,review].includes(e);overlay.classes.add("hidden");
  const drawer=createCartDrawer({panel,overlay,closeButton,triggers:[opener,summary],background:[sidebar,chat],desktop:()=>desktop,isVisible:n=>n.visible,activeElement:()=>active,expandDesktop:()=>expanded++,focusFallback:()=>fallback});
  return {drawer,opener,summary,closeButton,review,panel,overlay,sidebar,chat,fallback,get active(){return active},set desktop(v){desktop=v;},get expanded(){return expanded;}};
}
function key(drawer,key,shiftKey=false){
  let prevented=false;drawer.keydown({key,shiftKey,preventDefault(){prevented=true;}});return prevented;
}
test("mobile cart announces dialog, disables background, and focuses close",()=>{
  const s=setup();s.drawer.open(s.summary);
  assert.equal(s.panel.attrs.role,"dialog");assert.equal(s.panel.attrs["aria-modal"],"true");
  assert.equal(s.sidebar.inert,true);assert.equal(s.chat.inert,true);
  assert.equal(s.active,s.closeButton);assert.equal(s.opener.attrs["aria-expanded"],"true");
  assert.equal(s.overlay.classes.has("hidden"),false);
});
test("keyboard wraps in drawer and Escape restores exact trigger",()=>{
  const s=setup();s.drawer.open(s.summary);
  assert.equal(key(s.drawer,"Tab",true),true);assert.equal(s.active,s.review);
  assert.equal(key(s.drawer,"Tab"),true);assert.equal(s.active,s.closeButton);
  assert.equal(key(s.drawer,"Escape"),true);assert.equal(s.active,s.summary);
  assert.equal(s.panel.attrs.role,undefined);assert.equal(s.chat.inert,false);
  assert.equal(s.opener.attrs["aria-expanded"],"false");
});
test("resize or hidden opener clears modal and restores fallback",()=>{
  const s=setup();s.sidebar.inert=true;s.drawer.open(s.summary);s.summary.visible=false;s.opener.visible=false;
  s.desktop=true;s.drawer.onResize();assert.equal(s.active,s.fallback);
  assert.equal(s.sidebar.inert,true);assert.equal(s.chat.inert,false);
  assert.equal(s.drawer.opened,false);assert.equal(s.overlay.classes.has("hidden"),true);
});
test("desktop remains nonmodal, reset can close without restoring focus",()=>{
  const s=setup();s.desktop=true;s.drawer.open(s.opener);assert.equal(s.expanded,1);assert.equal(s.panel.attrs.role,undefined);assert.equal(s.chat.inert,false);
  s.desktop=false;s.drawer.open(s.opener);s.drawer.close({restore:false});assert.equal(s.active,s.closeButton);assert.equal(s.chat.inert,false);
});
test("cart rerender safely regains focus and skips disabled controls",()=>{
  const s=setup();s.drawer.open(s.opener);s.fallback.focus();s.drawer.ensureFocus();assert.equal(s.active,s.closeButton);
  s.review.disabled=true;assert.equal(key(s.drawer,"Tab"),true);assert.equal(s.active,s.closeButton);
});
