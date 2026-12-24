"use strict";

// Phần chung của trang phiên SSH, Remote Desktop: vé, hỏi khoá, hỏi mật khẩu, đồng hồ, kết thúc.
// Nói chuyện với container cong qua WebSocket, xem app/connect/live.py.
// extra: các lệnh máy chủ gửi riêng cho một loại phiên. mayStop: trả về false là khoan ngắt, hỏi lại đã.
function openSession({ hello = () => ({}), ready, bytes, over, focus = () => {}, extra = {}, mayStop = () => true }) {
  const page = document.querySelector("[data-live]");
  const $ = (name) => page.querySelector(`[data-live-${name}]`);
  const base = page.dataset.live;
  const token = page.querySelector("[name=csrfmiddlewaretoken]").value;
  let socket;
  let live = false;
  let ended = false;
  let started = 0;
  let typed = 0;

  const state = (text, kind) => {
    $("state").textContent = text;
    $("state").className = `chip${kind ? ` chip-${kind}` : ""}`;
  };
  const show = (name) => {
    for (const part of ["key", "password", "end"]) $(part).hidden = part !== name;
    $("ask").hidden = !name;
  };
  const send = (data) => {
    if (socket?.readyState === WebSocket.OPEN) socket.send(data instanceof Uint8Array ? data : JSON.stringify(data));
  };
  const post = (name) =>
    fetch(`${base}/${name}`, { method: "POST", headers: { "X-CSRFToken": token }, redirect: "error" });

  const end = (text) => {
    if (ended) return;
    ended = true;
    live = false;
    $("rec").hidden = true;
    for (const button of page.querySelectorAll("[data-live-needs], .live-top [data-live-stop]")) button.disabled = true;
    over?.();
    state("Đã ngắt");
    $("why").textContent = text;
    show("end");
    $("end").querySelector("a").focus();
  };

  const on = {
    status: ({ text }) => state(text),
    key: ({ kind, fingerprint, thumbprint }) => {
      state("Chờ xác nhận", "warning");
      $("kind").textContent = kind;
      $("fingerprint").textContent = thumbprint || fingerprint;
      $("key").dataset.fingerprint = fingerprint;
      show("key");
    },
    ask: ({ username, wrong }) => {
      state("Chờ mật khẩu", "warning");
      $("user").textContent = username;
      $("wrong").hidden = !wrong;
      show("password");
      $("password").querySelector("input").focus();
    },
    ready: (message) => {
      live = true;
      started = Date.now();
      show("");
      state("Đang kết nối", "ok");
      $("rec").hidden = false;
      for (const button of page.querySelectorAll("[data-live-needs]")) button.disabled = false;
      ready(message);
    },
    idle: ({ seconds }) => state(`Tự ngắt sau ${seconds} giây nếu không thao tác`, "warning"),
    backup: ({ ok, text }) => {
      $("backup").textContent = text;
      $("backup").classList.toggle("ink-ok", ok);
      $("backup").classList.toggle("ink-warning", !ok);
    },
    blocked: () => {
      $("skip").hidden = false;
    },
    end: ({ text }) => end(text),
    ...extra,
  };

  $("key").addEventListener("submit", (event) => {
    event.preventDefault();
    show("");
    state("Đang đăng nhập");
    send({ t: "trust", fingerprint: event.target.dataset.fingerprint });
  });
  $("password").addEventListener("submit", (event) => {
    event.preventDefault();
    const box = event.target.querySelector("input");
    show("");
    state("Đang đăng nhập");
    send({ t: "password", password: box.value });
    box.value = "";
  });
  $("look").addEventListener("click", () => {
    show("");
    focus();
  });
  for (const button of page.querySelectorAll("[data-live-stop]")) button.addEventListener("click", () => mayStop() && send({ t: "stop" }));

  setInterval(() => {
    if (!live) return;
    const seconds = Math.floor((Date.now() - started) / 1000);
    const parts = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60];
    $("clock").textContent = (parts[0] ? parts : parts.slice(1)).map((n) => String(n).padStart(2, "0")).join(":");
  }, 1000);
  // Thao tác trong phiên cũng là đang dùng EveSystem, không để phiên đăng nhập hết hạn giữa chừng.
  let kept = Date.now();
  setInterval(() => {
    if (!live || typed <= kept) return;
    kept = Date.now();
    post("giu").catch(() => {});
  }, 300000);
  addEventListener("beforeunload", (event) => live && event.preventDefault());

  (async () => {
    try {
      const answer = await post("ve");
      const { ticket, error } = await answer.json();
      if (!ticket) return end(error);
      socket = new WebSocket(`wss://${location.host}${base}/noi`);
      socket.binaryType = "arraybuffer";
      socket.addEventListener("open", () => send({ t: "ticket", ticket, ...hello() }));
      socket.addEventListener("message", ({ data }) => {
        if (typeof data !== "string") return bytes?.(new Uint8Array(data));
        const message = JSON.parse(data);
        on[message.t]?.(message);
      });
      socket.addEventListener("close", () => end("Mất kết nối tới EveSystem. Kiểm tra mạng rồi mở phiên mới."));
    } catch {
      end("Không gọi được cổng kết nối. Tải lại trang, đăng nhập lại nếu được hỏi.");
    }
  })();

  return {
    page,
    $,
    send,
    state,
    isLive: () => live,
    screenAddress: `wss://${location.host}${base}/man-hinh`,
    typed: () => {
      typed = Date.now();
      if (live && $("state").classList.contains("chip-warning")) state("Đang kết nối", "ok");
    },
  };
}

// Vài thư viện tự tạo thẻ style, trang chỉ nhận thẻ style có mã dùng một lần này.
// Thuộc tính style cũng bị chặn, đặt qua CSSOM thì được phép.
function allowOwnStyles() {
  const { nonce } = document.querySelector("[data-live]").dataset;
  const create = document.createElement.bind(document);
  document.createElement = (name, options) => {
    const made = create(name, options);
    if (String(name).toLowerCase() === "style") made.setAttribute("nonce", nonce);
    return made;
  };
  const { setAttribute } = Element.prototype;
  Element.prototype.setAttribute = function (name, value) {
    if (name === "style") this.style.cssText = value;
    else setAttribute.call(this, name, value);
  };
}
