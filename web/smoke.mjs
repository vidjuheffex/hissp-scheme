import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright-core";
import { demos } from "./demos.js";

const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  page.context().setDefaultTimeout(60_000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(process.argv[2]);
  // Social crawlers read the static HTML; the image must also be deployed.
  const siteURL = "https://vidjuheffex.github.io/ocotillo/";
  const tagline = "An R7RS Scheme for the Python ecosystem.";
  const imageURL = new URL("social-card.png", siteURL).href;
  assert.equal(await page.locator('link[rel="canonical"]').getAttribute("href"), siteURL);
  for (const [selector, expected] of [
    ['meta[name="description"]', tagline],
    ['meta[property="og:type"]', "website"],
    ['meta[property="og:title"]', "Ocotillo"],
    ['meta[property="og:description"]', tagline],
    ['meta[property="og:url"]', siteURL],
    ['meta[property="og:image"]', imageURL],
    ['meta[property="og:image:width"]', "1200"],
    ['meta[property="og:image:height"]', "630"],
    ['meta[property="og:image:type"]', "image/png"],
    ['meta[property="og:image:alt"]', "Ocotillo logo and the text: An R7RS Scheme for the Python ecosystem."],
    ['meta[name="twitter:card"]', "summary_large_image"],
    ['meta[name="twitter:title"]', "Ocotillo"],
    ['meta[name="twitter:description"]', tagline],
    ['meta[name="twitter:image"]', imageURL],
    ['meta[name="twitter:image:alt"]', "Ocotillo logo and the text: An R7RS Scheme for the Python ecosystem."],
  ]) {
    assert.equal(await page.locator(selector).getAttribute("content"), expected, selector);
  }
  assert.deepEqual(await page.evaluate(async () => {
    const image = new Image();
    image.src = new URL("social-card.png", location.href).href;
    await image.decode();
    return [image.naturalWidth, image.naturalHeight];
  }), [1200, 630]);
  // The manual is static and works under a GitHub Pages project subpath.
  const docs = await browser.newPage();
  const docsLink = await page.getByRole("link", { name: "Docs", exact: true }).getAttribute("href");
  assert.equal(docsLink, "./docs/");
  const docsURL = new URL(docsLink, page.url());
  assert.ok((await docs.goto(docsURL.href)).ok());
  await docs.evaluate(() => document.fonts.ready.then(() => {}));
  assert.equal(await docs.locator("body").evaluate(el => getComputedStyle(el).color), "rgb(29, 48, 42)");
  assert.ok(await docs.evaluate(() =>
    [...document.fonts].some(font => font.family.includes("Lexend Deca") && font.status === "loaded")
  ));
  await docs.getByRole("link", { name: "Browse API Reference" }).click();
  await docs.locator(".manual-content").getByRole("link", { name: "(srfi 158)", exact: true }).click();
  await docs.getByRole("heading", { name: "make-range-generator", exact: true }).waitFor();
  assert.equal(await docs.getByRole("link", { name: "Official specification" }).getAttribute("href"), "https://srfi.schemers.org/srfi-158/");
  await docs.getByRole("heading", { name: "Implementation notes", exact: true }).waitFor();
  assert.match(await docs.locator(".manual-content").textContent(), /WebAssembly stack/);
  assert.ok(docs.url().endsWith("/reference/srfi158/"));
  assert.ok((await docs.request.get(new URL("search/search_index.json", docsURL).href)).ok());
  await docs.getByRole("searchbox", { name: "Search documentation" }).fill("make-range-generator");
  const searchResponse = docs.waitForResponse(response => response.request().isNavigationRequest() && response.url().includes("/search/?q="));
  await docs.getByRole("button", { name: "Search", exact: true }).click();
  assert.ok((await searchResponse).ok());
  await docs.locator("#mkdocs-search-results a").filter({ hasText: "make-range-generator" }).first().waitFor();
  await docs.close();
  // Role locators skip hidden panels, so these follow whichever tab is selected.
  const input = page.getByRole("textbox", { name: "Scheme input" });
  const transcript = page.getByRole("log");
  const runButton = page.getByRole("button", { name: "Run", exact: true });

  /** Fail immediately with the worker's traceback if startup or evaluation stops. */
  async function waitForStatus(expected) {
    const state = page.getByRole("status");
    await state.filter({ hasText: new RegExp(`^(${expected}|Stopped)$`) }).waitFor();
    assert.equal(await state.textContent(), expected, await transcript.textContent());
  }

  async function enter(source, expected = "Ready") {
    await input.fill(source);
    await input.press("Enter");
    await waitForStatus(expected);
  }

  await waitForStatus("Ready");
  assert.equal(await input.inputValue(), "");
  const release = (await readFile(new URL("../ocotillo/__init__.py", import.meta.url), "utf8"))
    .match(/^__version__ = "(.+)"$/m)[1];
  const banner = `Ocotillo ${release}\n`;
  assert.equal(await transcript.textContent(), banner);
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

  // A library is loaded as the build compiled it, and isn't compiled here.
  await enter(`(import (only builtins getattr __import__))
(getattr (__import__ "srfi1") "__file__")`);
  assert.match(await transcript.textContent(), /\n"\/scheme\/srfi1\.py"\n$/);

  // Fetch must use the same URL profile in the browser build, too.
  await enter('(import (scheme base) (net fetch))\n(request-url (make-request "HTTPS://FAß.example:443/a/../caf%C3%A9/%FF%GG?#fragment"))');
  assert.match(await transcript.textContent(), /\n"https:\/\/xn--fa-hia\.example\/caf%C3%A9\/%FF%GG\?#fragment"\n$/);
  const fetchURL = new URL("index.html", page.url()).href;
  await enter('(let ((r (fetch ' + JSON.stringify(fetchURL) + '))) (and (response-ok? r) (> (string-length (response-text r)) 0)))');
  assert.match(await transcript.textContent(), /\n#t\n$/);
  const exactFetchURL = fetchURL + "?raw=%2f%GG";
  const exactRequest = page.waitForRequest(request => request.url().startsWith(fetchURL + "?raw="));
  await enter('(let ((r (fetch ' + JSON.stringify(exactFetchURL) + '))) (and (response-ok? r) (> (string-length (response-text r)) 0)))');
  assert.match(await transcript.textContent(), /\n#t\n$/);
  assert.equal((await exactRequest).url(), exactFetchURL);
  console.log("Browser Fetch URL profile and same-origin requests passed.");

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
    // A demo opens as a tab on this page instead of in another window.
    const windows = page.context().pages().length;
    await page.getByRole("link", { name: new RegExp(title) }).click();
    await page.getByRole("tab", { name: title, selected: true }).waitFor();
    assert.equal(page.context().pages().length, windows);
    const loading = page.locator(".session:not([hidden]) .status.demo-loading");
    if (title === "Python packages with micropip") {
      try {
        // With the install still running, the demo hasn't reached its next step.
        await transcript.filter({ hasText: "Installing humanize…" }).waitFor();
        assert.equal(await loading.textContent(), "Running demo…");
        assert.ok(await runButton.isDisabled());
        assert.equal(await input.inputValue(), "");
        assert.equal(await transcript.locator(".command").count(), 1);
      } finally {
        download.resolve();
      }
    }
    await waitForStatus("Ready");
    assert.equal(await loading.count(), 0);
    assert.ok((await transcript.textContent()).endsWith(setupResult + "\n"), await transcript.textContent());
    // Each step was entered at its own prompt, ahead of the output it produced.
    const { steps } = [...demos.values()].find((demo) => demo.title === title);
    assert.deepEqual(await transcript.locator(".command").allTextContents(), steps.map((step) => `scm> ${step}\n`));
    if (title === "Scheme packages with Akku") {
      assert.match(await transcript.textContent(), /\(srfi 8\)\)\nInstalling \(srfi 8\)…\nscm> ;; Then import it\./);
    }
    await runButton.click();
    await waitForStatus("Ready");
    assert.ok((await transcript.textContent()).endsWith(nextResult + "\n"), await transcript.textContent());
    if (title === "Python packages with micropip") {
      await enter('(install-python-package "invalid ???")\n(+ 8000 765)');
      assert.match((await transcript.locator(".error").allTextContents()).join(""), /Could not install invalid/);
      assert.doesNotMatch(await transcript.textContent(), /\n8765\n/);
      await enter("(intcomma 1000)");
      assert.ok((await transcript.textContent()).endsWith('"1,000"\n'));
    }
    if (title === "Scheme packages with Akku") {
      await page.getByRole("button", { name: "Restart" }).click();
      await waitForStatus("Ready");
      assert.ok((await transcript.textContent()).endsWith(setupResult + "\n"));
      await runButton.click();
      await waitForStatus("Ready");
      assert.ok((await transcript.textContent()).endsWith(nextResult + "\n"));
    }
    await page.getByRole("button", { name: `Close ${title}` }).click();
    await page.getByRole("tab", { name: "Console", selected: true }).waitFor();
    assert.equal(await page.getByRole("tab").count(), 1);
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
  // A demo stops at a failed step instead of entering the ones that depend on it.
  await page.getByRole("link", { name: /Scheme packages/ }).click();
  await waitForStatus("Ready");
  assert.match((await transcript.locator(".error").allTextContents()).join(""), /Could not install \(srfi 8\)/);
  assert.equal(await transcript.locator(".command").count(), 1);
  await page.getByRole("button", { name: /^Close Scheme packages/ }).click();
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

  // The browser's Python has no threads. The procedure of a coroutine
  // generator has a WebAssembly stack of its own here instead.
  await enter(`(import (srfi 158))
(list (generator->list (gmap + (make-range-generator 0 3) (generator 10 20 30)))
      (generator->list (make-coroutine-generator (lambda (yield) (yield 1) (yield 2))))
      (generator->list (make-for-each-generator vector-for-each #(a b))))`);
  assert.match(await transcript.textContent(), /\(\(10 21 32\) \(1 2\) \(a b\)\)\n$/);

  // Syntax parameters and identifier macros are the compiler's, so they work
  // here. A coroutine generator of SRFI 190 is one of SRFI 158's.
  await enter(`(import (srfi 139) (srfi 190) (srfi 211 identifier-syntax))
(define-syntax-parameter it (identifier-syntax 'default))
(list it
      (syntax-parameterize ((it (identifier-syntax 'adjusted))) it)
      (generator->list (coroutine-generator (yield 1) (yield 2))))`);
  assert.match(await transcript.textContent(), /\(default adjusted \(1 2\)\)\n$/);

  // A body sees the parameter bindings and the handlers of each call, and
  // keeps its own from one value to the next.
  await enter(`(define setting (make-parameter 'default))
(define g
  (make-coroutine-generator
    (lambda (yield)
      (yield (setting))
      (parameterize ((setting 'of-the-body))
        (yield (setting))
        (guard (e (#t (yield (list 'caught e (setting)))))
          (yield (setting))
          (raise 'in-the-body)))
      (yield (setting))
      (raise 'out-of-the-body))))
(let* ((a (g))
       (b (parameterize ((setting 'of-the-call)) (g)))
       (c (g))
       (d (g))
       (e (parameterize ((setting 'of-the-call)) (g)))
       (f (guard (e (#t (list 'reached-the-call e))) (g))))
  (list a b c d e f (setting) (eof-object? (g))))`);
  assert.match(
    await transcript.textContent(),
    /\(default of-the-body of-the-body \(caught in-the-body of-the-body\) of-the-call \(reached-the-call out-of-the-body\) default #t\)\n$/,
  );

  // A stack that starts here is given the Python thread state of one that
  // has finished. What a body adopted from its caller isn't left in it, and
  // neither is the mark that says the stack is that body's: the event loop
  // calls look! on such a thread state while the last call waits for its
  // body.
  await enter(`(import (only (scheme python) dot-syntax) (only asyncio get_event_loop))
(define seen '())
(define (reader) (make-coroutine-generator (lambda (yield) (yield (setting)))))
(define finished (reader))
(define (look!) (set! seen (list (setting) (eof-object? (finished)))))
(parameterize ((setting 'of-a-call-that-returned)) (generator->list finished))
(.call_soon (get_event_loop) look!)
(list (generator->list (reader)) seen)`);
  assert.match(await transcript.textContent(), /\(\(default\) \(default #t\)\)\n$/);

  // A generator that is let go while its procedure is suspended is unwound
  // at the event loop's next turn, in no call's dynamic environment.
  await enter(`(define log '())
(define (note! item) (set! log (cons item log)))
(define (start-and-drop!)
  (let ((g (make-coroutine-generator
             (lambda (yield)
               (dynamic-wind
                 (lambda () (note! 'in))
                 (lambda () (yield 1) (yield 2))
                 (lambda () (note! (list 'out (setting)))))))))
    (parameterize ((setting 'of-the-call)) (g))))
(start-and-drop!)
(import (only gc collect))
(collect)
log`);
  assert.match(await transcript.textContent(), /\n\(in\)\n$/);
  for (let tries = 0; ; tries++) {
    await enter("log");
    if (/\n\(\(out default\) in\)\n$/.test(await transcript.textContent())) break;
    assert.ok(tries < 20, await transcript.textContent());
  }

  // The suites that the tests run on a Python with threads, without what
  // needs a thread there.
  for (const suite of ["test_srfi158.scm", "test_srfi190.scm"]) {
    await enter(await readFile(new URL(`../tests/${suite}`, import.meta.url), "utf8"));
    assert.match(
      await transcript.textContent(),
      /%%%% Summary: [1-9]\d* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed\n(#[tf]\n)?$/,
      suite,
    );
  }
  assert.equal(await transcript.locator(".error").count(), stderr.length);
  console.log("Coroutine generator suites passed.");

  await enter(`(import (only time perf_counter))
(let* ((count 20000)
       (start (perf_counter))
       (total (generator-fold + 0
                (make-coroutine-generator
                  (lambda (yield)
                    (let loop ((i 0))
                      (when (< i count) (yield i) (loop (+ i 1))))))))
       (elapsed (- (perf_counter) start)))
  (list total (exact (round (* 1e6 (/ elapsed count))))))`);
  const cost = (await transcript.textContent()).match(/\n\(199990000 (\d+)\)\n$/);
  assert.ok(cost, await transcript.textContent());
  console.log(`A value of a coroutine generator took ${cost[1]} µs.`);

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

  // Another session gets its own interpreter and leaves this one's transcript alone.
  await enter("(define here 41)");
  const first = await transcript.textContent();
  await page.getByRole("button", { name: "New session" }).click();
  const second = page.getByRole("tab", { name: "Console 2" });
  await second.and(page.getByRole("tab", { selected: true })).waitFor();
  await waitForStatus("Ready");
  assert.equal(await transcript.textContent(), banner);
  await enter("here");
  assert.match((await transcript.locator(".error").allTextContents()).join(""), /unbound identifier: here/);
  await second.press("ArrowLeft");
  await page.getByRole("tab", { name: "Console", exact: true, selected: true }).waitFor();
  assert.equal(await transcript.textContent(), first);
  await enter("(+ here 1)");
  assert.match(await transcript.textContent(), /\n42\n$/);
  await page.getByRole("button", { name: "Close Console 2" }).click();
  assert.equal(await page.getByRole("tab").count(), 1);
  assert.equal(await page.getByRole("button", { name: /^Close/ }).count(), 0);
  assert.deepEqual(errors, []);
  console.log("Browser REPL passed.");
} finally {
  await browser.close();
}
