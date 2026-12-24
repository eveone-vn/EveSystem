"use strict";

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-copy]");
  if (!button) return;
  const source = document.getElementById(button.dataset.copy);
  const items = source.querySelectorAll("li");
  const lines = items.length ? [...items] : [source];
  try {
    await navigator.clipboard.writeText(lines.map((line) => line.textContent.trim()).join("\n"));
    button.textContent = "Đã sao chép";
  } catch {
    button.textContent = "Không sao chép được, bôi đen rồi chép tay";
  }
});

document.addEventListener("change", (event) => {
  if (event.target.matches("[data-autosubmit]")) event.target.form.requestSubmit();
});

// Điện thoại: mở, gấp bộ lọc.
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-fold]");
  if (!button) return;
  const open = button.form.toggleAttribute("data-open");
  button.setAttribute("aria-expanded", String(open));
});

// Thu gọn menu: nhớ theo trình duyệt. Máy chủ đọc cookie này nên mở trang mới không bị giật.
const fold = document.querySelector("[data-menu-fold]");
if (fold) {
  const root = document.documentElement;
  const name = (item) => (item.querySelector(":scope > span:not(.avatar)") || item).textContent.trim();
  const sync = () => {
    const small = root.dataset.menu === "gon";
    fold.querySelector("span").textContent = small ? "Mở rộng menu" : "Thu gọn menu";
    for (const item of document.querySelectorAll(".menu a, .menu button")) {
      if (small || item === fold) item.title = name(item);
      else item.removeAttribute("title");
    }
  };
  fold.addEventListener("click", () => {
    const small = root.dataset.menu !== "gon";
    if (small) root.dataset.menu = "gon";
    else delete root.dataset.menu;
    document.cookie = `eve_menu=${small ? "gon" : ""}; path=/; max-age=${small ? 31536000 : 0}; secure; samesite=lax`;
    sync();
  });
  sync();
}

// Màn hình thấp: mục đang mở phải nằm trong phần nhìn thấy của menu.
document.querySelector(".menu-list [aria-current]")?.scrollIntoView({ block: "nearest" });

// Đồng hồ giờ Việt Nam: lấy giờ máy chủ làm chuẩn, đồng hồ hoặc múi giờ của máy đang xem sai cũng không ảnh hưởng.
const clock = document.querySelector("[data-clock]");
if (clock) {
  const visit = performance.getEntriesByType("navigation")[0];
  const arrived = performance.timeOrigin + (visit?.responseStart || performance.now());
  const ahead = Number(clock.dataset.clock) - arrived;
  // Giờ Việt Nam luôn là UTC+7, không có giờ mùa hè.
  const zone = 7 * 60 * 60 * 1000;
  const weekdays = ["Chủ nhật", "Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7"];
  const show = (name, text) => {
    const part = clock.querySelector(`[data-part=${name}]`);
    if (part.textContent !== text) part.textContent = text;
  };
  const tick = () => {
    const now = Date.now() + ahead;
    const local = new Date(now + zone);
    const [day, time] = local.toISOString().split("T");
    show("gio", time.slice(0, 5));
    show("giay", time.slice(5, 8));
    show("ngay", `${weekdays[local.getUTCDay()]}, ${day.split("-").reverse().join("/")}`);
    setTimeout(tick, 1000 - (now % 1000));
  };
  tick();
}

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
  const box = button.closest("[data-steps]");
  const list = box.querySelector(".step-rows");
  const unit = box.dataset.steps;
  const field = (item) => item.querySelector("textarea, input, select");
  const row = button.closest(".step-row");
  const place = (item) => [...list.children].indexOf(item) + 1;
  let focus = button;
  let said = "";
  if (button.dataset.step === "them") {
    if (list.children.length >= Number(list.dataset.max)) {
      said = `Đã đủ ${list.dataset.max} ${unit}`;
    } else {
      list.append(box.querySelector("template").content.cloneNode(true));
      focus = field(list.lastElementChild);
      said = `Đã thêm ${unit} ${list.children.length}`;
    }
  } else if (button.dataset.step === "xoa") {
    const near = row.nextElementSibling || row.previousElementSibling;
    said = `Đã xoá ${unit} ${place(row)}`;
    if (near || "canEmpty" in box.dataset) {
      focus = near ? field(near) : box.querySelector("[data-step=them]");
      row.remove();
    } else {
      row.querySelectorAll("textarea, input").forEach((item) => { item.value = ""; });
      focus = field(row);
    }
  } else {
    const up = button.dataset.step === "len";
    const other = up ? row.previousElementSibling : row.nextElementSibling;
    if (other && up) other.before(row);
    if (other && !up) other.after(row);
    said = `Đã chuyển ${unit} tới vị trí ${place(row)}`;
  }
  box.querySelector("[role=status]").textContent = said;
  focus.focus();
});

// Lỗi khi gửi: giữ nguyên nội dung đã nhập, báo lý do.
const NO_CONNECTION = "Chưa lưu được vì mất kết nối tới EveSystem. Nội dung vẫn còn trên trang, thử gửi lại sau.";
function showSendError(text) {
  const box = document.getElementById("loi-gui");
  box.textContent = text;
  box.hidden = false;
  box.scrollIntoView({ block: "center" });
}

// Hỏi máy chủ phiên còn không trước khi gửi, hết phiên thì giữ lại nội dung đang gõ.
// Vừa mở trang hoặc vừa hỏi xong trong 5 giây thì khỏi hỏi.
const ASK_AFTER = 5 * 1000;
let lastContact = Date.now();
function showSignedOut() {
  lastContact = 0;
  showSendError("");
  const link = document.createElement("a");
  link.href = "/dang-nhap";
  link.target = "_blank";
  link.textContent = "Đăng nhập ở tab mới";
  // Gói vào một khối để câu chữ xuống dòng tự nhiên, không bị tách thành cột.
  const line = document.createElement("span");
  line.append(
    "Chưa lưu được vì phiên đăng nhập đã hết. Nội dung vẫn còn trên trang này. ",
    link,
    " rồi quay lại đây bấm lưu lần nữa.",
  );
  document.getElementById("loi-gui").append(line);
}
document.addEventListener(
  "submit",
  async (event) => {
    const form = event.target;
    const { submitter } = event;
    if (form.method !== "post" || !document.getElementById("loi-gui")) return;
    const stop = () => {
      event.preventDefault();
      event.stopImmediatePropagation();
    };
    for (const input of form.querySelectorAll("[data-max-mb]")) {
      const limit = Number(input.dataset.maxMb);
      if (![...input.files].some((file) => file.size > limit * 1024 * 1024)) continue;
      stop();
      showSendError(`File lớn hơn ${limit} MB. Chia thành nhiều file nhỏ rồi chọn lại.`);
      return;
    }
    document.getElementById("loi-gui").hidden = true;
    if (Date.now() - lastContact < ASK_AFTER || form.matches("[data-sign-out]")) return;
    stop();
    if (form.dataset.asking) return;
    form.dataset.asking = "1";
    try {
      const answer = await fetch("/phien", { redirect: "manual" });
      if (!answer.ok) return showSignedOut();
      const { csrf } = await answer.json();
      document.querySelectorAll("[name=csrfmiddlewaretoken]").forEach((item) => (item.value = csrf));
      lastContact = Date.now();
    } catch {
      return showSendError(NO_CONNECTION);
    } finally {
      delete form.dataset.asking;
    }
    form.requestSubmit(submitter);
  },
  true,
);
document.addEventListener("htmx:beforeRequest", () => {
  document.getElementById("loi-gui").hidden = true;
});
document.addEventListener("htmx:beforeSwap", (event) => {
  if (!event.detail.xhr.responseURL.includes("/dang-nhap")) return;
  event.detail.shouldSwap = false;
  showSignedOut();
});
document.addEventListener("htmx:sendError", () => {
  showSendError(NO_CONNECTION);
});
document.addEventListener("htmx:responseError", (event) => {
  if (event.detail.xhr.status === 403) return showSignedOut();
  const reasons = { 413: "Chưa lưu được vì ảnh quá nặng. Bớt ảnh rồi gửi lại." };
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

// Mật khẩu vừa xem: đếm ngược rồi xoá khỏi trang. Chuyển tab đi rồi quay lại vẫn tính đúng giờ.
const secret = document.querySelector("[data-hide-after]");
if (secret) {
  const until = Date.now() + Number(secret.dataset.hideAfter) * 1000;
  const leave = () => {
    secret.remove();
    location.replace(secret.dataset.hideTo);
  };
  const timer = setInterval(() => {
    const left = Math.ceil((until - Date.now()) / 1000);
    if (left > 0) return (secret.querySelector("[data-left]").textContent = left);
    clearInterval(timer);
    leave();
  }, 250);
  // Bấm nút quay lại của trình duyệt thì không hiện lại mật khẩu từ bộ nhớ đệm.
  addEventListener("pagehide", () => secret.remove());
}

// Nút chạy lâu: đổi chữ trong lúc chờ kết quả.
document.addEventListener("htmx:beforeRequest", (event) => {
  const { elt } = event.detail;
  if (!elt.dataset.busy) return;
  const label = elt.querySelector("span");
  const before = label.textContent;
  label.textContent = elt.dataset.busy;
  elt.addEventListener("htmx:afterRequest", () => (label.textContent = before), { once: true });
});

// Đổi sang loại thiết bị không có agent thì chuyển sang SNMPv3, không để lựa chọn bị ẩn.
document.addEventListener("change", (event) => {
  const form = event.target.closest(".monitor-form");
  if (!form || event.target.name !== "profile") return;
  const picked = form.querySelector("[name=method]:checked");
  if (picked && !picked.closest("label").checkVisibility()) {
    form.querySelector("[name=method][value=snmp3]").checked = true;
  }
});

// Trò chuyện: Ctrl + Enter để gửi.
document.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey)) return;
  event.target.closest(".composer")?.requestSubmit();
});
