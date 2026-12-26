(function(root){
  "use strict";
  function createGroupUI({api,renderCart,toast,hasSession,onTransferred}){
    const $=id=>document.getElementById(id);
    const dialog=$("groupDialog"), list=$("groupList"), view=$("groupView");
    const money=n=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:0}).format(n);
    const make=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==null&&text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;};
    const action=(label,fn,cls="outline-button")=>{const b=make("button",label,cls);b.type="button";b.onclick=fn;return b;};
    let active=null,busy=false,invite=null;
    const fragment=new URLSearchParams(location.hash.slice(1));
    let pending=fragment.get("group");
    if(pending){history.replaceState(null,"",location.pathname+location.search);}
    function error(message){$("groupError").textContent=message||"";}
    async function run(fn){
      if(busy||!hasSession())return;
      busy=true;error("");
      try{await fn();}catch(e){error(e.message);}
      finally{busy=false;}
    }
    function reset(){active=null;invite=null;view.replaceChildren();list.replaceChildren();if(dialog.open)dialog.close();}
    async function refreshList(){
      const groups=await api("/api/groups");list.replaceChildren();
      if(!groups.length)list.append(make("p","No groups yet."));
      for(const group of groups){
        const button=action(group.restaurant_name+" · "+(group.status==="OPEN"?"Open":"Transferred")+(group.is_host?" · Host":""),()=>run(async()=>{invite=null;render(await api("/api/groups/"+encodeURIComponent(group.id)));}));
        button.classList.add("group-list-item");list.append(button);
      }
    }
    async function restaurants(){
      const found=await api("/api/restaurants/search","POST",{limit:100});
      $("groupRestaurant").replaceChildren();
      for(const row of found){
        const opt=make("option",row.restaurant.name+" · "+row.restaurant.cuisine);
        opt.value=row.restaurant.id;$("groupRestaurant").append(opt);
      }
      $("groupCreate").disabled=!found.length;
    }
    function showInvite(code){
      invite=location.origin+"/#group="+encodeURIComponent(code);
    }
    function render(g){
      active=g;view.replaceChildren();
      const header=make("div",null,"group-header");
      header.append(make("h3",g.restaurant.name),make("span",g.status==="OPEN"?"Open":"Transferred","status-label"));
      view.append(header,make("p","Shared cart · "+g.members.length+" members · "+money(g.total)));
      if(g.is_host&&g.status==="OPEN"){
        if(invite){
          const text=make("input");text.readOnly=true;text.value=invite;text.setAttribute("aria-label","Group invite link");
          const copy=action("Copy invite",async()=>{try{await navigator.clipboard.writeText(invite);toast("Invite copied.");}catch{text.select();toast("Copy the selected invite link.");}});
          const row=make("div",null,"group-invite");row.append(text,copy);view.append(row);
        }
        view.append(action(invite?"Replace invite link":"Create invite link",()=>run(async()=>{
          const data=await api("/api/groups/"+encodeURIComponent(g.id)+"/invite","POST");showInvite(data.invite_code);render(data.group);
        })));
      }
      const members=make("div",null,"group-members");
      for(const member of g.members)members.append(make("span",member.label+(member.is_you?" (you)":"")+" · "+money(member.subtotal),"status-label"));
      view.append(members);
      const items=make("div",null,"group-items");
      if(!g.lines.length)items.append(make("p","No items yet."));
      for(const line of g.lines){
        const row=make("div",null,"group-item");
        const info=make("div");info.append(make("strong",line.dish.name),make("small",line.member_label+" · "+line.quantity+" × "+money(line.dish.price)));
        row.append(info,make("strong",money(line.total)));
        if(line.is_yours&&g.status==="OPEN")row.append(action("Remove",()=>setQty(g.id,line.dish.id,0)));
        items.append(row);
      }
      view.append(items);
      for(const issue of g.issues)view.append(make("div",issue,"cart-warning"));
      if(g.status==="OPEN"){
        view.append(make("h3","Add your items"));
        const menu=make("div",null,"group-menu");
        for(const dish of g.menu){
          const current=g.lines.find(x=>x.is_yours&&x.dish.id===dish.id)?.quantity||0;
          const row=make("div",null,"group-item"),info=make("div");
          info.append(make("strong",dish.name),make("small",money(dish.price)));
          const step=make("div",null,"stepper"),minus=action("-",()=>setQty(g.id,dish.id,Math.max(0,current-1))),plus=action("+",()=>setQty(g.id,dish.id,current+1));
          minus.disabled=current===0;plus.disabled=current>=100;
          minus.setAttribute("aria-label","Remove one "+dish.name);plus.setAttribute("aria-label","Add one "+dish.name);
          step.append(minus,make("span",current),plus);row.append(info,step);menu.append(row);
        }
        if(!g.menu.length)menu.append(make("p","No dishes meet everyone's current profile."));
        view.append(menu);
        if(g.is_host){
          const transfer=action("Transfer to my cart",()=>run(async()=>{
            if(!confirm("Transfer the group items to your empty personal cart? This locks group editing but does not place an order."))return;
            const cart=await api("/api/groups/"+encodeURIComponent(g.id)+"/transfer","POST");
            renderCart(cart);invite=null;render(await api("/api/groups/"+encodeURIComponent(g.id)));await refreshList();
            dialog.close();onTransferred();toast("Group cart transferred. Review and confirm before ordering.");
          }),"primary-button wide");
          transfer.disabled=!g.lines.length||!!g.issues.length;view.append(transfer);
        }
      }else view.append(make("p","The host transferred this draft to their personal cart. This is not a placed order."));
      view.append(action("Refresh group",()=>run(async()=>render(await api("/api/groups/"+encodeURIComponent(g.id))))));
    }
    function setQty(id,dish,quantity){return run(async()=>render(await api("/api/groups/"+encodeURIComponent(id)+"/items/"+encodeURIComponent(dish),"PUT",{quantity})));}
    function open(){
      if(!hasSession())return;
      if(!dialog.open)dialog.showModal();
      run(async()=>{await refreshList();await restaurants();if(active)render(await api("/api/groups/"+encodeURIComponent(active.id)));});
    }
    function maybeInvite(){
      if(pending&&hasSession()){
        $("groupCode").value=pending;pending=null;open();error("Invite detected. Press Join to enter the group.");
      }
    }
    $("groupClose").onclick=()=>dialog.close();
    $("groupCreateForm").onsubmit=e=>{e.preventDefault();run(async()=>{const data=await api("/api/groups","POST",{restaurant_id:$("groupRestaurant").value});showInvite(data.invite_code);render(data.group);await refreshList();});};
    $("groupJoinForm").onsubmit=e=>{e.preventDefault();run(async()=>{
      let code=$("groupCode").value.trim();
      if(code.includes("#group="))code=new URLSearchParams(new URL(code).hash.slice(1)).get("group")||"";
      invite=null;render(await api("/api/groups/join","POST",{invite_code:code}));$("groupCode").value="";await refreshList();
    });};
    $("groupNav").onclick=open;$("mobileGroups").onclick=open;
    setInterval(()=>{if(dialog.open&&active&&!busy&&hasSession())run(async()=>render(await api("/api/groups/"+encodeURIComponent(active.id))));},5000);
    return {reset,maybeInvite};
  }
  root.GenieGroups={createGroupUI};
})(globalThis);
