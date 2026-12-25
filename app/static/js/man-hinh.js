"use strict";

// Màn hình giám sát: khung 1920 x 1080 phóng vừa màn hình thật, 5 giây hỏi số liệu một lần.
(() => {
  const EVERY = 5 * 1000;
  const TIMEOUT = 20 * 1000;
  const OLD = 20 * 1000;
  const AGAIN = 5 * 60 * 1000;
  const IDLE = 4 * 1000;
  const MOVE = 2 * 60 * 1000;
  const WIDTH = 1920;
  const HEIGHT = 1080;
  const RUNG = "eve_man_hinh_keu";
  // Nhích vài điểm ảnh theo vòng để hình đứng yên không in vết lên tấm nền.
  const SHIFTS = [[0, 0], [4, 0], [4, 4], [0, 4], [-4, 4], [-4, 0], [-4, -4], [0, -4], [4, -4]];

  const body = document.body;
  const { number, feed, login, logout } = body.dataset;
  // Khoá chỉ còn trong bộ nhớ của trang này. Đóng trang là mất.
  const key = body.dataset.key;
  body.removeAttribute("data-key");
  const frame = document.querySelector(".wall");
  const grid = frame.querySelector(".w-grid-area");
  const part = (name) => document.querySelector(`[data-wall=${name}]`);
  const panel = part("alerts");
  let version = null;
  let read = "";
  let lastGood = Date.now();
  let offset = 0;
  let shift = 0;
  let data = null;
  let isOpen = false;
  let timer = null;

  // Khung hình

  function fit() {
    const scale = Math.min(innerWidth / WIDTH, innerHeight / HEIGHT);
    const [x, y] = SHIFTS[shift];
    const left = (innerWidth - WIDTH * scale) / 2 + x * scale;
    const top = (innerHeight - HEIGHT * scale) / 2 + y * scale;
    frame.style.transform = `translate(${left}px, ${top}px) scale(${scale})`;
  }
  addEventListener("resize", fit);
  setInterval(() => {
    shift = (shift + 1) % SHIFTS.length;
    fit();
  }, MOVE);

  function tick() {
    const now = new Date(Date.now() + offset);
    const parts = { timeZone: "Asia/Ho_Chi_Minh", hourCycle: "h23" };
    part("clock").textContent = now.toLocaleTimeString("vi-VN", { ...parts, hour: "2-digit", minute: "2-digit" });
    part("date").textContent = now.toLocaleDateString("vi-VN", { ...parts, weekday: "long", day: "2-digit", month: "2-digit", year: "numeric" });
    const isCut = Date.now() - lastGood > OLD;
    const old = part("old");
    old.hidden = !isCut && !data?.stale;
    if (old.hidden) return;
    const since = read ? `Số liệu lần cuối lúc ${read}` : "Chưa có số liệu nào";
    const why = isCut ? "Mất kết nối tới EveSystem, đang tự kết nối lại" : "Số liệu đã cũ";
    const text = `${why}. ${since}`;
    if (old.lastElementChild.textContent !== text) old.lastElementChild.textContent = text;
  }

  // Các khối

  function draw() {
    const seen = new Set();
    for (const { id, x, y, w, h } of data.layout) {
      seen.add(id);
      let block = grid.querySelector(`[data-id="${id}"]`);
      if (!block) {
        block = document.createElement("section");
        block.className = "w-block";
        block.dataset.id = id;
        grid.append(block);
      }
      const area = `${y + 1} / ${x + 1} / span ${h} / span ${w}`;
      if (block.dataset.area !== area) {
        block.dataset.area = area;
        block.style.gridArea = area;
      }
      // Nội dung do máy chủ EveSystem dựng, tên thiết bị đã được mã hoá an toàn.
      if (block.eveHtml !== data.blocks[id]) {
        block.eveHtml = data.blocks[id];
        block.innerHTML = data.blocks[id] || '<p class="w-none">Đang đọc số liệu</p>';
      }
    }
    for (const block of grid.querySelectorAll(".w-block")) if (!seen.has(block.dataset.id)) block.remove();
  }

  // Bảng cảnh báo giữa màn hình: còn cảnh báo chưa ai nhận thì không đóng được.

  function drawAlerts() {
    const { alerts } = data;
    if (!alerts) return;
    const isNew = alerts.new.length > 0;
    if (alerts.html !== panel.eveHtml) {
      panel.eveHtml = alerts.html;
      panel.querySelector("[data-wall=alert-body]").innerHTML = alerts.html;
    }
    panel.toggleAttribute("data-critical", alerts.loud.length > 0);
    panel.toggleAttribute("data-new", isNew);
    panel.hidden = !isNew && !isOpen;
    part("close").hidden = isNew;
  }
  function toggle(open) {
    isOpen = open;
    drawAlerts();
    if (open) part("close").focus();
  }
  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-wall-list]")) {
      event.preventDefault();
      toggle(true);
    } else if (event.target.closest("[data-wall=close]") || event.target === panel) toggle(false);
  });
  addEventListener("keydown", (event) => event.key === "Escape" && isOpen && toggle(false));

  // Âm báo: mở hai màn hình trên một máy thì chỉ một cửa sổ kêu, 5 phút kêu lại tới khi có người nhận.

  async function ring() {
    const due = data.sound ? (data.alerts?.loud ?? []) : [];
    part("sound").hidden = !data.sound || eveSound.isReady();
    if (!due.length || !eveSound.isReady()) return;
    await navigator.locks.request(RUNG, () => {
      let old = {};
      try {
        old = JSON.parse(localStorage.getItem(RUNG)) || {};
      } catch {
        // Dữ liệu hỏng thì coi như chưa kêu lần nào.
      }
      const now = Date.now();
      const fresh = due.filter((id) => !old[id] || now - old[id] >= AGAIN);
      if (fresh.length) eveSound.beep();
      localStorage.setItem(RUNG, JSON.stringify(Object.fromEntries(due.map((id) => [id, fresh.includes(id) ? now : old[id]]))));
    });
  }
  part("sound").addEventListener("click", async () => {
    await eveSound.allow();
    eveSound.beep();
    part("sound").hidden = true;
  });

  // Hỏi số liệu

  function show() {
    if (version && version !== data.version) {
      // EveSystem vừa lên bản mới, tải lại để dùng giao diện mới. Phiên vẫn giữ.
      location.reload();
      return;
    }
    version = data.version;
    read = data.read;
    offset = new Date(data.now) - Date.now();
    document.title = `${data.title}, màn hình ${number}`;
    part("title").textContent = data.title;
    part("place").textContent = `Màn hình ${number}, ${data.site || "mọi địa điểm"}`;
    part("duty").textContent = data.duty ? `Đang trực: ${data.duty}` : "Chưa có ai nhận ca";
    body.toggleAttribute("data-dim", data.dim && !data.alerts?.new.length);
    draw();
    drawAlerts();
    ring();
    tick();
    document.dispatchEvent(new CustomEvent("eve:wall", { detail: data }));
  }
  async function ask() {
    clearTimeout(timer);
    const answer = await fetch(feed, {
      headers: { "X-Eve-Khoa": key },
      signal: AbortSignal.timeout(TIMEOUT),
    }).catch(() => null);
    if (answer?.status === 401) {
      location.href = `${login}?so=${number}&vi-sao=het`;
      return;
    }
    // Mất kết nối, EveSystem đang khởi động lại: giữ hình cũ, hỏi lại lượt sau.
    timer = setTimeout(ask, EVERY);
    const found = answer?.ok ? await answer.json().catch(() => null) : null;
    if (!found) return;
    lastGood = Date.now();
    data = found;
    show();
  }

  // Thanh nút, con trỏ chuột chỉ hiện khi có người động vào chuột.

  let quiet = null;
  function awake() {
    body.removeAttribute("data-quiet");
    clearTimeout(quiet);
    quiet = setTimeout(() => body.toggleAttribute("data-quiet", !body.hasAttribute("data-busy")), IDLE);
  }
  for (const name of ["pointermove", "pointerdown", "keydown"]) addEventListener(name, awake);

  const full = part("full");
  full.addEventListener("click", () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen();
  });
  document.addEventListener("fullscreenchange", () => {
    full.lastElementChild.textContent = document.fullscreenElement ? "Thoát toàn màn hình" : "Toàn màn hình";
  });
  part("logout").addEventListener("click", async () => {
    await fetch(logout, { method: "POST", headers: { "X-Eve-Khoa": key } }).catch(() => null);
    location.href = `${login}?so=${number}`;
  });

  // Giữ cho màn hình không tự tắt. Trình duyệt bỏ khoá này mỗi khi trang bị che.
  const keepOn = () => {
    if (!document.hidden) navigator.wakeLock?.request("screen").catch(() => null);
  };
  document.addEventListener("visibilitychange", () => {
    keepOn();
    if (!document.hidden) ask();
  });

  keepOn();
  fit();
  tick();
  setInterval(tick, 1000);
  awake();
  ask();
})();
