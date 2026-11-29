// A field that drops a list under it (Saged, 2026-11-25): a tap opens it, typing filters it, arrows and Enter pick,
// the list scrolls. Our own list, not the browser's <datalist>, whose drop-down froze on Windows (2026-11-19).
// options(typed) -> [{label, on?, pick()}]; blocked() -> true while a save is in flight.
import { el } from "./dialogs.js";

// The search form of a text: lower case, no Arabic marks, the common letter variants folded.
export const plain = (text) => (text || "").toLocaleLowerCase().replace(/[ً-ْـ]/g, "")
  .replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه");

// The sound of a text in one alphabet (Saged, 2026-11-29: "آدم" finds ADAM and "ad" finds آدم, in every search).
// The same rule as core/text.py name_sound and patients' name_sound column: change all three together.
const SOUND_PAIRS = [["x", "ks"], ["sh", "x"], ["ch", "x"], ["kh", "k"], ["gh", "g"], ["th", "t"], ["ph", "f"]];
const SOUND_FROM = "بتثجحخدذرزسشصضطظغفقكلمنهگپچژڤcqjvpaeiouywاويءعئؤ";
const SOUND_TO = "bttghkdzrzsxsdtzgfkklmnhgbxgfkkgfb";
const soundOf = (word) => {
  let text = plain(word);
  for (const [pair, to] of SOUND_PAIRS) text = text.split(pair).join(to);
  text = [...text].map((c) => { const i = SOUND_FROM.indexOf(c); return i < 0 ? c : (SOUND_TO[i] || ""); }).join("");
  return text.replace(/[^a-z0-9 ]/g, "").replace(/h( |$)/g, "$1");
};
export const sound = (text) => soundOf(text).replace(/ /g, "").replace(/(.)\1+/g, "$1");

// A search hit: the text holds what was typed, or the typed sound starts the text's sound from one of its words.
export const hit = (text, typed) => {
  const q = plain(typed).trim();
  if (!q) return true;
  const hay = plain(text);
  if (hay.includes(q)) return true;
  const key = sound(q);
  if (!key) return false;
  const words = hay.split(/\s+/).filter(Boolean);
  return words.some((_, i) => sound(words.slice(i).join(" ")).startsWith(key));
};

let seq = 0;

export function combo(input, listEl, options, { onEnter, blocked } = {}) {
  let active = -1;
  let shown = [];
  if (!listEl.id) { seq += 1; listEl.id = `combo-${seq}`; }
  listEl.setAttribute("role", "listbox");
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-controls", listEl.id);
  input.setAttribute("aria-expanded", "false");
  const close = () => {
    listEl.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  };
  const mark = () => {
    [...listEl.children].forEach((li, i) => li.classList.toggle("active", i === active));
    const li = listEl.children[active];
    if (li) { input.setAttribute("aria-activedescendant", li.id); li.scrollIntoView({ block: "nearest" }); }
    else input.removeAttribute("aria-activedescendant");
  };
  const choose = (item) => { if (blocked && blocked()) return; item.pick(); close(); };
  function open() {
    shown = options(input.value);
    active = -1;
    listEl.replaceChildren(...shown.map((item, i) => {
      const li = el("li", item.on ? "on" : null);
      li.id = `${listEl.id}-${i}`;
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", item.on ? "true" : "false");
      const name = el("bdi", null, item.label);
      name.dir = "auto";
      li.append(name);
      if (item.on) { const tick = el("span", "combo-tick", "✓"); tick.setAttribute("aria-hidden", "true"); li.append(tick); }
      li.addEventListener("mousedown", (event) => event.preventDefault());  // the field keeps the focus
      li.addEventListener("click", () => choose(item));
      return li;
    }));
    listEl.hidden = !shown.length;
    input.setAttribute("aria-expanded", shown.length ? "true" : "false");
  }
  input.addEventListener("focus", open);
  input.addEventListener("click", () => { if (listEl.hidden) open(); });
  input.addEventListener("input", open);
  input.addEventListener("blur", close);
  listEl.addEventListener("mousedown", (event) => event.preventDefault());  // its scrollbar keeps the list open
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (listEl.hidden) { open(); return; }
      if (!shown.length) return;
      active = (active + (event.key === "ArrowDown" ? 1 : -1) + shown.length) % shown.length;
      mark();
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (active >= 0 && !listEl.hidden) choose(shown[active]); else if (onEnter) onEnter();
    } else if (event.key === "Escape" && !listEl.hidden) {
      event.preventDefault();   // closes the list, not the sheet
      event.stopPropagation();
      close();
    }
  });
  return { open, close };
}
