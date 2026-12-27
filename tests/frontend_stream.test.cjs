const {test} = require("node:test");
const assert = require("node:assert/strict");
const {createParser,toolLabel,confirmationState} = require("../frontend/stream.js");
test("SSE across chunk boundaries, CRLF and heartbeat", () => {
  const received = [];
  const parser = createParser((event, data) => received.push([event, data]));
  const stream = ': heartbeat\r\n\r\nevent: tool\r\ndata: {"status":"running"}\r\n\r\nevent: delta\ndata: {"text":"\u20b9 150"}\n\n';
  for (const char of stream) parser.push(char);
  parser.finish();
  assert.deepEqual(received, [["tool", {status:"running"}], ["delta", {text:"\u20b9 150"}]]);
});
test("truncated frame is rejected", () => {
  const parser = createParser(() => {});
  parser.push('event: done\ndata: {"x":1}');
  assert.throws(() => parser.finish(), /Incomplete/);
});
test("invalid data is rejected", () => {
  const parser = createParser(() => {});
  assert.throws(() => parser.push("data: nope\n\n"), SyntaxError);
});
test("live progress labels describe checks, not unverified placement", () => {
  assert.equal(toolLabel("search_restaurants"),"Finding eligible dishes");
  assert.equal(toolLabel("place_order"),"Checking your confirmation");
  assert.equal(toolLabel("__proto__"),"Processing request");
});
test("confirmation display distinguishes both stages and expiry", () => {
  const cart={checkout_ready:true,requires_extra_confirmation:true};
  assert.deepEqual(confirmationState(1,130,cart,100000),{kind:"first-high",remaining:30});
  assert.deepEqual(confirmationState(2,130,cart,100000),{kind:"second",remaining:30});
  assert.equal(confirmationState(2,130,cart,130000).kind,"expired");
  assert.equal(confirmationState(1,null,{checkout_ready:true},100000).kind,"first");
  assert.equal(confirmationState(1,130,{checkout_ready:false},100000).kind,"none");
  assert.equal(confirmationState(null,130,cart,100000).kind,"none");
});
