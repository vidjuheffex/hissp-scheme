import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright-core";

const base = new URL(process.argv[2]).href;
const manifest = JSON.parse(await readFile(new URL("./package.json", import.meta.url)));
const release = new URL(`pyodide-${manifest.dependencies.pyodide}/`, base).href;
const discover = process.argv.includes("--discover");
const catalog = await (await fetch(new URL("akku/catalog.json", base))).json();
const code = await readFile(new URL("./probe_akku.py", import.meta.url), "utf8");
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  // Package code sees only this static site inside a browser worker.
  await page.context().route("**/*", (route) => {
    const url = route.request().url();
    if (url === base) return route.fulfill({ contentType: "text/html", body: "" });
    return url.startsWith(base) ? route.continue() : route.abort();
  });
  await page.goto(base);

  /** Kill a busy Scheme worker on timeout so other libraries can still be tested. */
  async function request(data, timeout) {
    return page.evaluate(({ data, timeout }) => new Promise((resolve, reject) => {
      const worker = window.probeWorker;
      const timer = setTimeout(() => {
        worker.terminate();
        reject(Error("package probe timed out"));
      }, timeout);
      worker.onmessage = ({ data }) => { clearTimeout(timer); resolve(data); };
      worker.onerror = (event) => { clearTimeout(timer); reject(Error(event.message)); };
      worker.postMessage(data);
    }), { data, timeout });
  }

  async function start() {
    await page.evaluate(() => {
      const main = async () => {
        let py, inspect;
        self.onmessage = async ({ data }) => {
          try {
            if (data.code) {
              importScripts(data.release + "pyodide/pyodide.js");
              py = await loadPyodide({ indexURL: data.release + "pyodide/" });
              py.unpackArchive(await (await fetch(data.release + "scheme.zip")).arrayBuffer(),
                "zip", { extractDir: "/scheme" });
              py.runPython('import os, sys; sys.path.insert(0, "/scheme"); os.environ["OCOTILLO_PREBUILT"] = "/scheme"');
              py.runPython(data.code);
              py.globals.set("catalog", py.toPy(data.catalog));
              py.globals.set("base", data.base);
              await py.runPythonAsync("await prepare(base, catalog)");
              inspect = py.runPython("lambda p, lib, discover: __import__('json').dumps(probe(p, lib, catalog, discover))");
              self.postMessage({ ok: true });
            } else {
              self.postMessage({ required: JSON.parse(inspect(data.package, data.library, data.discover)) });
            }
          } catch (error) {
            const message = String(error).trim().split("\n").filter(Boolean).at(-1);
            let fatal = false;
            try { py.runPython("None"); } catch { fatal = true; }
            self.postMessage({ error: message, fatal });
          }
        };
      };
      const url = URL.createObjectURL(new Blob([`(${main})()`], { type: "text/javascript" }));
      window.probeWorker = new Worker(url);
      URL.revokeObjectURL(url);
    });
    const ready = await request({ base, release, catalog, code }, 120_000);
    assert.ok(ready.ok, ready.error);
  }

  await start();
  const results = {};
  for (const [name, record] of Object.entries(catalog)) {
    results[name] = {};
    for (const library of Object.keys(record.libraries)) {
      let outcome;
      try {
        outcome = await request({ package: name, library, discover }, 10_000);
      } catch (error) {
        if (!discover) throw error;
        console.error(`Skipping ${name} ${library}: ${error.message}`);
        await start();
        continue;
      }
      if (outcome.error) {
        if (!discover) throw Error(`${name} ${library}: ${outcome.error}`);
        console.error(`Skipping ${name} ${library}: ${outcome.error}`);
        if (outcome.fatal) {
          await page.evaluate(() => window.probeWorker.terminate());
          await start();
        }
      } else {
        results[name][library] = outcome.required;
      }
    }
  }
  if (discover) console.log(JSON.stringify(results));
  else console.log(`Verified ${Object.keys(catalog).length} Akku packages in Chromium.`);
} finally {
  await browser.close();
}
