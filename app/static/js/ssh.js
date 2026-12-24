"use strict";

// Màn hình SSH. Phím bấm đi thẳng tới container cong, phần chung của phiên nằm ở session.js.
{
  allowOwnStyles();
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
  term.open(document.querySelector("[data-live-screen]"));
  fit.fit();
  const size = () => ({ columns: term.cols, rows: term.rows });

  const session = openSession({
    hello: size,
    ready: () => term.focus(),
    bytes: (data) => term.write(data),
    over: () => {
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
