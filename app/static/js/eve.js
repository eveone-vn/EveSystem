"use strict";

// Thao tác khó lấy lại: hỏi lại một lần, nút Giữ lại được chọn sẵn để lỡ bấm Enter không mất gì.
{
  const box = document.getElementById("hoi-lai");
  let button = null;
  let agreed = false;
  document.addEventListener(
    "submit",
    (event) => {
      const asked = event.submitter;
      if (!box || agreed || !asked?.dataset.ask) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      button = asked;
      box.querySelector("h2").textContent = asked.dataset.ask;
      box.querySelector("p").textContent = asked.dataset.askText;
      box.querySelector("[data-ask-go]").textContent = asked.dataset.askYes;
      box.showModal();
    },
    true,
  );
  box?.addEventListener("click", (event) => {
    if (event.target.closest("[data-ask-go]")) {
      box.close();
      agreed = true;
      button.form.requestSubmit(button);
      agreed = false;
    } else if (event.target === box || event.target.closest("[data-ask-no]")) box.close();
  });
}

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

const root = document.documentElement;
const YEAR = 365 * 24 * 3600;
const remember = (name, value) => {
  document.cookie = `${name}=${value}; path=/; max-age=${value ? YEAR : 0}; secure; samesite=lax`;
};

// Dòng nhắc menu mới: đóng một lần là không hiện lại trên máy này.
document.querySelector("[data-told-close]")?.addEventListener("click", (event) => {
  remember("eve_nhac", "016");
  event.target.closest("[data-told]").remove();
});

// Giờ máy chủ. Đồng hồ hoặc múi giờ của máy đang xem sai cũng không ảnh hưởng.
const visit = performance.getEntriesByType("navigation")[0];
const ahead = Number(root.dataset.luc) - (performance.timeOrigin + (visit?.responseStart || performance.now()));
// Giờ Việt Nam luôn là UTC+7, không có giờ mùa hè.
const vietnamNow = () => new Date(Date.now() + ahead + 7 * 60 * 60 * 1000);

// Menu. Máy chủ đọc hai cookie này nên mở trang mới không bị giật.
const menu = document.querySelector(".menu");
if (menu) {
  const fold = menu.querySelector("[data-menu-fold]");
  const rows = [...menu.querySelectorAll(".menu-group")];
  const isSmall = () => root.dataset.menu === "gon";
  const fly = (row) => {
    for (const other of rows) {
      other.toggleAttribute("data-fly", other === row);
      if (isSmall()) other.firstElementChild.setAttribute("aria-expanded", String(other === row));
    }
  };
  const sync = () => {
    const name = isSmall() ? "Mở rộng menu" : "Thu nhỏ menu";
    fold.querySelector("span").textContent = name;
    fold.title = `${name} (Ctrl + B)`;
    for (const row of rows) {
      const open = !isSmall() && "open" in row.dataset;
      row.firstElementChild.setAttribute("aria-expanded", String(open));
    }
  };
  const turn = () => {
    fly(null);
    if (isSmall()) delete root.dataset.menu;
    else root.dataset.menu = "gon";
    remember("eve_menu", isSmall() ? "gon" : "");
    sync();
  };
  fold.addEventListener("click", turn);
  menu.addEventListener("click", (event) => {
    const row = event.target.closest(".menu-head")?.parentElement;
    if (!row) return;
    if (isSmall()) {
      fly("fly" in row.dataset ? null : row);
      return;
    }
    row.toggleAttribute("data-open");
    sync();
    const open = rows.filter((item) => "open" in item.dataset).map((item) => item.dataset.group);
    remember("eve_nhom", open.join(".") || "khong");
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && isSmall()) {
      const row = rows.find((item) => "fly" in item.dataset);
      fly(null);
      row?.firstElementChild.focus();
    }
    // Đang gõ trong ô nhập thì Ctrl + B là của ô đó.
    const typing = event.target.closest?.("input, textarea, select, [contenteditable]");
    const wanted = (event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey;
    if (wanted && event.key.toLowerCase() === "b" && !typing) {
      event.preventDefault();
      turn();
    }
  });
  const leave = (event) => {
    if (isSmall() && !menu.contains(event.target)) fly(null);
  };
  document.addEventListener("click", leave);
  document.addEventListener("focusin", leave);
  sync();
}

// Tìm nhanh: gõ tới đâu hiện tới đó, Ctrl + K ở trang nào cũng mở được. Không có JavaScript thì ô tìm vẫn gửi như thường.
const find = document.querySelector("[data-find]");
if (find) {
  const input = find.elements.tim;
  const list = find.querySelector(".find-list");
  let wait = 0;
  let last = null;
  let request = null;
  const options = () => [...list.querySelectorAll("[role=option]")];
  const pick = (option) => {
    for (const other of options()) other.setAttribute("aria-selected", String(other === option));
    if (option) {
      input.setAttribute("aria-activedescendant", option.id);
      option.scrollIntoView({ block: "nearest" });
    } else input.removeAttribute("aria-activedescendant");
  };
  const show = (isOpen) => {
    list.hidden = !isOpen;
    input.setAttribute("aria-expanded", String(isOpen));
    if (!isOpen) pick(null);
  };
  const load = async () => {
    const text = input.value.trim();
    if (text === last) {
      show(true);
      return;
    }
    request?.abort();
    request = new AbortController();
    try {
      const answer = await fetch(`${find.dataset.find}?tim=${encodeURIComponent(text)}`, { signal: request.signal });
      // Hết phiên thì máy chủ chuyển sang trang đăng nhập, không đổ trang đó vào đây.
      if (!answer.ok || answer.redirected) throw new Error("find");
      list.innerHTML = await answer.text();
      last = text;
      options().forEach((option, index) => {
        option.id = `tim-nhanh-${index}`;
      });
      if (document.activeElement !== input) return;
      show(true);
      if (text) pick(options()[0]);
    } catch (error) {
      if (error.name !== "AbortError") show(false);
    }
  };
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-controls", list.id);
  input.setAttribute("aria-autocomplete", "list");
  show(false);
  input.addEventListener("input", () => {
    clearTimeout(wait);
    // Bấm Enter ngay thì không mở nhầm kết quả của chữ vừa gõ trước đó.
    pick(null);
    wait = setTimeout(load, 150);
  });
  input.addEventListener("click", load);
  input.addEventListener("keydown", (event) => {
    if (event.isComposing) return;
    const rows = list.hidden ? [] : options();
    const now = rows.findIndex((row) => row.getAttribute("aria-selected") === "true");
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (list.hidden) load();
      else if (rows.length) pick(rows[(now + (event.key === "ArrowDown" ? 1 : now < 0 ? 0 : -1) + rows.length) % rows.length]);
    } else if (event.key === "Enter" && now >= 0) {
      event.preventDefault();
      rows[now].click();
    } else if (event.key === "Escape" && !list.hidden) {
      event.preventDefault();
      event.stopPropagation();
      show(false);
    }
  });
  find.addEventListener("focusout", (event) => {
    if (!find.contains(event.relatedTarget)) show(false);
  });
  // Bấm vào dòng kết quả không được làm ô tìm mất con trỏ, nếu không danh sách đóng trước khi kịp mở.
  list.addEventListener("mousedown", (event) => event.preventDefault());
  document.addEventListener("keydown", (event) => {
    if (event.key.toLowerCase() !== "k" || !(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
    if (document.querySelector("dialog[open]")) return;
    event.preventDefault();
    input.focus();
    input.select();
    load();
  });
}

// Bấm ra ngoài hoặc Escape thì đóng danh sách thao tác thêm.
const closeDrops = (except) => {
  for (const drop of document.querySelectorAll(".drop[open]")) if (drop !== except) drop.open = false;
};
document.addEventListener("click", (event) => closeDrops(event.target.closest(".drop")));
document.addEventListener("keydown", (event) => {
  const drop = event.key === "Escape" && document.querySelector(".drop[open]");
  if (!drop) return;
  drop.open = false;
  drop.querySelector("summary").focus();
});

// Mở từ cảnh báo: địa chỉ có #loi=..., tô dòng đang lỗi rồi cuộn tới. Phần tải sau thì tô khi nó hiện.
{
  let wanted = "";
  let isFound = false;
  const mark = () => {
    if (!wanted) return;
    const spots = [...document.querySelectorAll("[data-spot]")];
    // Không thấy đúng dòng thì tô cả khối, ví dụ ổ đĩa vừa được tháo.
    const exact = spots.find((item) => item.dataset.spot === wanted);
    const spot = exact || spots.find((item) => item.dataset.spot === wanted.split("|")[0]);
    if (!spot) return;
    for (const item of document.querySelectorAll(".is-spot")) item.classList.remove("is-spot");
    spot.classList.add("is-spot");
    spot.closest("details")?.setAttribute("open", "");
    if (isFound) return;
    isFound = Boolean(exact);
    spot.scrollIntoView({ block: "center" });
  };
  const read = () => {
    try {
      wanted = decodeURIComponent(location.hash).match(/^#loi=(.+)$/)?.[1] || "";
    } catch {
      wanted = "";
    }
    isFound = false;
    mark();
  };
  addEventListener("hashchange", read);
  document.addEventListener("eve:part", mark);
  read();
}

// Bảng chọn nhanh giao diện: đổi ngay trên trang đang mở, không tải lại.
const drawAgain = () => document.dispatchEvent(new CustomEvent("eve:look"));
const systemDark = matchMedia("(prefers-color-scheme: dark)");
const setTone = () => {
  if ("may" in root.dataset) {
    const tone = systemDark.matches ? "toi" : "sang";
    // Máy chủ đọc cookie này nên trang sau hiện đúng nền ngay từ đầu.
    if (!document.cookie.includes(`eve_may=${tone}`)) remember("eve_may", tone);
    if (root.dataset.nen === tone) return;
    root.dataset.nen = tone;
    drawAgain();
    return;
  }
  if (!root.dataset.gio) return;
  const [light, dark] = root.dataset.gio.split("-");
  const now = vietnamNow().toISOString().slice(11, 16);
  const isLight = light < dark ? light <= now && now < dark : !(dark <= now && now < light);
  const tone = isLight ? "sang" : "toi";
  if (root.dataset.nen === tone) return;
  root.dataset.nen = tone;
  drawAgain();
};
// Nền tự động: trang mở cả ngày vẫn đổi khi tới giờ.
setInterval(setTone, 20 * 1000);
document.addEventListener("visibilitychange", setTone);
systemDark.addEventListener("change", setTone);
setTone();

// Menu tài khoản cùng trang Hiển thị: bấm là lưu, đổi ngay trên trang đang mở.
const looks = [...document.querySelectorAll("[data-look]")];
const sayLook = (text, isBad) => {
  for (const note of document.querySelectorAll("[data-look-note]")) {
    note.textContent = text;
    note.toggleAttribute("data-bad", isBad);
  }
};
const showLook = (name, value) => {
  if (name === "palette") root.dataset.mau = value;
  if (name === "rows") root.dataset.hang = value;
  if (name === "size") root.dataset.chu = value;
  if (name === "pham_vi") {
    const scope = value === "rieng" ? "Máy này" : "Mọi máy";
    document.querySelectorAll("[data-look-scope]").forEach((item) => (item.textContent = scope));
  }
  if (name === "background") {
    delete root.dataset.gio;
    delete root.dataset.may;
    if (value === "may") root.dataset.may = "";
    else if (value !== "gio") root.dataset.nen = value;
  }
  for (const form of looks) {
    for (const button of form.querySelectorAll(`button[name=${name}]`)) {
      button.setAttribute("aria-pressed", String(button.value === value));
    }
  }
};
const saveLook = async (form, sent) => {
  const body = new FormData();
  body.set("csrfmiddlewaretoken", form.elements.csrfmiddlewaretoken.value);
  body.set("nhanh", "1");
  for (const [name, value] of Object.entries(sent)) body.set(name, value);
  const answer = await fetch(form.action, { method: "POST", body, redirect: "error" }).catch(() => null);
  if (!answer?.ok) {
    const why = answer?.status === 400 ? await answer.text() : "Chưa lưu được. Tải lại trang rồi thử lại";
    sayLook(`${why}.`, true);
    return;
  }
  for (const [name, value] of Object.entries(sent)) showLook(name, value);
  const hours = answer.headers.get("X-Eve-Gio");
  if (hours) root.dataset.gio = hours;
  setTone();
  sayLook("Đã lưu.", false);
  drawAgain();
};
for (const form of looks) {
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (event.submitter?.name) saveLook(form, { [event.submitter.name]: event.submitter.value });
  });
  form.addEventListener("change", () => {
    const { light_from: light, dark_from: dark } = form.elements;
    if (light?.value && dark?.value) saveLook(form, { light_from: light.value, dark_from: dark.value });
  });
}

// Màn hình thấp: mục đang mở phải nằm trong phần nhìn thấy của menu.
document.querySelector(".menu-list [aria-current]")?.scrollIntoView({ block: "nearest" });
document.querySelector(".set-nav [aria-current]")?.scrollIntoView({ block: "nearest", inline: "center" });

const clock = document.querySelector("[data-clock]");
if (clock) {
  const weekdays = ["Chủ nhật", "Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7"];
  const show = (name, text) => {
    const part = clock.querySelector(`[data-part=${name}]`);
    if (part.textContent !== text) part.textContent = text;
  };
  const tick = () => {
    const now = vietnamNow();
    const [day, time] = now.toISOString().split("T");
    show("gio", time.slice(0, 5));
    show("giay", time.slice(5, 8));
    show("ngay", `${weekdays[now.getUTCDay()]}, ${day.split("-").reverse().join("/")}`);
    setTimeout(tick, 1000 - now.getUTCMilliseconds());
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
  pen.fillStyle = "white";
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
  // Form gửi qua htmx thì nút vừa bấm mới là chỗ ghi chữ.
  const { elt: sender, requestConfig } = event.detail;
  const elt = sender.dataset.busy ? sender : requestConfig.triggeringEvent?.submitter;
  if (!elt?.dataset.busy) return;
  const label = elt.querySelector("span");
  const before = label.textContent;
  label.textContent = elt.dataset.busy;
  sender.addEventListener("htmx:afterRequest", () => (label.textContent = before), { once: true });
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
