importScripts("./pyodide/pyodide.js");

/** Forward UTF-8 output, including partial lines and split characters. */
function stream(type) {
  const decoder = new TextDecoder();
  return {
    write(bytes) {
      const text = decoder.decode(bytes, { stream: true });
      if (text) self.postMessage({ type, text });
      return bytes.length;
    },
  };
}

async function start() {
  const [py, response] = await Promise.all([
    loadPyodide({
      indexURL: new URL("./pyodide/", self.location.href).href,
    }),
    fetch(new URL("./scheme.zip", self.location.href)),
  ]);
  if (!response.ok) throw new Error(`Could not load scheme.zip (HTTP ${response.status})`);
  py.unpackArchive(await response.arrayBuffer(), "zip", { extractDir: "/scheme" });
  py.setStdout(stream("stdout"));
  py.setStderr(stream("stderr"));
  py.setStdin({ stdin: () => null });
  const push = py.runPython(`
import os, sys
sys.path.insert(0, "/scheme")
os.environ["OCOTILLO_PREBUILT"] = "/scheme"
from browser_console import start_console
start_console()
`);

  self.onmessage = async ({ data: source }) => {
    try {
      const more = await push(source);
      py.runPython("sys.stdout.flush(); sys.stderr.flush()");
      self.postMessage({ type: "ready", more });
    } catch (error) {
      self.postMessage({ type: "stopped", text: String(error) });
    }
  };
  self.postMessage({ type: "ready", more: false });
}

start().catch((error) => {
  self.postMessage({ type: "stopped", text: String(error) });
});
