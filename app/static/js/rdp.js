import "./iron-remote-desktop-0.12.1.js";
import { Backend, displayControl, enableCredssp, init } from "./iron-remote-desktop-rdp-0.9.0.js";

// Màn hình Remote Desktop. IronRDP vẽ, nhận phím, chuột. Đăng nhập do container cong làm xong từ trước,
// vì vậy ở đây không có tên, mật khẩu trên máy chủ. Phần chung của phiên nằm ở session.js.
allowOwnStyles();
// Bản 0.12.1 đọc bộ nhớ tạm mỗi 0,1 giây dù đã tắt setEnableAutoClipboard, vì nó xem lựa chọn này quá sớm.
// Che hàm read thì nó chuyển sang kiểu bấm nút mới đọc, chỉ nhận chữ.
if (navigator.clipboard) Object.defineProperty(navigator.clipboard, "read", { value: undefined });

const place = document.querySelector("[data-live-screen]");
let screen;

const session = openSession({
  ready: ({ key }) => connect(key),
  over: () => screen?.shutdown(),
});
const { page, $, send, state } = session;

function room() {
  // Bề ngang phải chẵn, Windows nhận từ 200 tới 8192.
  const fit = (size) => Math.min(Math.max(Math.floor(size), 200), 8192);
  return { width: fit(place.clientWidth) & ~1, height: fit(place.clientHeight) };
}

async function connect(key) {
  state("Đang mở màn hình");
  try {
    await init("ERROR");
    const element = document.createElement("iron-remote-desktop");
    element.setAttribute("scale", "fit");
    element.setAttribute("flexcenter", "true");
    element.module = Backend;
    const opened = new Promise((resolve) => element.addEventListener("ready", resolve, { once: true }));
    place.append(element);
    screen = (await opened).detail.irgUserInteraction;
    const config = screen
      .configBuilder()
      .withDestination("may-chu")
      .withProxyAddress(session.screenAddress)
      .withAuthToken(key)
      .withDesktopSize(room())
      .withExtension(enableCredssp(false))
      .withExtension(displayControl(true))
      .build();
    const running = await screen.connect(config);
    screen.setVisibility(true);
    state("Đang kết nối", "ok");
    running.run().catch(() => {});
  } catch (problem) {
    console.error(problem?.backtrace?.() ?? problem);
    send({ t: "broken" });
  }
}

for (const name of ["pointerdown", "keydown", "wheel"]) place.addEventListener(name, session.typed, { passive: true });

const doing = {
  "ctrl-alt-del": () => screen.ctrlAltDel(),
  windows: () => screen.metaKey(),
  paste: () => screen.sendClipboardData(),
  copy: () => screen.saveRemoteClipboardData(),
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
  });
}

let resizing;
new ResizeObserver(() => {
  clearTimeout(resizing);
  resizing = setTimeout(() => {
    const { width, height } = room();
    if (session.isLive()) screen?.resize(width, height);
  }, 400);
}).observe(place);
