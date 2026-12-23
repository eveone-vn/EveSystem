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
const focusWrong = () => document.querySelector("[aria-invalid=true]")?.focus();
focusWrong();
document.addEventListener("htmx:afterSettle", focusWrong);

// Sửa ô nào thì bỏ dấu lỗi của ô đó, máy chủ vẫn kiểm tra lại khi lưu.
document.addEventListener("input", (event) => {
  const box = event.target.closest(".field, .choices");
  if (!box?.querySelector("[aria-invalid=true]")) return;
  box.querySelectorAll("[aria-invalid]").forEach((item) => item.removeAttribute("aria-invalid"));
  box.querySelectorAll(".field-error").forEach((item) => item.remove());
});

// Soạn quy trình: thêm, xoá, đổi thứ tự bước bằng nút bấm.
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-step]");
  if (!button) return;
  const list = document.getElementById("buoc-soan");
  const row = button.closest(".step-row");
  const place = (item) => [...list.children].indexOf(item) + 1;
  let focus = button;
  let said = "";
  if (button.dataset.step === "them") {
    if (list.children.length >= Number(list.dataset.max)) {
      said = `Đã đủ ${list.dataset.max} bước`;
    } else {
      list.append(document.getElementById("buoc-mau").content.cloneNode(true));
      focus = list.lastElementChild.querySelector("textarea");
      said = `Đã thêm bước ${list.children.length}`;
    }
  } else if (button.dataset.step === "xoa") {
    const near = row.nextElementSibling || row.previousElementSibling;
    said = `Đã xoá bước ${place(row)}`;
    if (near) focus = near.querySelector("textarea");
    if (near) row.remove();
    else row.querySelector("textarea").value = "";
  } else {
    const up = button.dataset.step === "len";
    const other = up ? row.previousElementSibling : row.nextElementSibling;
    if (other && up) other.before(row);
    if (other && !up) other.after(row);
    said = `Bước này đang ở vị trí ${place(row)}`;
  }
  document.getElementById("buoc-bao").textContent = said;
  focus.focus();
});

// Lỗi khi gửi bằng HTMX: giữ nguyên nội dung đã nhập, báo lý do.
function showSendError(text) {
  const box = document.getElementById("loi-gui");
  box.textContent = text;
  box.hidden = false;
  box.scrollIntoView({ block: "center" });
}
document.addEventListener("htmx:beforeRequest", () => {
  document.getElementById("loi-gui").hidden = true;
});
const SIGNED_OUT = "Chưa lưu được vì phiên đăng nhập đã hết. Chép lại nội dung vừa nhập, tải lại trang rồi đăng nhập.";
document.addEventListener("htmx:beforeSwap", (event) => {
  if (!event.detail.xhr.responseURL.includes("/dang-nhap")) return;
  event.detail.shouldSwap = false;
  showSendError(SIGNED_OUT);
});
document.addEventListener("htmx:sendError", () => {
  showSendError("Chưa lưu được vì mất kết nối tới EveSystem. Nội dung vẫn còn trên trang, thử gửi lại sau.");
});
document.addEventListener("htmx:responseError", (event) => {
  const reasons = { 403: SIGNED_OUT, 413: "Chưa lưu được vì ảnh quá nặng. Bớt ảnh rồi gửi lại." };
  showSendError(
    reasons[event.detail.xhr.status] ||
      "Chưa lưu được vì máy chủ báo lỗi. Nội dung vẫn còn trên trang, thử gửi lại sau.",
  );
});

// Ảnh: vẽ lại lên khung mới rồi lấy JPEG, nhờ vậy vị trí GPS không rời khỏi máy.
const MAX_SIDE = 1920;

async function shrink(file) {
  const picture = await createImageBitmap(file, { imageOrientation: "from-image" });
  const scale = Math.min(1, MAX_SIDE / Math.max(picture.width, picture.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(picture.width * scale));
  canvas.height = Math.max(1, Math.round(picture.height * scale));
  const pen = canvas.getContext("2d");
  pen.fillStyle = "#fff";
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.imageSmoothingQuality = "high";
  pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();
  const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.82));
  if (!blob) throw new Error("toBlob");
  return new File([blob], "anh.jpg", { type: "image/jpeg" });
}

document.addEventListener("change", async (event) => {
  const input = event.target;
  if (!input.matches("[data-shrink]")) return;
  const box = input.closest("[data-photo-input]");
  const status = box.querySelector("[data-photo-status]");
  const preview = box.querySelector("[data-photo-preview]");
  const chosen = [...input.files];
  const ready = new DataTransfer();
  // Bỏ ảnh gốc khỏi biểu mẫu ngay, tránh gửi nhầm ảnh còn GPS khi đang xử lý.
  input.files = ready.files;
  preview.querySelectorAll("img").forEach((img) => URL.revokeObjectURL(img.src));
  preview.replaceChildren();
  if (!chosen.length) return;
  const max = Number(input.dataset.max);
  if (chosen.length > max) {
    status.textContent = `Đã chọn ${chosen.length} ảnh, mỗi lần tối đa ${max} ảnh. Chọn lại.`;
    return;
  }
  const buttons = input.form.querySelectorAll("button[type=submit]");
  buttons.forEach((button) => (button.disabled = true));
  status.textContent = "Đang thu nhỏ ảnh…";
  const failed = [];
  for (const file of chosen) {
    try {
      const small = await shrink(file);
      ready.items.add(small);
      const img = new Image();
      img.src = URL.createObjectURL(small);
      img.alt = file.name;
      preview.append(img);
    } catch {
      failed.push(file.name);
    }
  }
  input.files = ready.files;
  buttons.forEach((button) => (button.disabled = false));
  status.textContent =
    (ready.files.length ? `Sẵn sàng gửi ${ready.files.length} ảnh, đã xoá vị trí GPS.` : "") +
    (failed.length ? ` Không đọc được: ${failed.join(", ")}. Đổi sang ảnh JPEG hoặc PNG rồi chọn lại.` : "");
  if ("send" in input.dataset && ready.files.length) input.form.requestSubmit();
});
