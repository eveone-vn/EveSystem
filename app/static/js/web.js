import RFB from "./novnc-1.7.0/core/rfb.js";

// Trang quản trị của thiết bị: noVNC vẽ hình, gửi phím, chuột tới trình duyệt trong container trinh-duyet.
// Phần chung của phiên nằm ở session.js.
const place = document.querySelector("[data-live-screen]");
// Màn hình điện thoại quá hẹp với trang quản trị, khi đó giữ khổ máy tính rồi thu nhỏ hình.
const isNarrow = place.clientWidth < 800;
let screen;
let copied = "";

const session = openSession({
  hello: () => (isNarrow ? { width: 1024, height: 768 } : { width: place.clientWidth, height: place.clientHeight }),
  ready: ({ key }) => connect(key),
  over: () => screen?.disconnect(),
  focus: () => screen?.focus(),
});
const { page, $, send, state } = session;

function connect(key) {
  state("Đang mở màn hình");
  const socket = new WebSocket(session.screenAddress);
  socket.binaryType = "arraybuffer";
  socket.addEventListener("error", () => send({ t: "broken" }));
  socket.addEventListener("open", () => {
    socket.send(key);
    screen = new RFB(place, socket, { shared: false });
    screen.background = "transparent";
    screen.scaleViewport = true;
    screen.resizeSession = !isNarrow;
    screen.addEventListener("connect", () => {
      state("Đang kết nối", "ok");
      screen.focus();
    });
    screen.addEventListener("clipboard", ({ detail }) => {
      copied = detail.text;
    });
  });
}

for (const name of ["pointerdown", "keydown", "wheel"]) place.addEventListener(name, session.typed, { passive: true, capture: true });

const F5 = 0xffc2;
const doing = {
  paste: async () => {
    const text = await navigator.clipboard.readText();
    if (!text) throw new Error("trống");
    screen.clipboardPasteFrom(text);
  },
  copy: () => {
    if (!copied) throw new Error("trống");
    return navigator.clipboard.writeText(copied);
  },
  reload: () => screen.sendKey(F5, "F5"),
};
for (const button of page.querySelectorAll("[data-live-do]")) {
  button.addEventListener("click", async () => {
    $("clipboard").textContent = "";
    try {
      await doing[button.dataset.liveDo]();
      $("clipboard").textContent = button.dataset.done ?? "";
    } catch {
      $("clipboard").textContent = button.dataset.failed;
    }
    screen?.focus();
  });
}
