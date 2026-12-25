"use strict";

// Màn hình SSH. Phím bấm đi thẳng tới container cong, phần chung của phiên nằm ở session.js.
{
  allowOwnStyles();
  // Màn hình lệnh luôn nền tối, lấy theo bảng màu đang chọn.
  const shades = getComputedStyle(document.querySelector(".live-main"));
  const shade = (name) => shades.getPropertyValue(`--${name}`).trim();
  const term = new Terminal({
    cursorBlink: true,
    fontFamily: 'ui-monospace, "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace',
    fontSize: 15,
    minimumContrastRatio: 4.5,
    screenReaderMode: false,
    scrollback: 5000,
    theme: { background: shade("bg"), foreground: shade("text"), cursor: shade("led"), selectionBackground: shade("nav-2") },
  });
  const fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open(document.querySelector("[data-live-screen]"));
  fit.fit();
  const size = () => ({ columns: term.cols, rows: term.rows });

  // Safe Mode của MikroTik: chưa giữ mà ngắt thì thiết bị bỏ các thay đổi.
  const SAFE = {
    cho: ["Đang bật Safe Mode", ""],
    bat: ["Đang bật", "ink-ok"],
    tat: ["Đang tắt, sửa gì là giữ luôn", "ink-warning"],
    ban: ["Phiên khác đang giữ Safe Mode, sửa gì ở đây là giữ luôn", "ink-warning"],
  };
  let unkept = false;
  const showSafe = ({ state, kept, dirty }) => {
    unkept = dirty;
    const [text, ink] = SAFE[state];
    const box = $("safe-text");
    box.className = `live-backup ${ink}`;
    box.textContent = dirty ? "Đang bật, có thay đổi chưa giữ" : text + (kept && state === "bat" ? `, đã giữ ${kept} lần` : "");
    $("keep").hidden = state !== "bat";
    $("safe-on").hidden = state !== "tat" && state !== "ban";
    if (!dirty) $("unkept").hidden = true;
  };
  const askUnkept = () => {
    $("unkept").hidden = false;
    $("unkept").scrollIntoView({ block: "nearest" });
    $("keep-stop").focus();
  };

  const session = openSession({
    hello: size,
    ready: () => term.focus(),
    extra: { safe: showSafe, unkept: askUnkept },
    mayStop: () => {
      if (unkept) askUnkept();
      return !unkept;
    },
    bytes: (data) => term.write(data),
    over: () => {
      unkept = false;
      if ($("unkept")) $("unkept").hidden = true;
      for (const name of ["keep", "safe-on"]) if ($(name)) $(name).hidden = true;
      term.options.cursorBlink = false;
      term.options.disableStdin = true;
    },
  });
  const { page, $, send } = session;

  const type = (text) => {
    if (!session.isLive()) return;
    session.typed();
    const bytes = new TextEncoder().encode(text);
    // Dán đoạn dài thì cắt nhỏ, máy chủ chỉ nhận mỗi lần 64 KB.
    for (let at = 0; at < bytes.length; at += 16384) send(bytes.slice(at, at + 16384));
  };
  $("enable")?.addEventListener("click", () => {
    send({ t: "enable" });
    term.focus();
  });
  const press = (name, work) =>
    $(name)?.addEventListener("click", () => {
      work();
      term.focus();
    });
  press("keep", () => send({ t: "keep" }));
  press("safe-on", () => send({ t: "safe" }));
  press("keep-stop", () => send({ t: "stop", keep: true }));
  press("drop-stop", () => send({ t: "stop" }));
  press("stay", () => ($("unkept").hidden = true));
  for (const button of page.querySelectorAll("[data-live-send]")) {
    // Giữ bàn phím điện thoại đang mở.
    button.addEventListener("pointerdown", (event) => event.preventDefault());
    button.addEventListener("click", () => {
      type(button.dataset.liveSend.replace(/../g, (pair) => String.fromCharCode(parseInt(pair, 16))));
      term.focus();
    });
  }

  term.onData(type);
  term.onResize(() => session.isLive() && send({ t: "size", ...size() }));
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
}
