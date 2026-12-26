const {test} = require("node:test");
const assert = require("node:assert/strict");
const {createParser} = require("../frontend/stream.js");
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
