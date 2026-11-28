// The patient file's installments. The desk sets each plan (Saged, 2026-11-28): the down payment today (a tiny %
// turns it into a percent of the whole amount), how many times, then one row for each part, pre-filled with what is
// left divided by their count (decimals shown, the last row takes the leftover piastre) and each with its own gap
// after the one before, like the visit's next-visit rows. One POST patients/{id}/installments; "Reschedule" sets
// what is left of the running plan again with one PUT; "Cancel the installments" is one DELETE. The page is read
// again after each.
import { errorMessage, isOk, newKey, save } from "./api.js";
import { Submitter, openDialog, wireClose } from "./dialogs.js";
import { amountInput, asciiDigits, localDigits, moneyText, parsePiastres } from "./numbers.js";
import { toast } from "./shell.js";
import { t } from "./strings.js";

const card = document.querySelector("[data-installments]");
const dialog = document.getElementById("inst-dialog");
const plan = document.getElementById("inst-plan") ? JSON.parse(document.getElementById("inst-plan").textContent) : null;
const defaults = document.getElementById("inst-defaults") ? JSON.parse(document.getElementById("inst-defaults").textContent) : {};
const today = defaults.today || "";
const addDays = (iso, days) => { const d = new Date(`${iso}T12:00:00`); d.setDate(d.getDate() + days); return d.toISOString().slice(0, 10); };
const dayText = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString(document.documentElement.lang, { weekday: "long", day: "numeric", month: "long", year: "numeric" });

if (card && dialog) {
  const form = dialog.querySelector("form");
  const down = form.elements.namedItem("down");
  const count = form.elements.namedItem("count");
  const pct = dialog.querySelector("[data-inst-pct]");
  const rows = dialog.querySelector("[data-inst-rows]");
  const rowTemplate = dialog.querySelector("[data-inst-row]");
  const error = dialog.querySelector("[data-error]");
  const ordinals = t("inst_ordinals").split("|");
  // One request key until a definite answer: a dropped line never sends a second plan (Submitter, as on Today).
  const submitter = new Submitter(dialog, { label: t("inst_title") });
  let base = 0;
  let pctOf = 0;  // what the % is of: always the plan's original amount (Saged, 2026-11-29), even when rescheduling
  let sentCount = 0;  // the parts of the request sent, for the toast after a "Try again"  // what is being split: all he owes, or what is left of the running plan
  let mode = "new";
  wireClose(dialog);

  const whole = (input) => {
    const text = asciiDigits(input.value.trim());
    return text === "" || !/^\d+$/.test(text) ? null : Number(text);
  };
  // The down payment in piastres: a percent of the whole amount with % on (10 → 10%), else the amount typed.
  function downAmount() {
    if (!down.value.trim()) return 0;
    if (pct.getAttribute("aria-pressed") === "true") {
      const hundredths = parsePiastres(down.value);  // "12,5" or "١٢٫٥" → 1250 = 12.5%
      return hundredths !== null && hundredths <= 10000 ? Math.round((pctOf * hundredths) / 10000) : null;
    }
    const p = parsePiastres(down.value);
    return p === null || p === undefined || Number.isNaN(p) ? null : p;
  }
  // `rest` over `n` parts with their decimals as they are; the last one takes the leftover piastre.
  function split(rest, n) {
    const each = Math.floor(rest / n);
    return Array.from({ length: n }, (_, i) => (i === n - 1 ? rest - each * (n - 1) : each));
  }
  const gapOf = (li) => {
    const n = whole(li.querySelector("[data-inst-n]"));
    return n === null ? null : n * Number(li.querySelector("[data-inst-unit]").value);
  };
  // The days, chained: the first after today, each next one after the one before.
  function dates() {
    let day = today;
    for (const li of rows.children) {
      const gap = gapOf(li);
      day = gap === null || day === null ? null : addDays(day, gap);
      li.dataset.day = day || "";
      li.querySelector("[data-inst-date]").textContent = day ? dayText(day) : "";
    }
  }
  function sums() {
    const left = base - (downAmount() || 0);
    const total = [...rows.children].reduce((sum, li) => sum + (parsePiastres(li.querySelector("[data-inst-amount]").value) || 0), 0);
    const box = dialog.querySelector("[data-inst-sum]");
    box.hidden = !rows.children.length;
    box.textContent = t("inst_sum", { sum: moneyText(total), left: moneyText(left) });
    box.classList.toggle("form-error", total !== left);
  }
  // Down payment or count changed: the rows are made again, keeping each row's gap, the amounts suggested again.
  function rebuild() {
    const d = downAmount();
    const moneyBox = dialog.querySelector("[data-inst-down-money]");
    moneyBox.textContent = pct.getAttribute("aria-pressed") === "true" && d ? `= ${moneyText(d)}` : "";
    const left = d === null ? null : base - d;
    dialog.querySelector("[data-inst-left]").textContent = left !== null && left > 0 ? t("inst_left", { amount: moneyText(left) }) : "";
    const n = whole(count);
    const wanted = n && n >= 1 && n <= 60 && left > 0 ? n : 0;
    while (rows.children.length > wanted) rows.lastElementChild.remove();
    while (rows.children.length < wanted) {
      const li = rowTemplate.content.firstElementChild.cloneNode(true);
      const prev = rows.lastElementChild;
      li.querySelector("[data-inst-n]").value = prev ? prev.querySelector("[data-inst-n]").value : "1";
      li.querySelector("[data-inst-unit]").value = prev ? prev.querySelector("[data-inst-unit]").value : "30";
      rows.append(li);
    }
    const amounts = wanted ? split(left, wanted) : [];
    if (d === null) error.textContent = t("inst_down_bad");
    else if (n !== null && (n < 1 || n > 60)) error.textContent = t("inst_count_bad");
    else error.textContent = "";
    [...rows.children].forEach((li, i) => {
      li.querySelector(".plan-n").textContent = t("inst_part", { n: ordinals[i] || localDigits(i + 1) });
      li.querySelector("[data-after-first]").hidden = i > 0;
      li.querySelector("[data-after-prev]").hidden = i === 0;
      li.querySelector("[data-inst-amount]").value = amountInput(amounts[i]);
    });
    dates();
    sums();
  }

  function open(which, opener) {
    if (submitter.holdsUnknown()) { openDialog(dialog, opener); return; }  // never a new key over an unknown save
    mode = which;
    base = which === "reschedule" ? plan.left : Number(defaults.owed) || 0;  // the server's own sum
    pctOf = which === "reschedule" ? plan.total : base;
    form.reset();
    rows.replaceChildren();
    pct.setAttribute("aria-pressed", "false");
    submitter.reset();
    dialog.querySelector("[data-inst-heading]").textContent = which === "reschedule" ? t("inst_reschedule") : t("inst_split");
    dialog.querySelector("[data-inst-owed]").textContent = moneyText(base);
    rebuild();
    openDialog(dialog, opener);
  }

  card.addEventListener("click", async (event) => {
    const opener = event.target.closest("[data-inst-open]");
    if (opener) open("new", opener);
    const again = event.target.closest("[data-inst-reschedule]");
    if (again && plan) open("reschedule", again);
    const cancel = event.target.closest("[data-inst-cancel]");
    if (cancel && window.confirm(t("inst_cancel_confirm"))) {
      cancel.disabled = true;
      const result = await save("DELETE", `/api/v1/patients/${card.dataset.patient}/installments`, null, { key: newKey(), label: t("inst_title") });
      if (result.settled && isOk(result)) { toast(t("inst_cancelled")); window.location.reload(); return; }
      cancel.disabled = false;
      card.querySelector("[data-inst-error]").textContent = errorMessage(result, t("failed"));
    }
  });
  pct.addEventListener("click", () => {
    pct.setAttribute("aria-pressed", pct.getAttribute("aria-pressed") === "true" ? "false" : "true");
    rebuild();
    down.focus();
  });
  form.addEventListener("input", (event) => {
    if (event.target === down || event.target === count) rebuild();
    else if (event.target.matches("[data-inst-amount]")) sums();
    else dates();
  });
  form.addEventListener("change", (event) => { if (event.target.matches("[data-inst-unit]")) dates(); });

  // The parts to send, or null with the reason shown.
  function parts() {
    const d = downAmount();
    if (d === null || d < 0 || d >= base) { error.textContent = t("inst_down_bad"); down.focus(); return null; }
    if (!rows.children.length) { error.textContent = t("inst_count_bad"); count.focus(); return null; }
    const out = d ? [{ due_on: today, amount: d }] : [];
    for (const li of rows.children) {
      const amount = parsePiastres(li.querySelector("[data-inst-amount]").value);
      if (!amount || amount <= 0) { error.textContent = t("inst_amount_bad"); li.querySelector("[data-inst-amount]").focus(); return null; }
      if (!li.dataset.day) { error.textContent = t("inst_gap_bad"); li.querySelector("[data-inst-n]").focus(); return null; }
      out.push({ due_on: li.dataset.day, amount });
    }
    const total = out.reduce((sum, p) => sum + p.amount, 0);
    if (total !== base) { error.textContent = t("inst_sum_bad", { left: moneyText(base - d) }); return null; }
    return out;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    // "Try again" after an unknown answer resends the same request; parts() is only read for a new one.
    const list = submitter.holdsUnknown() ? [] : parts();
    if (!list) return;
    if (list.length) sentCount = list.length;
    const result = await submitter.run(mode === "reschedule" ? "PUT" : "POST", `/api/v1/patients/${card.dataset.patient}/installments`,
      { parts: list.map((p) => ({ due_on: p.due_on, amount: p.amount })) });
    if (result && isOk(result)) {
      dialog.close();
      toast(mode === "reschedule" ? t("inst_rescheduled") : t("inst_saved", { n: localDigits(sentCount) }));
      window.location.reload();
    }
  });
}

// "Pay an installment" (Saged, 2026-11-22): any amount toward the plan, one POST. More than is due covers the coming
// parts as they are; a payment that leaves one half paid is never re-split (Saged, 2026-11-28): the dialog says so
// before, and the plan then asks to be rescheduled.
const payDialog = document.getElementById("inst-pay-dialog");
if (card && payDialog && plan) {
  const form = payDialog.querySelector("form");
  const amountField = form.elements.namedItem("amount");
  const note = payDialog.querySelector("[data-inst-pay-note]");
  const error = payDialog.querySelector("[data-error]");
  const dueNow = plan.parts.filter((p) => p.due_on <= today).reduce((sum, p) => sum + p.amount - p.paid, 0);
  const next = plan.parts.find((p) => p.paid < p.amount);
  const submitter = new Submitter(payDialog, { label: t("inst_title") });  // money: never taken twice
  wireClose(payDialog);

  // Would this amount leave a coming part half paid? The same walk as the server (billing/installments.broken).
  function breaks(amount) {
    let left = plan.paid + amount;
    return plan.parts.some((p) => {
      const paid = Math.max(0, Math.min(p.amount, left));
      left -= paid;
      return p.due_on > today && paid > 0 && paid < p.amount;
    });
  }

  function explain() {
    const amount = parsePiastres(amountField.value) || 0;
    note.hidden = !(amount > 0 && amount <= plan.left && breaks(amount));
    if (!note.hidden) note.textContent = t("inst_breaks");
    error.textContent = amount > plan.left ? t("inst_over") : "";
  }

  card.addEventListener("click", (event) => {
    if (!event.target.closest("[data-inst-pay]")) return;
    if (submitter.holdsUnknown()) { openDialog(payDialog, event.target); return; }
    form.reset();
    submitter.reset();
    const suggested = dueNow > 0 ? dueNow : next ? next.amount - next.paid : 0;
    amountField.value = suggested ? amountInput(suggested) : "";
    explain();
    openDialog(payDialog, event.target);
  });
  form.addEventListener("input", explain);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const amount = parsePiastres(amountField.value);
    if (!submitter.holdsUnknown() && (!amount || amount <= 0 || amount > plan.left)) {
      error.textContent = amount > plan.left ? t("inst_over") : t("bad_amount"); amountField.focus(); return;
    }
    const method = (form.querySelector('[name="method"]:checked') || {}).value || "cash";
    const result = await submitter.run("POST", `/api/v1/patients/${card.dataset.patient}/installments/payments`, { amount, method });
    if (result && isOk(result)) {
      payDialog.close();
      toast(t("inst_paid", { amount: moneyText(amount) }));
      window.location.reload();
    }
  });
}
