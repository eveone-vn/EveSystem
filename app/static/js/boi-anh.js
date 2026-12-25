"use strict";

// Bôi kín, cắt ảnh ngay trên trình duyệt. Chỉ ảnh đã vẽ lại được gắn vào biểu mẫu, ảnh gốc thì không.
(() => {
  const form = document.querySelector("[data-cover]");
  if (!form) return;
  const part = (name) => form.querySelector(`[data-cover-${name}]`);
  const canvas = part("canvas");
  const pen = canvas.getContext("2d");
  const status = part("status");
  const undo = part("undo");
  const send = part("send");
  const count = part("count");
  const modes = [...form.querySelectorAll("[data-cover-mode]")];
  // Các lần sửa, làm lại từ ảnh đầu mỗi khi thêm hoặc bỏ.
  let edits = [];
  let source = null;
  let mode = "boi";
  let start = null;
  let isDragging = false;
  let turn = 0;

  send.disabled = true;

  // Thiếu gì thì nhắc ngay tại trang. Gửi lên rồi mới báo thì mất ảnh đã bôi.
  const remind = (field, words) => {
    field.addEventListener("invalid", () => field.setCustomValidity(words));
    field.addEventListener("input", () => field.setCustomValidity(""));
  };
  remind(form.elements.text, "Nhập câu hỏi về ảnh");
  remind(form.elements.is_covered, "Đánh dấu ô này sau khi đã xem lại ảnh");

  const shade = (name) => getComputedStyle(canvas).getPropertyValue(`--${name}`).trim();
  const paint = (preview) => {
    let view = { x: 0, y: 0, w: source.width, h: source.height };
    edits.filter((edit) => edit.mode === "cat").forEach((edit) => (view = edit));
    canvas.width = view.w;
    canvas.height = view.h;
    pen.drawImage(source, -view.x, -view.y);
    pen.fillStyle = shade("neutral");
    edits
      .filter((edit) => edit.mode === "boi")
      .forEach((edit) => pen.fillRect(edit.x - view.x, edit.y - view.y, edit.w, edit.h));
    if (preview) {
      pen.lineWidth = Math.max(2, canvas.width / 400);
      pen.strokeStyle = shade("link");
      pen.setLineDash([pen.lineWidth * 3, pen.lineWidth * 2]);
      pen.strokeRect(preview.x - view.x, preview.y - view.y, preview.w, preview.h);
    }
    return view;
  };

  // Ảnh trong biểu mẫu luôn là đúng ảnh đang thấy. Chưa vẽ xong thì chưa cho gửi.
  const save = async () => {
    turn += 1;
    const mine = turn;
    send.disabled = true;
    const covered = edits.filter((edit) => edit.mode === "boi").length;
    count.hidden = false;
    count.textContent = covered ? `Đã bôi ${covered} chỗ` : "Chưa bôi chỗ nào";
    count.classList.toggle("chip-warning", !covered);
    undo.disabled = !edits.length;
    // Vết bôi đổi thì phải xem lại, đánh dấu lại.
    form.elements.is_covered.checked = false;
    paint();
    const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.88));
    if (mine !== turn || !blob) return;
    const ready = new DataTransfer();
    ready.items.add(new File([blob], "anh.jpg", { type: "image/jpeg" }));
    part("out").files = ready.files;
    send.disabled = false;
  };

  const choose = (name) => {
    mode = name;
    start = null;
    modes.forEach((item) => item.setAttribute("aria-pressed", String(item.dataset.coverMode === name)));
  };

  const open = async (file) => {
    part("out").files = new DataTransfer().files;
    send.disabled = true;
    status.textContent = "Đang mở ảnh…";
    try {
      const small = await createImageBitmap(await shrink(file));
      source = small;
    } catch {
      status.textContent = "Không đọc được ảnh này. Đổi sang ảnh JPEG hoặc PNG rồi chọn lại.";
      return;
    }
    edits = [];
    choose("boi");
    part("tools").hidden = false;
    status.textContent = "";
    await save();
  };

  part("pick").addEventListener("change", (event) => {
    const [file] = event.target.files;
    if (file) open(file);
    event.target.value = "";
  });
  document.addEventListener("paste", (event) => {
    const file = [...(event.clipboardData?.files || [])].find((item) => item.type.startsWith("image/"));
    if (!file) return;
    event.preventDefault();
    open(file);
  });

  modes.forEach((button) => button.addEventListener("click", () => choose(button.dataset.coverMode)));
  undo.addEventListener("click", () => {
    const last = edits.pop();
    status.textContent = last?.mode === "cat" ? "Đã bỏ lần cắt" : "Đã bỏ vết bôi vừa rồi";
    save();
  });

  // Toạ độ theo ảnh đầy đủ, không theo phần đang cắt.
  const spot = (event) => {
    const box = canvas.getBoundingClientRect();
    const crop = edits.filter((edit) => edit.mode === "cat").at(-1) || { x: 0, y: 0 };
    const inside = (value, most) => Math.min(Math.max(value, 0), most);
    return {
      x: crop.x + inside(((event.clientX - box.left) / box.width) * canvas.width, canvas.width),
      y: crop.y + inside(((event.clientY - box.top) / box.height) * canvas.height, canvas.height),
    };
  };
  const between = (a, b) => ({
    x: Math.floor(Math.min(a.x, b.x)),
    y: Math.floor(Math.min(a.y, b.y)),
    w: Math.ceil(Math.abs(a.x - b.x)) + 1,
    h: Math.ceil(Math.abs(a.y - b.y)) + 1,
  });
  const finish = (end) => {
    const area = between(start, end);
    start = null;
    const least = mode === "cat" ? 40 : 4;
    if (area.w < least || area.h < least) {
      status.textContent = "Vùng chọn nhỏ quá, làm lại.";
      paint();
      return;
    }
    edits.push({ mode, ...area });
    status.textContent = mode === "cat" ? "Đã cắt ảnh" : "Đã bôi kín";
    save();
  };

  canvas.addEventListener("pointerdown", (event) => {
    if (event.button) return;
    event.preventDefault();
    if (start) return finish(spot(event));
    start = spot(event);
    isDragging = true;
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (start) paint(between(start, spot(event)));
  });
  canvas.addEventListener("pointerup", (event) => {
    if (!start || !isDragging) return;
    isDragging = false;
    const end = spot(event);
    const moved = Math.hypot(end.x - start.x, end.y - start.y) > canvas.width / 100;
    if (moved) return finish(end);
    status.textContent = "Đã chọn một góc, bấm góc đối diện.";
  });
  canvas.addEventListener("pointercancel", () => {
    start = null;
    isDragging = false;
    if (source) paint();
  });
})();
