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
  const api = {createParser};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GenieStream = api;
})(globalThis);
