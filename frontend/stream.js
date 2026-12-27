(function (root) {
  function createParser(onEvent) {
    let buffer = "";
    function frame(raw) {
      let name = "message";
      const data = [];
      for (const line of raw.split(/\r?\n/)) {
        if (line.startsWith("event:")) name = line.slice(6).trim();
        if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
      }
      if (data.length) onEvent(name, JSON.parse(data.join("\n")));
    }
    return {
      push(chunk) {
        buffer += chunk;
        let boundary;
        while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
          frame(buffer.slice(0, boundary.index));
          buffer = buffer.slice(boundary.index + boundary[0].length);
        }
      },
      finish() {
        if (buffer.trim()) throw new Error("Incomplete event stream");
      }
    };
  }
  const labels = Object.freeze({view_cart:"Checking your bag",search_restaurants:"Finding eligible dishes",get_menu:"Checking restaurant menu",add_to_cart:"Adding selected food",set_cart_quantity:"Updating portions",remove_from_cart:"Removing item",swap_cart_item:"Checking replacement",clear_cart:"Clearing your bag",preview_order:"Validating checkout",place_order:"Checking your confirmation",track_order:"Checking order status",cancel_order:"Requesting cancellation",list_orders:"Checking your past orders"});
  function toolLabel(name) {
    return Object.prototype.hasOwnProperty.call(labels,name) ? labels[name] : "Processing request";
  }
  function confirmationState(stage,expiresAt,cart,now=Date.now()) {
    if (![1,2].includes(stage) || !cart?.checkout_ready) return {kind:"none",remaining:null};
    const remaining=Number.isFinite(expiresAt)?Math.max(0,Math.ceil(expiresAt-now/1000)):null;
    if (remaining===0) return {kind:"expired",remaining:0};
    return {kind:stage===2?"second":cart.requires_extra_confirmation?"first-high":"first",remaining};
  }
  const api = {createParser,toolLabel,confirmationState};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GenieStream = api;
})(globalThis);
