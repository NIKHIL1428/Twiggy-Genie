(function(root){
  "use strict";
  function createCartDrawer({panel,overlay,closeButton,triggers,background,desktop,isVisible,activeElement,expandDesktop,focusFallback}){
    let opened=false,opener=null,previousInert=[];
    const focusable=node=>node?.isConnected&&!node.disabled&&isVisible(node);
    const focus=node=>{if(focusable(node)){node.focus({preventScroll:true});return true;}return false;};
    function expanded(value){for(const trigger of triggers)trigger.setAttribute("aria-expanded",String(value));}
    function open(trigger){
      if(desktop()){expandDesktop();focus(closeButton);return;}
      if(opened)return;
      opener=trigger||activeElement();
      previousInert=background.map(node=>node.inert);
      opened=true;
      panel.classList.add("open");
      overlay.classList.remove("hidden");
      panel.setAttribute("role","dialog");
      panel.setAttribute("aria-modal","true");
      expanded(true);
      for(const node of background)node.inert=true;
      focus(closeButton);
    }
    function close({restore=true}={}){
      if(!opened)return;
      opened=false;
      panel.classList.remove("open");
      overlay.classList.add("hidden");
      panel.removeAttribute("role");
      panel.removeAttribute("aria-modal");
      expanded(false);
      background.forEach((node,i)=>node.inert=previousInert[i]);
      if(restore&&!focus(opener)&&!triggers.some(focus))focus(focusFallback());
      opener=null;previousInert=[];
    }
    function ensureFocus(){
      if(opened&&!panel.contains(activeElement()))focus(closeButton);
    }
    function keydown(event){
      if(!opened)return;
      if(event.key==="Escape"){event.preventDefault();close();return;}
      if(event.key!=="Tab")return;
      const nodes=Array.from(panel.querySelectorAll('button, a[href], input, select, textarea, [tabindex]'))
        .filter(node=>focusable(node)&&node.tabIndex>=0);
      const current=activeElement(),first=nodes[0],last=nodes[nodes.length-1];
      if(!first){event.preventDefault();focus(closeButton);return;}
      if(!nodes.includes(current)||(event.shiftKey?current===first:current===last)){
        event.preventDefault();focus(event.shiftKey?last:first);
      }
    }
    expanded(false);
    return {open,close,keydown,ensureFocus,onResize(){if(desktop())close();},get opened(){return opened;}};
  }
  const api={createCartDrawer};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.GenieDrawer=api;
})(globalThis);
