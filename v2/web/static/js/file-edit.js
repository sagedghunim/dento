// The patient file's «تعديل» (Saged, 2026-11-30): one button, the choices the member holds. The dialog's body is
// read when it opens (GET /patients/<id>/edit-choices). Every change needs its reason; the server checks it all
// again (the permission, the edit window, the reason) and logs it for the owner.
import { errorMessage, fetchText, isOk, save } from "./api.js";
import { openDialog, parseFragment, wireClose } from "./dialogs.js";
import { amountInput, moneyText, parsePiastres } from "./numbers.js";
import { toast } from "./shell.js";
import { t } from "./strings.js";

const dialog = document.getElementById("file-edit-dialog");
const opener = document.querySelector("[data-file-edit]");
if (dialog && opener) {
  const body = dialog.querySelector(".dialog-body");
  const patientId = opener.dataset.patient;
  wireClose(dialog);
  // Sent back from /visits/<id>/edit: too old or not finished (review F4). Said once, then the address is clean.
  const address = new URL(window.location.href);
  if (address.searchParams.get("edit") === "closed") {
    toast(t("edit_closed"));
    address.searchParams.delete("edit");
    history.replaceState(history.state, "", address.pathname + address.search + address.hash);
  }

  opener.addEventListener("click", async () => {
    body.replaceChildren(parseFragment(`<p class="muted">${t("loading")}</p>`));
    openDialog(dialog, opener);
    const result = await fetchText(`/patients/${patientId}/edit-choices`);
    // A session that ran out: the shell's sign-in, not a bare "failed" (review F6).
    if (result.status === 401) window.dispatchEvent(new CustomEvent("hamada:signed-out"));
    if (!result.text) { body.replaceChildren(parseFragment(`<p class="form-error">${t("failed")}</p>`)); return; }
    body.replaceChildren(parseFragment(result.text));
    // Each payment's box starts with what was recorded, ready to change (Saged, 2026-11-30: "يظهر رقم 300").
    body.querySelectorAll("[data-edit-payment]").forEach((row) => {
      row.querySelector("input").value = amountInput(Number(row.dataset.amount));
    });
    const first = body.querySelector("[data-edit-reason], button");
    if (first) first.focus();
  });

  // Back from «بيانات المريض»: the same choices, the reason already typed kept.
  window.addEventListener("hamada:back-to-edit", () => openDialog(dialog, opener));

  const say = (text) => { const box = body.querySelector("[data-edit-choice-error]"); if (box) box.textContent = text; };
  function reason() {
    const box = body.querySelector("[data-edit-reason]");
    const value = box ? box.value.trim() : "";
    if (!value) { say(t("edit_reason_needed")); if (box) box.focus(); }
    return value;
  }
  // Save keeps the dialog open and says «تم الحفظ» on that row (Saged, 2026-11-30: "ما يقومش قافل مني"); the
  // file is read again once the dialog closes, if anything was saved.
  // Going on to «بيانات المريض» closes this dialog without reading the file yet (review F1): the reload waits
  // for the real close, after «رجوع» brings these choices back.
  let changed = false;
  let handingOver = false;
  dialog.addEventListener("close", () => {
    if (handingOver) { handingOver = false; return; }
    if (changed) window.location.reload();
  });
  // The row's own line (an empty role=status in the template): «تم الحفظ ✓», or what went wrong, beside it.
  function mark(row, text, failed) {
    const box = row.querySelector("[data-edit-saved]");
    if (!box) { if (failed) say(text); return; }
    box.classList.toggle("form-error", Boolean(failed));
    box.textContent = text;
  }
  body.addEventListener("input", (event) => {  // a new change is not saved yet
    const row = event.target.closest("li");
    if (row) mark(row, "");
  });
  async function run(button, method, url, payload, done) {
    if (button.disabled) return;
    button.disabled = true;
    say("");
    const row = button.closest("li");
    mark(row, "");
    try {
      const result = await save(method, url, payload, { label: t("edit") });
      if (!isOk(result)) { mark(row, errorMessage(result, result.settled ? t("failed") : t("unknown")), true); return; }
      changed = true;
      done(result);
      mark(row, `${t("saved")} ✓`);
    } finally {
      button.disabled = false;
      button.focus();
    }
  }

  body.addEventListener("click", (event) => {
    if (event.target.closest("[data-edit-patient]")) { handingOver = true; dialog.close(); return; }  // patients.js opens its dialog
    const visit = event.target.closest("[data-edit-visit]");
    if (visit) {
      const why = reason();
      if (why) window.location.assign(`/visits/${visit.dataset.editVisit}/edit?reason=${encodeURIComponent(why)}`);
      return;
    }
    const payButton = event.target.closest("[data-save-payment]");
    if (payButton) {
      const row = payButton.closest("[data-edit-payment]");
      const input = row.querySelector("input");
      const amount = parsePiastres(input.value);  // 0 = «ما اتدفعتش» (Saged, 2026-11-30)
      if (amount === null) { mark(row, t("bad_amount"), true); input.focus(); return; }
      const why = reason();
      if (!why) return;
      run(payButton, "PUT", `/api/v1/payments/${row.dataset.editPayment}/amount`,
          { amount, expected: Number(row.dataset.amount), reason: why },
          () => {
            row.dataset.amount = String(amount);  // the next save starts from it
            const text = row.querySelector("[data-amount-text]");
            if (text) text.textContent = amount ? moneyText(amount) : row.closest("ul").dataset.notPaidText;
          });
      return;
    }
    const billButton = event.target.closest("[data-save-bill]");
    if (billButton) {
      const row = billButton.closest("[data-edit-bill]");
      const value = row.querySelector("select").value;
      const why = reason();
      if (!why) return;
      run(billButton, "PUT", `/api/v1/invoices/${row.dataset.editBill}/edit-discount`,
          { type_id: value ? Number(value) : null, expected_discount: Number(row.dataset.discount), reason: why },
          (result) => {
            const bill = result.data.invoice;
            row.dataset.discount = String(bill.discount);
            // The row says the new total and discount at once (Saged, 2026-12-01: it looked as if nothing applied).
            const text = row.querySelector("[data-bill-text]");
            if (!text) return;
            const words = row.closest("ul").dataset;
            const num = (piastres) => { const s = document.createElement("span"); s.className = "num"; s.textContent = moneyText(piastres); return s; };
            const parts = [`${words.billWord} `, num(bill.total)];
            if (bill.discount) {
              parts.push(` · ${words.discountWord} `, num(bill.discount));
              if (bill.discount_type && bill.discount_type.name) {
                const name = document.createElement("bdi");
                name.dir = "auto";
                name.textContent = bill.discount_type.name;
                parts.push(" (", name, ")");
              }
            }
            text.replaceChildren(...parts);
          });
    }
  });
}
