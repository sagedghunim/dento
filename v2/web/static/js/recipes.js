// Team & settings: each procedure's follow-up recipe (Saged, 2026-11-13). The sessions the doctor is offered after
// recording the procedure: edit them, turn them off, or add them to another procedure. One PATCH per save
// (procedures/{id}, changes.follow_up), with the dialog's request key until a definite answer.
// Redone 2026-11-29 (Saged): "Add follow-ups" picks the procedure first from a list that filters as you type; each
// session is a row "أول إجراء / الإجراء التاني…" with its days and its procedure (a list too, free text allowed).
// A row's days count from the session before it, so moving one moves the rest; the recipe stores days from the
// visit (each row's days added up). No visit fee and no empty "session" box.
import { errorMessage, get, isOk } from "./api.js";
import { combo, plain } from "./combo.js";
import { Submitter, el, openDialog, wireClose } from "./dialogs.js";
import { asciiDigits, localDigits } from "./numbers.js";
import { toast } from "./shell.js";
import { t } from "./strings.js";

const card = document.querySelector("[data-recipes]");
const dialog = document.getElementById("recipe-dialog");
if (card && dialog) {
  const list = card.querySelector("[data-recipe-list]");
  const status = card.querySelector("[data-recipe-status]");
  const search = card.querySelector("[data-recipe-search]");
  const steps = dialog.querySelector("[data-recipe-steps]");
  const addButton = dialog.querySelector("[data-recipe-add]");
  const form = dialog.querySelector("form");
  const submitter = new Submitter(dialog, { label: t("recipe_title") });
  const english = document.documentElement.lang === "en";
  const pick = dialog.querySelector("[data-recipe-pick]");
  const pickInput = pick.querySelector("input");
  const ordinals = t("proc_ordinals").split(",");
  // A doctor keeps the follow-ups of their own sections only (Saged, 2026-11-22); the owner every section's.
  const mine = card.dataset.sections ? new Set(card.dataset.sections.split(",").map(Number)) : null;
  const MAX_DAYS = 730;
  let procedures = [];
  let editing = null;
  wireClose(dialog);

  const labelOf = (step) => (english && step.label_en ? step.label_en : step.label);
  const summary = (p) => p.follow_up.map((s) => `${t("in_days", { n: localDigits(s.days) })}: ${labelOf(s)}`).join(" · ");
  const matches = (items, typed, max = 60) => {
    const q = plain(typed.trim());
    return (q ? items.filter((p) => plain(p.name).includes(q)) : items).slice(0, max);
  };

  function render() {
    const q = search.value.trim();
    const shown = q ? matches(procedures, q, 40) : procedures.filter((p) => p.follow_up.length).slice(0, 40);
    list.replaceChildren(...shown.map((p) => {
      const li = el("li");
      const what = el("span");
      const name = el("bdi", null, p.name);
      name.dir = "auto";
      what.append(el("strong", null, ""), el("br"), el("span", "muted", p.follow_up.length ? summary(p) : t("recipe_none")));
      what.firstChild.append(name);
      const edit = el("button", "btn ghost", p.follow_up.length ? t("recipe_edit") : t("recipe_add"));
      edit.type = "button";
      edit.setAttribute("aria-label", `${edit.textContent}: ${p.name}`);
      edit.addEventListener("click", () => open(p, edit));
      li.append(what, edit);
      return li;
    }));
    status.textContent = shown.length ? "" : q ? t("proc_none") : t("recipe_none");
  }

  // Each row's title and days label follow its place: the first counts from the procedure, the others from the row
  // before.
  function renumber() {
    [...steps.children].forEach((li, i) => {
      li.querySelector("[data-step-title]").textContent = i === 0 ? t("recipe_first") : t("recipe_nth", { n: ordinals[i] || i + 1 });
      li.querySelector("[data-step-days]").textContent = i === 0 ? t("recipe_days") : t("recipe_days_next");
      li.querySelector("[data-step-remove]").setAttribute("aria-label", `${t("remove")}: ${li.querySelector("[data-step-title]").textContent}`);
    });
    addButton.hidden = !editing;
  }

  // One session: after how many days, and its procedure from this procedure's section (or free text).
  function addStep(step = { days: 7, label: "", label_en: "", visit_price: "none", procedure_id: null }, gap = step.days) {
    const li = el("li", "recipe-step");
    li.step = step;  // keeps what the row doesn't show (its visit fee, the other language's name)
    li.procId = step.procedure_id || null;
    const head = el("div", "recipe-step-head");
    const title = el("strong", null, "");
    title.dataset.stepTitle = "";
    const remove = el("button", "icon-btn", "×");
    remove.type = "button";
    remove.dataset.stepRemove = "";
    remove.addEventListener("click", () => { if (submitter.unknown) return; li.remove(); renumber(); });
    head.append(title, remove);

    const days = el("input");
    days.name = "days";
    days.value = localDigits(gap);
    days.inputMode = "numeric";
    days.maxLength = 3;
    days.dir = "ltr";
    days.autocomplete = "off";
    const daysLabel = el("label", "field recipe-days");
    const daysText = el("span", null, "");
    daysText.dataset.stepDays = "";
    daysLabel.append(daysText, days);

    const box = el("div", "field combo recipe-proc");
    const name = el("input");
    name.name = "label";
    name.value = labelOf(step);
    name.maxLength = 80;
    name.dir = "auto";
    name.autocomplete = "off";
    name.placeholder = t("recipe_proc_ph");
    name.setAttribute("aria-label", t("recipe_proc_label"));
    const drop = el("ul", "combo-list");
    drop.hidden = true;
    box.append(name, drop);
    const section = procedures.filter((p) => p.section_id === editing.section_id);
    combo(name, drop, (typed) => matches(section, typed).map((p) => ({
      label: p.name, on: li.procId === p.id,
      pick: () => { name.value = p.name; li.procId = p.id; },
    })), { blocked: () => Boolean(submitter.unknown) });
    // Typing something else is free text: the session keeps the name, with no procedure behind it.
    name.addEventListener("input", () => {
      const same = section.find((p) => plain(p.name) === plain(name.value.trim()));
      li.procId = same ? same.id : null;
    });

    li.append(head, daysLabel, box);
    steps.append(li);
    renumber();
    return name;
  }

  // The stored days are from the visit; each row shows its gap from the one before (the real gap: nothing the
  // doctor did not touch is changed; a gap under 1 is refused on save).
  function showSteps(recipe) {
    steps.replaceChildren();
    let before = 0;
    for (const s of [...recipe].sort((a, b) => a.days - b.days)) { addStep(s, s.days - before); before = s.days; }
    if (!recipe.length) addStep();
    renumber();
  }

  // "Add follow-ups" (Saged, 2026-11-22; redone 2026-11-29): pick the procedure first, then its sessions. A
  // procedure that has some opens them to change.
  function openNew(opener) {
    if (submitter.holdsUnknown()) { openDialog(dialog, opener); return; }
    editing = null;
    submitter.reset();
    steps.replaceChildren();
    pickInput.value = "";
    dialog.querySelector("[data-recipe-name]").textContent = "";
    pick.hidden = false;
    renumber();
    openDialog(dialog, opener);
    pickInput.focus();
  }

  function choose(p) {
    editing = p;
    pickInput.value = p.name;
    dialog.querySelector("[data-recipe-name]").textContent = p.name;
    showSteps(p.follow_up);
    steps.querySelector('[name="days"]').focus();
  }
  combo(pickInput, pick.querySelector(".combo-list"), (typed) => matches(procedures, typed).map((p) => ({
    label: p.follow_up.length ? `${p.name} · ${summary(p)}` : p.name, on: editing === p, pick: () => choose(p),
  })), { blocked: () => Boolean(submitter.unknown) });
  // Typing a procedure's exact name picks it; other typing keeps the rows (only picking another procedure replaces
  // them), and nothing changes while a save's answer is unknown.
  const exact = () => procedures.find((p) => plain(p.name) === plain(pickInput.value.trim()));
  pickInput.addEventListener("input", () => {
    if (submitter.unknown) return;
    const p = exact();
    if (p && p !== editing) choose(p);
  });

  function open(p, opener) {
    if (!submitter.holdsUnknown()) {
      pick.hidden = true;
      editing = p;
      submitter.reset();
      showSteps(p.follow_up);
      dialog.querySelector("[data-recipe-name]").textContent = p.name;
    }
    openDialog(dialog, opener);
  }

  function read() {
    const out = [];
    let total = 0;
    for (const li of steps.children) {
      const text = li.querySelector('[name="label"]').value.trim();
      const gap = Number(asciiDigits(li.querySelector('[name="days"]').value.trim()));
      if (!text) return null;
      if (!Number.isInteger(gap) || gap < 1) return null;
      total += gap;
      if (total > MAX_DAYS) return null;
      const old = li.step;
      const extra = { visit_price: old.visit_price || "none", procedure_id: li.procId };
      out.push(english ? { days: total, label: old.label || text, label_en: text, ...extra }
        : { days: total, label: text, label_en: old.label === text ? old.label_en || "" : "", ...extra });
    }
    return out;
  }

  async function saveRecipe(recipe) {
    const body = submitter.unknown ? submitter.unknown.body : { changes: { follow_up: recipe } };
    const result = await submitter.run("PATCH", `/api/v1/procedures/${editing.id}`, body, `${t("recipe_title")} · ${editing.name}`);
    if (!result || !isOk(result)) return;
    editing.follow_up = result.data.procedure.follow_up || [];
    dialog.close();
    render();
    toast(t("recipe_saved", { name: editing.name }));
  }

  card.querySelector("[data-recipe-new]").addEventListener("click", (event) => openNew(event.currentTarget));
  addButton.addEventListener("click", () => {
    if (submitter.unknown) return;
    if (!editing) { submitter.say(t("recipe_pick")); pickInput.focus(); return; }
    if (steps.children.length >= 6) { submitter.say(t("recipe_max")); return; }
    addStep().focus();
  });
  dialog.querySelector("[data-recipe-off]").addEventListener("click", () => { if (!submitter.unknown && editing) saveRecipe([]); });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (submitter.unknown) { saveRecipe(null); return; }
    if (!editing && !pick.hidden && exact()) choose(exact());
    if (!editing) { submitter.say(t("recipe_pick")); pickInput.focus(); return; }
    const recipe = read();
    if (!recipe) { submitter.say(t("recipe_bad")); return; }
    saveRecipe(recipe);
  });
  search.addEventListener("input", render);

  (async () => {
    status.textContent = t("loading");
    const result = await get("/api/v1/procedures");
    if (!isOk(result)) { status.textContent = errorMessage(result, t("failed")); return; }
    procedures = result.data.items.filter((p) => !mine || mine.has(p.section_id)).map((p) => ({ id: p.id, name: p.name, section_id: p.section_id, follow_up: p.follow_up || [] }));
    render();
  })();
}
