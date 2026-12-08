import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright-core";

const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  page.context().setDefaultTimeout(60_000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(process.argv[2]);
  const input = page.getByRole("textbox", { name: "Scheme input" });
  const transcript = page.getByRole("log");

  /** Fail immediately with the worker's traceback if startup or evaluation stops. */
  async function waitForStatus(expected, session = page) {
    const state = session.getByRole("status");
    await state.filter({ hasText: new RegExp(`^(${expected}|Stopped)$`) }).waitFor();
    assert.equal(await state.textContent(), expected, await session.getByRole("log").textContent());
  }

  async function enter(source, expected = "Ready") {
    await input.fill(source);
    await input.press("Enter");
    await waitForStatus(expected);
  }

  await waitForStatus("Ready");
  assert.equal(await input.inputValue(), "");
  assert.equal(await transcript.textContent(), "");
  await page.evaluate(() => document.fonts.ready.then(() => {}));
  assert.ok(await page.evaluate(() =>
    [...document.fonts].some((font) => font.family.includes("Lexend Deca") && font.status === "loaded")
  ));

  const manifest = JSON.parse(await readFile(new URL("./package.json", import.meta.url)));
  await enter(`(import (only platform python_version) (only pyodide __version__))
(list (python_version) __version__)`);
  const versions = (await transcript.textContent()).match(/\n\("([^"]+)" "([^"]+)"\)\n$/);
  assert.ok(versions, await transcript.textContent());
  assert.match(versions[1], /^3\.12\./);
  assert.equal(versions[2], manifest.dependencies.pyodide);
  console.log(`Browser Python ${versions[1]}, Pyodide ${versions[2]}`);

  const releaseChain = `class Node:
    __slots__ = ("next",)

    def __init__(self):
        self.next = None

root = cur = Node()
for _ in range(9999):
    cur.next = Node()
    cur = cur.next
del root
del cur
print("Chain released")
`;
  await enter(`(import (only builtins exec dict))
(exec ${JSON.stringify(releaseChain)} (dict))`);
  assert.match(await transcript.textContent(), /\nChain released\n$/);

  await enter(`(import (scheme base) (scheme lazy))
(define (count-from n)
  (cons n (delay (count-from (+ n 1)))))
(define (take-stream n stream)
  (let loop ((n n) (stream stream) (acc '()))
    (if (zero? n)
        (reverse acc)
        (loop (- n 1) (force (cdr stream)) (cons (car stream) acc)))))
(define (skip-stream n stream)
  (if (zero? n)
      (car stream)
      (skip-stream (- n 1) (force (cdr stream)))))`);
  for (const length of [5000, 100000]) {
    await enter(`(length (take-stream ${length} (count-from 10)))`);
    assert.ok((await transcript.textContent()).endsWith(`\n${length}\n`));
  }
  await enter("(define root (count-from 10))\n(skip-stream 100000 root)");
  assert.match(await transcript.textContent(), /\n100010\n$/);
  await enter("(set! root #f)");
  await enter("(+ 20 22)");
  assert.match(await transcript.textContent(), /\n42\n$/);
  assert.equal(await transcript.locator(".error").count(), 0);
  console.log("Lazy-stream traversal and release passed.");

  for (const [title, setupResult, nextResult] of [
    ["Scheme packages with Akku", "42", "(3 2)"],
    ["Python packages with micropip", '"1,234,567"', '"987,654,321"'],
    ["Pattern macros", "(1 4 9 16 25)", "(11 12 13)"],
    ["Lazy streams", "(1 2 3 4 5)", "(10 11 12 13 14 15 16 17)"],
  ]) {
    // Hold the package download so a fast response can't hide the setup state
    // between checking its label and checking the disabled Run button.
    const download = Promise.withResolvers();
    if (title === "Python packages with micropip") {
      await page.context().route("**/micropip-*.whl", async (route) => {
        await download.promise;
        await route.continue();
      }, { times: 1 });
    }
    const opened = page.waitForEvent("popup");
    await page.getByRole("link", { name: new RegExp(title) }).click();
    const demo = await opened;
    const loading = demo.locator("#status.demo-loading");
    if (title === "Python packages with micropip") {
      try {
        await loading.filter({ hasText: "Running demo setup…" }).waitFor();
        assert.ok(await demo.getByRole("button", { name: "Run", exact: true }).isDisabled());
      } finally {
        download.resolve();
      }
    }
    await waitForStatus("Ready", demo);
    assert.equal(await loading.count(), 0);
    const log = demo.getByRole("log");
    assert.ok((await log.textContent()).endsWith(setupResult + "\n"), await log.textContent());
    await demo.getByRole("button", { name: "Run", exact: true }).click();
    await waitForStatus("Ready", demo);
    assert.ok((await log.textContent()).endsWith(nextResult + "\n"), await log.textContent());
    if (title === "Python packages with micropip") {
      const editor = demo.getByRole("textbox", { name: "Scheme input" });
      await editor.fill('(install-python-package "invalid ???")\n(+ 8000 765)');
      await editor.press("Enter");
      await waitForStatus("Ready", demo);
      assert.match((await log.locator(".error").allTextContents()).join(""), /Could not install invalid/);
      assert.doesNotMatch(await log.textContent(), /\n8765\n/);
      await editor.fill("(intcomma 1000)");
      await editor.press("Enter");
      await waitForStatus("Ready", demo);
      assert.ok((await log.textContent()).endsWith('"1,000"\n'));
    }
    if (title === "Scheme packages with Akku") {
      await demo.getByRole("button", { name: "Restart" }).click();
      await waitForStatus("Ready", demo);
      assert.ok((await log.textContent()).endsWith(setupResult + "\n"));
      await demo.getByRole("button", { name: "Run", exact: true }).click();
      await waitForStatus("Ready", demo);
      assert.ok((await log.textContent()).endsWith(nextResult + "\n"));
    }
    await demo.close();
  }

  await enter('(if (member "(srfi 8)" (available-scheme-packages)) #t #f)');
  assert.match(await transcript.textContent(), /\n#t\n$/);
  await enter("(scheme-package-libraries '(srfi 8))");
  assert.match(await transcript.textContent(), /\(\(srfi 8\)\)\n$/);
  await enter("(cond-expand ((library (srfi 8)) #t) (else #f))");
  assert.match(await transcript.textContent(), /\n#f\n$/);
  await enter("(install-scheme-package '(missing package))\n(+ 43200 1)");
  assert.match(await transcript.textContent(), /outside the tested catalog/);
  assert.doesNotMatch(await transcript.textContent(), /\n43201\n/);
  const registry = await (await page.request.get(new URL("akku/catalog.json", process.argv[2]).href)).json();
  const releaseUrl = new URL(`akku/${registry["(srfi 8)"].sha256}.tgz`, process.argv[2]).href;
  await page.context().route(releaseUrl, route => route.fulfill({ body: "corrupted" }), { times: 1 });
  await enter("(install-scheme-package '(srfi 8))");
  assert.match(await transcript.textContent(), /checksum/);
  await enter('(install-scheme-package "(srfi 8)")\n(import (srfi 8))\n(receive (a b) (values 40 2) (+ a b))');
  assert.match(await transcript.textContent(), /\n42\n$/);
  await page.context().route(releaseUrl, route => route.abort());
  await enter("(install-scheme-package '(srfi 8))\n(+ 30 7)");
  assert.match(await transcript.textContent(), /\n37\n$/);
  const queueUrl = new URL(`akku/${registry["(pfds queue)"].sha256}.tgz`, process.argv[2]).href;
  await page.context().route(queueUrl, route => route.abort(), { times: 1 });
  await enter("(install-scheme-package '(pfds queue))");
  await enter("(cond-expand ((library (pfds lazy-list)) #t) (else #f))");
  assert.match(await transcript.textContent(), /\n#f\n$/);
  await enter("(install-scheme-package '(pfds queue))\n(import (pfds queue))\n(queue->list (list->queue '(3 1 4)))");
  assert.match(await transcript.textContent(), /\(3 1 4\)\n$/);

  await enter("(define (double n)", "Continue input");
  await enter("  (+ n n))");
  await enter("(import (srfi 1) (scheme write))\n(map double (iota 4))");
  assert.match(await transcript.textContent(), /\(0 2 4 6\)\n$/);
  await enter('(display "hé🙂")');
  assert.match(await transcript.textContent(), /\nhé🙂/);
  await enter('(error "try again")');
  const stderr = await transcript.locator(".error").allTextContents();
  assert.match(stderr.join(""), /try again/);
  await enter("(double 21)");
  assert.match(await transcript.textContent(), /\n42\n$/);

  await enter(`(import (srfi 27) (srfi 151) (srfi 160 s16) (srfi 170) (srfi 192))
(let ((port (open-input-bytevector #u8(42 43))))
  (set-port-position! port 1)
  (list (random-integer 1) (bit-count -1) (s16vector->list #s16(-5 7))
        (file-info-directory? (file-info "/tmp" #t)) (read-u8 port)))`);
  assert.match(await transcript.textContent(), /\(0 0 \(-5 7\) #t 43\)\n$/);

  // Restart must also work while Scheme owns the worker's event loop.
  await input.fill("(let loop () (loop))");
  await input.press("Enter");
  await waitForStatus("Running…");
  await page.getByRole("button", { name: "Restart" }).click();
  await waitForStatus("Ready");
  await enter("(+ 20 22)");
  assert.match(await transcript.textContent(), /\n42\n$/);
  await enter("(cond-expand ((library (srfi 8)) #t) (else #f))");
  assert.match(await transcript.textContent(), /\n#f\n$/);
  assert.deepEqual(errors, []);
  console.log("Browser REPL passed.");
} finally {
  await browser.close();
}
