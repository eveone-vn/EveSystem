"use strict";

// Trang Kết nối Model AI: mở khung nhập, tìm model, kéo thẻ đổi thứ tự. Mọi thay đổi vẫn gửi bằng form.
{
  const home = () => document.getElementById("ket-noi");

  const press = (panel, isOpen) => {
    for (const button of home().querySelectorAll(`[data-show="${panel.id}"][data-tile]`)) {
      button.setAttribute("aria-pressed", String(isOpen));
    }
  };
  const close = (panel) => {
    panel.hidden = true;
    press(panel, false);
  };
  const show = (id) => {
    const panel = document.getElementById(id);
    if (!panel) return;
    const willOpen = panel.hidden;
    // Các ô nhà cung cấp dùng chung một khung bên dưới.
    if (panel.parentElement.matches("[data-choices]")) [...panel.parentElement.children].forEach(close);
    panel.hidden = !willOpen;
    press(panel, willOpen);
    if (willOpen) panel.querySelector("input:not([type=hidden]):not([type=radio]), .btn")?.focus();
  };

  document.addEventListener("click", (event) => {
    const button = event.target.closest("#ket-noi [data-show], #ket-noi [data-hide]");
    if (!button) return;
    if (button.matches("[data-hide]")) {
      const panel = button.closest("[data-panel]");
      if (panel) close(panel);
      return;
    }
    const menu = button.closest(".drop");
    if (menu) menu.open = false;
    show(button.dataset.show);
  });

  // Hai cách kết nối của Claude Code: chọn cách nào thì hiện khung của cách đó.
  document.addEventListener("change", (event) => {
    const chosen = event.target.closest("#ket-noi [data-only]");
    if (!chosen) return;
    const panel = document.getElementById(chosen.dataset.only);
    for (const other of panel.parentElement.children) other.hidden = other !== panel;
  });

  document.addEventListener("input", (event) => {
    const box = event.target.closest("#ket-noi [data-filter]");
    if (!box) return;
    const text = box.value.trim().toLowerCase();
    const list = box.closest(".models-pop");
    const rows = [...list.querySelectorAll("form button")];
    for (const row of rows) row.hidden = !row.textContent.toLowerCase().includes(text);
    const none = list.querySelector("[data-no-match]");
    if (none) none.hidden = rows.some((row) => !row.hidden);
  });
  document.addEventListener("keydown", (event) => {
    const list = event.target.closest("#ket-noi .models-pop");
    if (!list || !["ArrowDown", "ArrowUp"].includes(event.key)) return;
    const items = [...list.querySelectorAll("input[type=search], form button")].filter((item) => !item.hidden);
    const next = items[items.indexOf(document.activeElement) + (event.key === "ArrowDown" ? 1 : -1)];
    if (next) {
      event.preventDefault();
      next.focus();
    }
  });
  // toggle không nổi bọt nên phải nghe ở pha bắt.
  document.addEventListener(
    "toggle",
    (event) => {
      if (event.target.matches?.("#ket-noi [data-chip]") && event.target.open) event.target.querySelector("input").focus();
    },
    true,
  );

  let moving = null;
  const over = (card) => {
    for (const other of home().querySelectorAll(".is-over")) if (other !== card) other.classList.remove("is-over");
    if (card && card !== moving) card.classList.add("is-over");
  };
  document.addEventListener("dragstart", (event) => {
    if (!event.target.closest?.("#ket-noi .models-grip")) return;
    moving = event.target.closest(".models-card");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", moving.dataset.way);
    event.dataTransfer.setDragImage(moving, 20, 20);
    moving.classList.add("is-moving");
  });
  document.addEventListener("dragover", (event) => {
    const card = moving && event.target.closest?.("#ket-noi .models-card");
    if (!card) return;
    event.preventDefault();
    over(card);
  });
  document.addEventListener("drop", (event) => {
    const card = moving && event.target.closest?.("#ket-noi .models-card");
    if (!card || card === moving) return;
    event.preventDefault();
    const list = card.parentElement;
    const rows = [...list.children];
    list.insertBefore(moving, rows.indexOf(moving) < rows.indexOf(card) ? card.nextSibling : card);
    const form = home().querySelector("[data-order-form]");
    form.elements["thu-tu"].value = [...list.children].map((row) => row.dataset.way).join(",");
    form.requestSubmit();
  });
  document.addEventListener("dragend", () => {
    if (!moving) return;
    moving.classList.remove("is-moving");
    moving = null;
    over(null);
  });

  // Thay nội dung xong thì các khung gấp vẫn mở như trước.
  let kept = [];
  document.addEventListener("htmx:beforeSwap", (event) => {
    if (event.detail.target?.id === "ket-noi") kept = [...home().querySelectorAll("[data-keep][open]")].map((item) => item.id);
  });
  document.addEventListener("htmx:afterSettle", () => {
    for (const id of kept) document.getElementById(id)?.setAttribute("open", "");
    kept = [];
  });
}
