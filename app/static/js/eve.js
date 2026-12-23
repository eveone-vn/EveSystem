"use strict";

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-copy]");
  if (!button) return;
  const items = document.querySelectorAll(`#${button.dataset.copy} li`);
  try {
    await navigator.clipboard.writeText([...items].map((li) => li.textContent).join("\n"));
    button.textContent = "Đã sao chép";
  } catch {
    button.textContent = "Không sao chép được, bôi đen rồi chép tay";
  }
});

document.addEventListener("change", (event) => {
  if (event.target.matches("[data-autosubmit]")) event.target.form.requestSubmit();
});

// Đưa con trỏ tới ô đầu tiên bị sai để sửa được ngay.
const wrong = document.querySelector("[aria-invalid=true]");
if (wrong) wrong.focus();
