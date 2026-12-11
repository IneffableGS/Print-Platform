const sections = Array.from(document.querySelectorAll(".slide"));
const controls = document.getElementById("controls");
const previous = document.getElementById("previous");
const next = document.getElementById("next");
const progress = document.getElementById("progress");
const contents = document.getElementById("contents");
const zoom = document.getElementById("zoom");
const notes = document.getElementById("notes");
const notesButton = document.getElementById("notes-button");
const fullButton = document.getElementById("full-button");
const storageKey = "print-platform-showcase.B.page";
let current = 0;
let returnFocus;

function resize() {
  document.documentElement.style.setProperty("--scale", Math.min(innerWidth / 1920, innerHeight / 1080));
}

function show(index, save = true) {
  current = Math.min(sections.length - 1, Math.max(0, index));
  sections.forEach((section, i) => {
    const active = i === current;
    section.classList.toggle("active", active);
    section.classList.toggle("entering", active && save);
    section.setAttribute("aria-hidden", String(!active));
  });
  document.getElementById("page").textContent = `${current + 1} / ${sections.length}`;
  document.getElementById("notes-copy").textContent = notesText[current];
  progress.value = current + 1;
  previous.disabled = current === 0;
  next.disabled = current === sections.length - 1;
  menuButtons.forEach((button, i) => button.setAttribute("aria-current", i === current ? "page" : "false"));
  if (save) {
    try { localStorage.setItem(storageKey, String(current)); } catch {}
    try { history.replaceState(null, "", `#${current + 1}`); } catch {}
  }
}

function modal(dialog, origin) {
  returnFocus = origin;
  dialog.showModal();
}

function toggleNotes() {
  notes.hidden = !notes.hidden;
  notesButton.setAttribute("aria-expanded", String(!notes.hidden));
}

async function fullscreen() {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch {
    fullButton.title = "可使用浏览器全屏快捷键 F11";
  }
}

const list = document.getElementById("contents-list");
const menuButtons = titles.map((title, i) => {
  const li = document.createElement("li");
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = title;
  button.addEventListener("click", () => { show(i); contents.close(); });
  li.append(button);
  list.append(li);
  return button;
});

function makeTrigger(element, label, open) {
  element.tabIndex = 0;
  element.setAttribute("role", "button");
  element.setAttribute("aria-label", label);
  element.addEventListener("click", open);
  element.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      event.stopPropagation();
      open();
    }
  });
}

const zoomHeading = document.getElementById("zoom-heading");
const enlarged = zoom.querySelector("img");
const zoomCopy = zoom.querySelector("p");
for (const figure of document.querySelectorAll("[data-zoom]")) {
  makeTrigger(figure, "放大查看界面截图", () => {
    const original = figure.querySelector("img");
    zoomHeading.textContent = "界面证据";
    enlarged.hidden = false;
    enlarged.src = original.src;
    enlarged.alt = original.alt;
    zoomCopy.textContent = original.alt;
    modal(zoom, figure);
  });
}

for (const item of document.querySelectorAll("[data-scope]")) {
  const label = item.querySelector(".label").textContent;
  makeTrigger(item, `查看${label}口径`, () => {
    zoomHeading.textContent = label;
    enlarged.hidden = true;
    zoomCopy.textContent = item.dataset.scope;
    modal(zoom, item);
  });
}

for (const dialog of [contents, zoom]) {
  dialog.querySelector("[data-close]").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => returnFocus?.focus());
}

previous.addEventListener("click", () => show(current - 1));
next.addEventListener("click", () => show(current + 1));
document.getElementById("contents-button").addEventListener("click", event => modal(contents, event.currentTarget));
notesButton.addEventListener("click", toggleNotes);
document.getElementById("print-button").addEventListener("click", async () => {
  for (const section of sections) {
    section.style.display = "block";
  }
  await document.fonts.ready;
  for (const section of sections) section.style.removeProperty("display");
  window.print();
});
fullButton.addEventListener("click", fullscreen);
document.addEventListener("fullscreenchange", () => {
  fullButton.textContent = document.fullscreenElement ? "退出全屏" : "全屏";
  resize();
});

document.addEventListener("keydown", event => {
  if (contents.open || zoom.open || event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.key === " " && event.target.closest("button")) return;
  const actions = {
    ArrowRight: () => show(current + 1), ArrowDown: () => show(current + 1),
    PageDown: () => show(current + 1), " ": () => show(current + (event.shiftKey ? -1 : 1)),
    ArrowLeft: () => show(current - 1), ArrowUp: () => show(current - 1),
    PageUp: () => show(current - 1), Home: () => show(0), End: () => show(sections.length - 1),
    f: fullscreen, n: toggleNotes, t: () => modal(contents, controls),
  };
  const action = actions[event.key];
  if (action) { event.preventDefault(); action(); }
});

const hash = () => /^#[1-9]\d*$/.test(location.hash) ? Number(location.hash.slice(1)) - 1 : null;
let stored = 0;
try { stored = Number(localStorage.getItem(storageKey)) || 0; } catch {}
if (new URLSearchParams(location.search).has("export")) document.documentElement.classList.add("export-view");
addEventListener("hashchange", () => show(hash() ?? 0, false));
addEventListener("resize", resize);
resize();
show(hash() ?? stored, false);
