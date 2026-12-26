"use strict";

// Bảng ô kiểm quyền. Không có JavaScript thì vẫn lưu được, mức lấy theo ô cao nhất đang tích.
(() => {
  const table = document.querySelector("[data-rights]");
  const row = (item) => [...item.closest("tr").querySelectorAll("input[name]")];

  // Tích ô nào thì các ô bên trái tích theo, bỏ ô nào thì các ô bên phải bỏ theo.
  function set(boxes, level) {
    for (const box of boxes) if (!box.disabled) box.checked = Number(box.value) <= level;
  }

  function drawGroups() {
    for (const all of table.querySelectorAll("[data-all]")) {
      const boxes = [
        ...all.closest("tbody").querySelectorAll(`input[name][value="${all.dataset.all}"]`),
      ].filter((box) => !box.disabled);
      const on = boxes.filter((box) => box.checked).length;
      all.parentElement.hidden = !boxes.length;
      all.checked = boxes.length > 0 && on === boxes.length;
      all.indeterminate = on > 0 && on < boxes.length;
    }
  }

  if (table) {
    table.addEventListener("change", ({ target }) => {
      const isOn = target.checked;
      if (target.dataset.all) {
        const level = Number(target.dataset.all);
        for (const line of target.closest("tbody").querySelectorAll("tr[data-code]")) {
          const boxes = [...line.querySelectorAll("input[name]")];
          const now = boxes.filter((box) => box.checked).length;
          set(boxes, isOn ? Math.max(now, level) : Math.min(now, level - 1));
        }
      } else set(row(target), isOn ? Number(target.value) : Number(target.value) - 1);
      drawGroups();
    });
    table.addEventListener("click", ({ target }) => {
      const button = target.closest("[data-shut]");
      if (button) button.ariaExpanded = String(button.ariaExpanded !== "true");
    });
    const tasks = document.querySelector("[data-tasks]");
    tasks.hidden = false;
    tasks.addEventListener("click", ({ target }) => {
      const button = target.closest("[data-task]");
      if (!button) return;
      for (const code of button.dataset.task.split(" ")) {
        const boxes = [...table.querySelectorAll(`tr[data-code="${code}"] input[name]`)];
        set(boxes, Math.max(boxes.filter((box) => box.checked).length, 2));
      }
      drawGroups();
      button.dispatchEvent(new Event("change", { bubbles: true }));
    });
    const fold = document.querySelector("[data-shut-all]");
    fold.hidden = false;
    fold.addEventListener("click", () => {
      const heads = [...table.querySelectorAll("[data-shut]")];
      const isOpen = heads.some((head) => head.ariaExpanded === "true");
      for (const head of heads) head.ariaExpanded = String(!isOpen);
      fold.querySelector("span").textContent = isOpen ? "Mở hết các nhóm" : "Gọn các nhóm";
    });
    drawGroups();
  }

  // Nhắc còn thay đổi chưa lưu, rời trang thì trình duyệt hỏi lại.
  let isLeaving = false;
  for (const form of document.querySelectorAll("form[data-guard]"))
    form.addEventListener("change", () => {
      form.classList.add("is-dirty");
      const note = form.querySelector("[data-dirty]");
      if (note) note.hidden = false;
    });
  addEventListener("submit", () => (isLeaving = true));
  addEventListener("beforeunload", (event) => {
    if (!isLeaving && document.querySelector("form.is-dirty")) event.preventDefault();
  });

  // Tên đăng nhập tự điền theo họ tên: Nguyễn Văn An thành an.nguyen. Đã tự gõ thì thôi.
  const make = document.querySelector("[data-login-hint]");
  if (make) {
    const { username } = make.elements;
    let isOwn = username.value !== "";
    username.addEventListener("input", () => (isOwn = username.value !== ""));
    make.elements.name.addEventListener("input", () => {
      if (isOwn) return;
      const words = make.elements.name.value
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .replace(/đ/gi, "d")
        .toLowerCase()
        .replace(/[^a-z ]/g, "")
        .trim()
        .split(/\s+/);
      username.value = words.length > 1 ? `${words.at(-1)}.${words[0]}` : words[0];
    });
  }
})();
