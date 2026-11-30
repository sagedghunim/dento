// The patient file's «تعديل» (Saged, 2026-11-30): one button, the choices the member holds. The dialog's body is
// read when it opens (GET /patients/<id>/edit-choices). Every change needs its reason; the server checks it all
// again (the permission, the edit window, the reason) and logs it for the owner.
import { errorMessage, fetchText, isOk, save } from "./api.js";
import { openDialog, parseFragment, wireClose } from "./dialogs.js";
import { amountInput, parsePiastres } from "./numbers.js";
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
  async function run(button, method, url, payload) {
    if (button.disabled) return;
    button.disabled = true;
    say("");
    try {
      const result = await save(method, url, payload, { label: t("edit") });
      if (!isOk(result)) { say(errorMessage(result, result.settled ? t("failed") : t("unknown"))); return; }
      window.location.reload();  // the file shows the change and its «اتعدّل» mark
    } finally {
      button.disabled = false;
    }
  }

  body.addEventListener("click", (event) => {
    if (event.target.closest("[data-edit-patient]")) { dialog.close(); return; }  // patients.js opens its dialog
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
      const amount = parsePiastres(input.value);
      if (!amount) { say(t("bad_amount")); input.focus(); return; }
      const why = reason();
      if (!why) return;
      run(payButton, "PUT", `/api/v1/payments/${row.dataset.editPayment}/amount`,
          { amount, expected: Number(row.dataset.amount), reason: why });
      return;
    }
    const billButton = event.target.closest("[data-save-bill]");
    if (billButton) {
      const row = billButton.closest("[data-edit-bill]");
      const value = row.querySelector("select").value;
      const why = reason();
      if (!why) return;
      run(billButton, "PUT", `/api/v1/invoices/${row.dataset.editBill}/edit-discount`,
          { type_id: value ? Number(value) : null, expected_discount: Number(row.dataset.discount), reason: why });
    }
  });
}
