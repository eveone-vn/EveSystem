"use strict";

// Màn hình SSH. Phím bấm đi thẳng tới container cong qua WebSocket, xem app/connect/gateway.py.
{
  const page = document.querySelector("[data-ssh]");
  const $ = (name) => page.querySelector(`[data-ssh-${name}]`);
  const base = page.dataset.ssh;
  const token = page.querySelector("[name=csrfmiddlewaretoken]").value;

  // xterm.js tự tạo thẻ style. Trang chỉ nhận thẻ style có mã dùng một lần này.
  const create = document.createElement.bind(document);
  document.createElement = (name, options) => {
    const made = create(name, options);
    if (String(name).toLowerCase() === "style") made.setAttribute("nonce", page.dataset.nonce);
    return made;
  };

  // Ô chữ có màu riêng được xterm.js gắn thuộc tính style, trang cũng chặn. Đặt qua CSSOM thì được phép.
  const { setAttribute } = Element.prototype;
  Element.prototype.setAttribute = function (name, value) {
    if (name === "style") this.style.cssText = value;
    else setAttribute.call(this, name, value);
  };

  const term = new Terminal({
    cursorBlink: true,
    fontFamily: 'ui-monospace, "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace',
    fontSize: 15,
    minimumContrastRatio: 4.5,
    screenReaderMode: false,
    scrollback: 5000,
    theme: { background: "#1c2740", foreground: "#e8edf6", cursor: "#6fdc8c", selectionBackground: "#3d5a8c" },
  });
  const fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open($("screen"));

  let socket;
  let live = false;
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
    if (socket?.readyState === WebSocket.OPEN) socket.send(typeof data === "string" ? data : JSON.stringify(data));
  };
  const size = () => ({ columns: term.cols, rows: term.rows });
  const type = (text) => {
    if (!live) return;
    typed = Date.now();
    const bytes = new TextEncoder().encode(text);
    // Dán đoạn dài thì cắt nhỏ, máy chủ chỉ nhận mỗi lần 64 KB.
    for (let at = 0; at < bytes.length; at += 16384) socket.send(bytes.slice(at, at + 16384));
  };
  const post = (name) =>
    fetch(`${base}/${name}`, { method: "POST", headers: { "X-CSRFToken": token }, redirect: "error" });

  const end = (text) => {
    if ($("rec").dataset.over) return;
    $("rec").dataset.over = "1";
    live = false;
    $("rec").hidden = true;
    for (const button of page.querySelectorAll("[data-ssh-send], [data-ssh-enable], .ssh-top [data-ssh-stop]")) button.disabled = true;
    term.options.cursorBlink = false;
    term.options.disableStdin = true;
    state("Đã ngắt");
    $("why").textContent = text;
    show("end");
    $("end").querySelector("a").focus();
  };

  const on = {
    status: ({ text }) => state(text),
    key: ({ kind, fingerprint }) => {
      state("Chờ xác nhận khoá", "warning");
      $("kind").textContent = `Loại khoá ${kind}`;
      $("fingerprint").textContent = fingerprint;
      show("key");
    },
    ask: ({ username, wrong }) => {
      state("Chờ mật khẩu", "warning");
      $("user").textContent = username;
      $("wrong").hidden = !wrong;
      show("password");
      $("password").querySelector("input").focus();
    },
    ready: () => {
      live = true;
      started = Date.now();
      show("");
      state("Đang kết nối", "ok");
      $("rec").hidden = false;
      if ($("enable")) $("enable").disabled = false;
      term.focus();
    },
    idle: ({ seconds }) => state(`Tự ngắt sau ${seconds} giây nếu không gõ`, "warning"),
    end: ({ text }) => end(text),
  };

  $("key").addEventListener("submit", (event) => {
    event.preventDefault();
    show("");
    state("Đang đăng nhập");
    send({ t: "trust", fingerprint: $("fingerprint").textContent });
  });
  $("password").addEventListener("submit", (event) => {
    event.preventDefault();
    const box = event.target.querySelector("input");
    show("");
    state("Đang đăng nhập");
    send({ t: "password", password: box.value });
    box.value = "";
  });
  $("look").addEventListener("click", () => show(""));
  $("enable")?.addEventListener("click", () => {
    send({ t: "enable" });
    term.focus();
  });
  for (const button of page.querySelectorAll("[data-ssh-stop]")) button.addEventListener("click", () => send({ t: "stop" }));
  for (const button of page.querySelectorAll("[data-ssh-send]")) {
    // Giữ bàn phím điện thoại đang mở.
    button.addEventListener("pointerdown", (event) => event.preventDefault());
    button.addEventListener("click", () => {
      type(button.dataset.sshSend.replace(/../g, (pair) => String.fromCharCode(parseInt(pair, 16))));
      term.focus();
    });
  }

  term.onData((text) => {
    if (live && $("state").classList.contains("chip-warning")) state("Đang kết nối", "ok");
    type(text);
  });
  term.onResize(() => live && send({ t: "size", ...size() }));
  term.attachCustomKeyEventHandler((event) => {
    if (!event.ctrlKey || event.altKey || event.type !== "keydown") return true;
    // Đang bôi đen thì Ctrl C là chép, không thì vẫn là dừng lệnh. Ctrl V để trình duyệt tự dán.
    if (event.code === "KeyC" && term.hasSelection()) {
      navigator.clipboard.writeText(term.getSelection());
      term.clearSelection();
      return false;
    }
    return event.code !== "KeyV";
  });
  new ResizeObserver(() => fit.fit()).observe($("screen"));

  setInterval(() => {
    if (!live) return;
    const seconds = Math.floor((Date.now() - started) / 1000);
    const parts = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60];
    $("clock").textContent = (parts[0] ? parts : parts.slice(1)).map((n) => String(n).padStart(2, "0")).join(":");
  }, 1000);
  // Gõ trong phiên cũng là đang dùng EveSystem, không để phiên đăng nhập hết hạn giữa chừng.
  let kept = Date.now();
  setInterval(() => {
    if (!live || typed <= kept) return;
    kept = Date.now();
    post("giu").catch(() => {});
  }, 300000);
  addEventListener("beforeunload", (event) => live && event.preventDefault());

  (async () => {
    fit.fit();
    try {
      const answer = await post("ve");
      const { ticket, error } = await answer.json();
      if (!ticket) return end(error);
      socket = new WebSocket(`wss://${location.host}${base}/noi`);
      socket.binaryType = "arraybuffer";
      socket.addEventListener("open", () => send({ t: "ticket", ticket, ...size() }));
      socket.addEventListener("message", ({ data }) => {
        if (typeof data !== "string") return term.write(new Uint8Array(data));
        const message = JSON.parse(data);
        on[message.t]?.(message);
      });
      socket.addEventListener("close", () => end("Mất kết nối tới EveSystem. Kiểm tra mạng rồi mở phiên mới."));
    } catch {
      end("Không gọi được cổng kết nối. Tải lại trang, đăng nhập lại nếu được hỏi.");
    }
  })();
}
