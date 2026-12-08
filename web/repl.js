import { demos } from "./demos.js";

/** Pause before a demo step appears and again before it runs, so the steps read in order. */
const BEAT = 700;

const tabs = document.querySelector("#tabs");
const sessions = [];
let current;
let opened = 0;
let consoles = 0;

/** Show one session's panel and mark its tab as selected. */
function select(session) {
  current = session;
  for (const other of sessions) {
    const selected = other === session;
    other.tab.setAttribute("aria-selected", selected);
    other.tab.tabIndex = selected ? 0 : -1;
    other.panel.hidden = !selected;
  }
  session.tab.parentElement.scrollIntoView({ block: "nearest", inline: "nearest" });
  // A hidden transcript can't scroll, so catch up on output that arrived meanwhile.
  session.transcript.scrollTop = session.transcript.scrollHeight;
}

function close(session) {
  const index = sessions.indexOf(session);
  sessions.splice(index, 1);
  session.stop();
  session.tab.parentElement.remove();
  session.panel.remove();
  if (session === current) select(sessions[Math.min(index, sessions.length - 1)]);
  current.tab.focus();
}

/** Add a tab with its own interpreter, playing the demo's steps if one is given. */
function open(demo) {
  const number = ++opened;
  const title = demo?.title ?? (++consoles > 1 ? `Console ${consoles}` : "Console");
  const item = document.querySelector("#tab").content.firstElementChild.cloneNode(true);
  const panel = document.querySelector("#session").content.firstElementChild.cloneNode(true);
  const [tab, closer] = item.children;
  const [prompt, source, run] = panel.querySelector("form").children;
  const status = panel.querySelector(".status");
  const transcript = panel.querySelector(".transcript");
  let worker;
  let timer;

  tab.textContent = title;
  tab.id = `tab-${number}`;
  panel.id = `session-${number}`;
  tab.setAttribute("aria-controls", panel.id);
  panel.setAttribute("aria-labelledby", tab.id);
  closer.title = `Close ${title}`;
  closer.setAttribute("aria-label", closer.title);
  source.id = prompt.htmlFor = `source-${number}`;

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

  /** Show a submission after the prompt, the same way for demo steps and typed input. */
  function echo(code) {
    if (transcript.lastChild && !transcript.lastChild.textContent.endsWith("\n")) append("\n");
    append(`${prompt.textContent} ${code}\n`, "command");
  }

  function stop() {
    clearTimeout(timer);
    worker?.terminate();
  }

  /** Start a fresh interpreter, even if the previous one is still evaluating. */
  function restart() {
    stop();
    transcript.replaceChildren();
    source.value = "";
    prompt.textContent = "scm>";
    // The demo steps still to play. Null in a plain console and once the demo ends.
    let steps = demo ? [...demo.steps] : null;
    setStatus(demo ? "Loading demo…" : "Loading…", { loadingDemo: Boolean(demo) });
    worker = new Worker(new URL("./worker.js", import.meta.url));
    worker.onerror = (event) => stopped(event.message || "Could not start the Scheme worker.");
    worker.onmessage = ({ data }) => {
      switch (data.type) {
        case "ready":
          prompt.textContent = data.more ? "..." : "scm>";
          if (steps?.length) {
            const step = steps.shift();
            setStatus("Running demo…", { loadingDemo: true });
            timer = setTimeout(() => {
              echo(step);
              timer = setTimeout(() => worker.postMessage(step), BEAT);
            }, BEAT);
            break;
          }
          if (steps) {
            source.value = demo.example;
            steps = null;
          }
          setStatus(data.more ? "Continue input" : "Ready", { ready: true });
          break;
        case "stdout":
        case "stderr":
          // Later demo steps build on this one, so an error ends the demo here.
          if (data.type === "stderr") steps?.splice(0);
          append(data.text, data.type === "stderr" ? "error" : "");
          break;
        case "stopped":
          stopped(data.text);
          break;
      }
    };
  }

  panel.querySelector("form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (run.disabled || !source.value.trim()) return;
    echo(source.value);
    worker.postMessage(source.value);
    setStatus("Running…");
    source.value = "";
  });

  source.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      panel.querySelector("form").requestSubmit();
    }
  });

  const session = { tab, panel, transcript, stop };
  tab.addEventListener("click", () => {
    select(session);
    source.focus();
  });
  closer.addEventListener("click", () => close(session));
  panel.querySelector(".restart").addEventListener("click", restart);

  sessions.push(session);
  tabs.append(item);
  tabs.closest(".console").append(panel);
  select(session);
  restart();
  return session;
}

/** Open a session from the page, bringing the console back into view. */
function openInView(demo) {
  const { tab, panel } = open(demo);
  tab.focus({ preventScroll: true });
  panel.parentElement.scrollIntoView({ block: "nearest" });
}

tabs.addEventListener("keydown", (event) => {
  const index = sessions.findIndex((session) => session.tab === event.target);
  const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
  if (index < 0 || !move) return;
  event.preventDefault();
  const next = sessions[(index + move + sessions.length) % sessions.length];
  select(next);
  next.tab.focus();
});

document.querySelector("#new-session").addEventListener("click", () => openInView());

for (const [id, demo] of demos) {
  const link = document.createElement("a");
  link.className = "demo";
  // The address opens the demo on its own. A plain click adds it as a tab here.
  link.href = `?demo=${id}`;
  link.addEventListener("click", (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openInView(demo);
  });
  const title = document.createElement("span");
  title.className = "demo-title";
  title.textContent = demo.title;
  const plus = document.createElement("span");
  plus.textContent = "+";
  plus.setAttribute("aria-hidden", "true");
  title.append(plus);
  const description = document.createElement("small");
  description.textContent = demo.description;
  link.append(title, description);
  document.querySelector("#demo-links").append(link);
}

open(demos.get(new URLSearchParams(location.search).get("demo")));
