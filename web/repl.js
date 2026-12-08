import { demos } from "./demos.js";

const form = document.querySelector("form");
const source = document.querySelector("#source");
const prompt = document.querySelector("#prompt");
const run = document.querySelector("#run");
const status = document.querySelector("#status");
const transcript = document.querySelector("#transcript");
const demo = demos.get(new URLSearchParams(location.search).get("demo"));
let worker;

for (const [id, demo] of demos) {
  const link = document.createElement("a");
  link.className = "demo";
  link.href = `?demo=${id}`;
  link.target = "_blank";
  link.rel = "noopener";
  const title = document.createElement("span");
  title.className = "demo-title";
  title.textContent = demo.title;
  const arrow = document.createElement("span");
  arrow.textContent = "↗";
  arrow.setAttribute("aria-hidden", "true");
  title.append(arrow);
  const description = document.createElement("small");
  description.textContent = demo.description;
  link.append(title, description);
  document.querySelector("#demo-links").append(link);
}

/** Append literal terminal text, keeping user input and errors distinguishable. */
function append(text, className = "") {
  const span = document.createElement("span");
  span.className = className;
  span.textContent = text;
  transcript.append(span);
  transcript.scrollTop = transcript.scrollHeight;
}

function setStatus(text, { ready = false, loadingDemo = false } = {}) {
  status.classList.toggle("demo-loading", loadingDemo);
  status.textContent = text;
  source.disabled = !ready;
  run.disabled = !ready;
  if (ready) source.focus();
}

function stopped(message) {
  append(`${message}\n`, "error");
  setStatus("Stopped");
}

/** Start a fresh interpreter, even if the previous one is still evaluating. */
function restart() {
  worker?.terminate();
  transcript.replaceChildren();
  source.value = "";
  document.querySelector("#console-title").textContent = demo?.title ?? "Console";
  prompt.textContent = "scm>";
  setStatus(demo ? "Loading demo…" : "Loading…", { loadingDemo: Boolean(demo) });
  worker = new Worker(new URL("./worker.js", import.meta.url));
  let preload = demo;
  worker.onerror = (event) => stopped(event.message || "Could not start the Scheme worker.");
  worker.onmessage = ({ data }) => {
    switch (data.type) {
      case "ready":
        prompt.textContent = data.more ? "..." : "scm>";
        if (preload) {
          source.value = preload.example;
          evaluate(preload.setup, { loadingDemo: true });
          preload = null;
          break;
        }
        setStatus(data.more ? "Continue input" : "Ready", { ready: true });
        break;
      case "stdout":
      case "stderr":
        append(data.text, data.type === "stderr" ? "error" : "");
        break;
      case "stopped":
        stopped(data.text);
        break;
    }
  };
}

/** Echo and run one submission using the same path for demos and typed input. */
function evaluate(code, { loadingDemo = false } = {}) {
  if (transcript.lastChild && !transcript.lastChild.textContent.endsWith("\n")) append("\n");
  append(`${prompt.textContent} ${code}\n`, "command");
  worker.postMessage(code);
  setStatus(loadingDemo ? "Running demo setup…" : "Running…", { loadingDemo });
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (run.disabled || !source.value.trim()) return;
  evaluate(source.value);
  source.value = "";
});

source.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

document.querySelector("#restart").addEventListener("click", restart);
restart();
