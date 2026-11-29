// The visit's procedures in Book and Walk-in (Saged, 2026-11-28): rows "الإجراء الأول / التاني…", each a pick list
// that filters as you type; "+ إجراء كمان" adds one; up to 8 chips for the services booked most fill the next empty
// row (a pressed chip takes its service off). No count or tooth: the doctor sets them at the visit. The first row is
// the dialog's main service, handed to `setMain(id or null)`; the others are its more procedures, one each, each its
// own line on the bill. `onChange` runs after every change. The dialog tells it when it picks its main service itself
// (sync) and which services its doctor or section leaves out (filter). Markup: web/_service_picks.html.
import { el } from "./dialogs.js";
import { t } from "./strings.js";
import { hit } from "./combo.js";

const MAX_ROWS = 11;  // the main service and scheduling.rules.MAX_EXTRAS more
const QUICK = 8;
const plain = (text) => (text || "").toLocaleLowerCase().replace(/[ً-ْـ]/g, "")
  .replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه");
const bdi = (text) => { const node = el("bdi", null, text); node.dir = "auto"; return node; };

export function wirePicks(form, { setMain, onChange }) {
  const box = form.querySelector("[data-picks]");
  if (!box) return { items: () => [], names: () => [], reset() {}, twice: () => false, sync() {}, filter() {} };
  const all = [...box.querySelectorAll("[data-pick-source] li")].map((li) => ({
    id: li.dataset.id, name: li.textContent.trim(), section: li.dataset.section || "", group: li.dataset.group || "",
    consult: li.dataset.kind === "consultation",
  }));
  const byId = new Map(all.map((s) => [s.id, s]));
  const popular = (box.dataset.popular || "").split(",").filter((id) => byId.has(id));
  const rowsBox = box.querySelector("[data-pick-rows]");
  const rowTemplate = box.querySelector("template[data-pick-row]");
  const add = box.querySelector("[data-pick-add]");
  const quick = box.querySelector("[data-quick]");
  const quickHead = box.querySelector("[data-quick-head]");
  const ordinals = t("proc_ordinals").split(",");
  const uid = (form.closest("dialog") || form).id || "picks";
  let off = () => false;
  let rows = [];  // [{li, input, list, id}]
  let lastMain = null;
  let dropped = null;  // the consultation a procedure took the place of: back when the procedures all go

  // Only the first row (the visit's service, which sets the section and the doctor) keeps to the section; every
  // other row offers every procedure (Saged, 2026-11-28: "كل الأوبشنز مفتوحة").
  const usable = (s, row) => (rows[0] && row !== rows[0]) || !off(s.section);
  const picked = () => rows.map((r) => r.id).filter(Boolean);
  const extras = () => rows.slice(1).map((r) => r.id).filter(Boolean);
  const mainId = () => (rows[0] && rows[0].id) || null;
  // A first procedure that is not a consultation keeps the consultation out of every other row (Saged, 2026-11-28):
  // out of their lists and out of the chips.
  const noConsult = () => Boolean(mainId()) && !byId.get(mainId()).consult;

  function paint() {
    rows.forEach((r, i) => {
      const label = r.li.querySelector(".proc-n");
      label.textContent = t("proc_n", { n: ordinals[i] || String(i + 1) });
      label.htmlFor = r.input.id = `${uid}-pick-${i}`;
      r.list.id = `${uid}-pick-list-${i}`;
      r.input.setAttribute("aria-controls", r.list.id);
      const remove = r.li.querySelector("[data-pick-remove]");
      remove.setAttribute("aria-label", t("proc_remove", { name: r.id ? byId.get(r.id).name : label.textContent }));
      remove.title = remove.getAttribute("aria-label");
    });
    add.hidden = rows.length >= MAX_ROWS;
    const ids = picked();
    // Only what the clinic really booked most (Saged, 2026-11-28), never filled up from the price list.
    const shown = popular.map((id) => byId.get(id)).filter((s) => (mainId() || usable(s, rows[0])) && !(s.consult && noConsult()))
      .slice(0, QUICK);
    quickHead.hidden = quick.hidden = !shown.length;
    quick.replaceChildren(...shown.map((s) => {
      const chip = el("button", "chip-btn");
      chip.type = "button";
      chip.dataset.id = s.id;
      chip.setAttribute("aria-pressed", String(ids.includes(s.id)));
      chip.append(bdi(s.name));
      return chip;
    }));
  }
  // A procedure picked takes the consultation's place (Saged, 2026-11-28): its row goes by itself, and comes back
  // when the procedures picked after it are all removed. A consultation the user removed stays removed.
  function procedurePicked(row) {
    if (!row.id || byId.get(row.id).consult) return;
    rows.filter((r) => r !== row && r.id && byId.get(r.id).consult).forEach((r) => {
      dropped = r.id;
      rows.splice(rows.indexOf(r), 1);
      r.li.remove();
    });
  }
  function emptied() {
    if (!dropped || picked().length) return;
    set(rows[0], dropped);
    dropped = null;
  }
  function changed() {
    const main = mainId();
    paint();
    if (main !== lastMain) { lastMain = main; setMain(main ? Number(main) : null); }
    onChange();
  }
  function set(row, id) {
    row.id = id;
    row.input.value = id ? byId.get(id).name : "";
  }
  function addRow(id = null) {
    if (rows.length >= MAX_ROWS) return null;
    const li = rowTemplate.content.firstElementChild.cloneNode(true);
    const row = { li, input: li.querySelector("[data-pick-q]"), list: li.querySelector(".combo-list"), id: null };
    rows.push(row);
    rowsBox.append(li);
    wireList(row);
    set(row, id);
    return row;
  }
  function wireList(row) {
    const { input, list } = row;
    let active = -1;
    const options = () => [...list.querySelectorAll('[role="option"]')];
    const mark = () => {
      options().forEach((li, i) => { li.classList.toggle("active", i === active); li.setAttribute("aria-selected", String(i === active)); });
      const li = options()[active];
      if (li) { input.setAttribute("aria-activedescendant", li.id); li.scrollIntoView({ block: "nearest" }); }
      else input.removeAttribute("aria-activedescendant");
    };
    const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); active = -1; };
    const choose = (s) => { set(row, s.id); close(); procedurePicked(row); changed(); };
    const open = () => {
      const typed = input.value.trim();
      // A row showing its own pick lists everything; typing filters, the names that start with it first.
      const q = row.id && typed === byId.get(row.id).name ? "" : plain(typed);
      const others = picked().filter((id) => id !== row.id);
      const noCons = row !== rows[0] && noConsult();
      const shown = all.filter((s) => usable(s, row) && !others.includes(s.id) && !(s.consult && noCons)
        && (!q || hit(s.name, q)))
        .sort((a, b) => (q && plain(a.name).startsWith(q) ? 0 : 1) - (q && plain(b.name).startsWith(q) ? 0 : 1));
      let group = null;
      const items = [];
      shown.forEach((s, i) => {
        if (!q && s.group && s.group !== group) {
          group = s.group;
          const head = el("li", "combo-head", s.group);
          head.setAttribute("role", "presentation");
          items.push(head);
        }
        const li = el("li");
        li.id = `${list.id}-${i}`;
        li.setAttribute("role", "option");
        li.append(bdi(s.name));
        if (s.id === row.id) li.classList.add("on");
        li.addEventListener("click", () => choose(s));
        items.push(li);
      });
      if (!shown.length) {
        const none = el("li", "muted", t("proc_none"));
        none.setAttribute("aria-disabled", "true");
        items.push(none);
      }
      list.replaceChildren(...items);
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      active = -1;
      mark();
    };
    input.addEventListener("focus", open);
    input.addEventListener("click", () => { if (list.hidden) open(); });
    input.addEventListener("input", () => {
      if (!input.value.trim() && row.id) { row.id = null; changed(); }  // the consultation waits for the blur
      open();
    });
    // Words typed but not picked go back to the row's pick: a service comes from the list only.
    // Every pick cleared: the consultation the procedures took the place of comes back then, never mid-typing.
    input.addEventListener("blur", () => {
      close();
      set(row, row.id);
      if (dropped && !picked().length) { emptied(); changed(); }
    });
    list.addEventListener("mousedown", (event) => event.preventDefault());  // its scrollbar keeps the list open
    input.addEventListener("keydown", (event) => {
      const opts = options();
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (list.hidden) { open(); return; }
        if (!opts.length) return;
        active = (active + (event.key === "ArrowDown" ? 1 : -1) + opts.length) % opts.length;
        mark();
      } else if (event.key === "Enter") {
        event.preventDefault();  // never submits the form from the pick list
        if (!list.hidden && opts[active]) opts[active].click();
        else if (!list.hidden && opts.length === 1) opts[0].click();
      } else if (event.key === "Escape" && !list.hidden) {
        event.preventDefault();
        event.stopPropagation();
        close();
      }
    });
  }
  function removeRow(row) {
    if (row.id && byId.get(row.id).consult) dropped = null;  // removed by the user: it stays removed
    if (rows.length === 1) { set(row, null); emptied(); changed(); return; }
    const at = rows.indexOf(row);
    rows.splice(at, 1);
    row.li.remove();
    emptied();
    changed();
    (rows[at] || rows[at - 1]).input.focus();
  }

  rowsBox.addEventListener("click", (event) => {
    const remove = event.target.closest("[data-pick-remove]");
    if (remove) removeRow(rows.find((r) => r.li.contains(remove)));
  });
  add.addEventListener("click", () => {
    const row = rows.find((r) => !r.id) || addRow();
    paint();
    if (row) row.input.focus();
  });
  quick.addEventListener("click", (event) => {
    const chip = event.target.closest("[data-id]");
    if (!chip) return;
    const there = rows.find((r) => r.id === chip.dataset.id);
    if (there) { removeRow(there); return; }
    const row = rows.find((r) => !r.id) || addRow();
    if (!row) return;
    set(row, chip.dataset.id);
    procedurePicked(row);
    changed();
  });

  function reset() {
    rows.forEach((r) => r.li.remove());
    rows = [];
    addRow();
    lastMain = null;
    dropped = null;
    paint();
  }
  reset();

  return {
    // Rows 2+ only: an emptied first row never makes the second the main service.
    items: () => extras().map((id) => ({ service_id: Number(id), qty: 1 })),
    names: () => extras().map((id) => ({ name: byId.get(id).name, qty: 1 })),
    twice: () => false,  // a service in one row is left out of the other rows' lists
    reset,
    // The dialog picked its main service itself (its default, a treatment that goes on): the first row shows it.
    sync(id) {
      const want = id ? String(id) : null;
      if (want === mainId() || (want && !byId.has(want))) return;
      const dup = want && rows.slice(1).find((r) => r.id === want);
      if (dup) { rows.splice(rows.indexOf(dup), 1); dup.li.remove(); }
      set(rows[0], want);
      procedurePicked(rows[0]);
      lastMain = want;
      paint();
    },
    // `off(section)` true leaves a service out (another section's): out of the lists and the chips, and off its row.
    filter(fn) {
      off = fn;
      let main = false;
      if (rows[0] && rows[0].id && !usable(byId.get(rows[0].id), rows[0])) { set(rows[0], null); main = true; dropped = null; }
      if (main) changed(); else paint();
    },
  };
}
