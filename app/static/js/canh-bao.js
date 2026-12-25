"use strict";

// Bảng cảnh báo mở bằng nút, hộp cảnh báo mới tự hiện ở mọi trang.
(() => {
  const EVERY = 15 * 1000;
  const AGAIN = 5 * 60 * 1000;
  const SEEN = "eve_canh_bao";
  const panel = document.getElementById("bang-canh-bao");
  const box = document.getElementById("canh-bao-moi");
  const isDesk = Boolean(document.querySelector("[data-desk]"));
  const isLive = Boolean(document.querySelector(".live"));
  const title = document.title;
  let waiting = [];
  let known = null;
  let flash = null;
  let timer = null;

  // Đã hiện lúc nào, dùng chung cho mọi tab của máy này để không hiện hai lần.
  const seen = () => {
    try {
      return JSON.parse(localStorage.getItem(SEEN)) || {};
    } catch {
      return {};
    }
  };
  const remember = (rows) => {
    const old = seen();
    const now = Date.now();
    // Chỉ giữ những cảnh báo còn mở nên danh sách không dài mãi.
    const kept = waiting.filter(({ id }) => old[id]).map(({ id }) => [id, old[id]]);
    const shown = rows.map(({ id }) => [id, now]);
    localStorage.setItem(SEEN, JSON.stringify(Object.fromEntries([...kept, ...shown])));
  };

  // Đang gõ trong ô nhập, cửa sổ SSH, RDP thì không giành con trỏ, không che chuột.
  const isTyping = () => {
    const at = document.activeElement;
    return isLive || Boolean(at?.closest("input, textarea, select, canvas, iframe, [contenteditable]"));
  };

  const token = () => box.querySelector("[name=csrfmiddlewaretoken]").value;
  const post = (url, fields) => {
    const body = new FormData();
    for (const [name, value] of Object.entries({ csrfmiddlewaretoken: token(), ...fields })) body.set(name, value);
    return fetch(url, { method: "POST", body, redirect: "manual" });
  };
  const changed = () => document.dispatchEvent(new CustomEvent("eve:alerts"));

  // Âm báo mức Khẩn cấp. Tắt sẵn, bật riêng từng máy vì máy khác có thể đang ở phòng họp.
  const SOUND = "eve_am_bao";
  const RUNG = "eve_am_bao_luc";
  const wantsSound = () => localStorage.getItem(SOUND) === "1";
  let audio = null;
  const speaker = () => {
    audio ??= new AudioContext();
    return audio;
  };
  // Hai nốt cao, thấp lặp ba lần, khoảng hai giây. Tự tạo nên không phải tải file nào.
  function beep() {
    const { currentTime, destination } = speaker();
    for (let index = 0; index < 6; index += 1) {
      const start = currentTime + 0.05 + index * 0.3;
      const tone = new OscillatorNode(audio, { type: "triangle", frequency: index % 2 ? 660 : 880 });
      const volume = new GainNode(audio, { gain: 0 });
      volume.gain.setValueAtTime(0, start);
      volume.gain.linearRampToValueAtTime(0.4, start + 0.02);
      volume.gain.setValueAtTime(0.4, start + 0.2);
      volume.gain.linearRampToValueAtTime(0, start + 0.27);
      tone.connect(volume).connect(destination);
      tone.start(start);
      tone.stop(start + 0.28);
    }
  }
  // Máy mở nhiều tab thì chỉ một tab kêu, cứ 5 phút kêu lại tới khi có người nhận.
  async function ring(isQuiet = false) {
    if (!wantsSound() || !navigator.locks) return;
    const rows = waiting.filter((row) => row.critical);
    // Trình duyệt chỉ cho kêu sau khi người dùng đã bấm vào trang, chưa được thì để tab khác kêu.
    if (rows.length && !isQuiet && speaker().state !== "running") return;
    await navigator.locks.request(RUNG, () => {
      let old = {};
      try {
        old = JSON.parse(localStorage.getItem(RUNG)) || {};
      } catch {
        // Dữ liệu hỏng thì coi như chưa kêu lần nào.
      }
      const now = Date.now();
      const due = rows.filter(({ id }) => !old[id] || now - old[id] >= AGAIN);
      if (due.length && !isQuiet) beep();
      const times = rows.map(({ id }) => [id, due.some((row) => row.id === id) ? now : old[id]]);
      localStorage.setItem(RUNG, JSON.stringify(Object.fromEntries(times)));
    });
  }
  const wake = async () => {
    if (!wantsSound() || speaker().state === "running") return;
    await speaker().resume();
    ring();
  };
  for (const name of ["pointerdown", "keydown"]) document.addEventListener(name, wake);

  // Bảng cảnh báo

  async function load(id) {
    const url = new URL(panel.dataset.url, location.origin);
    if (id) url.searchParams.set("chon", id);
    const answer = await fetch(url, { redirect: "manual" }).catch(() => null);
    const body = panel.querySelector("[data-alert-body]");
    if (!answer?.ok) {
      location.href = "/su-co";
      return;
    }
    // Nội dung do máy chủ EveSystem dựng, tên thiết bị đã được mã hoá an toàn.
    body.innerHTML = await answer.text();
    const ask = body.querySelector("[data-ask-windows]");
    body.querySelector("[data-sound]").checked = wantsSound();
    ask.hidden = !("Notification" in window) || Notification.permission !== "default";
    if (isLive) for (const link of body.querySelectorAll("a")) link.target = "_blank";
  }

  async function open(id) {
    hide();
    await load(id);
    if (!panel.open) panel.showModal();
  }

  document.addEventListener("click", (event) => {
    const opener = event.target.closest("[data-alerts]");
    if (!opener) return;
    event.preventDefault();
    open(opener.dataset.alerts);
  });

  panel.addEventListener("click", async (event) => {
    // Bấm ra ngoài bảng thì đóng.
    if (event.target === panel || event.target.closest("[data-close]")) return panel.close();
    const pick = event.target.closest("[data-pick]");
    if (pick) {
      await load(pick.dataset.pick);
      const chosen = panel.querySelector("[data-pick][aria-pressed=true]");
      chosen?.focus();
      if (innerWidth < 768) panel.querySelector(".alert-one").scrollIntoView({ block: "start" });
    }
    if (event.target.closest("[data-ask-windows]")) {
      await Notification.requestPermission();
      event.target.closest("[data-ask-windows]").hidden = true;
    }
  });
  panel.addEventListener("change", async (event) => {
    if (event.target.matches("[data-sound]")) {
      localStorage.setItem(SOUND, event.target.checked ? "1" : "0");
      if (!event.target.checked) return;
      // Kêu một lần để biết loa đang bật, cảnh báo đang mở thì coi như đã báo.
      await speaker().resume();
      beep();
      ring(true);
    }
    if (!event.target.matches("[data-only-critical]")) return;
    post(panel.dataset.choice, { "chi-khan-cap": event.target.checked ? "1" : "0" }).then(ask);
  });

  // Nhận xử lý, bỏ nhận mà không tải lại trang. Dùng cho cả bảng, cả khối Cần xử lý.
  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("[data-ack]");
    if (!form || event.defaultPrevented) return;
    event.preventDefault();
    const answer = await post(form.action, form.elements.bo ? { nhanh: "1", bo: "1" } : { nhanh: "1" }).catch(() => null);
    if (answer?.status !== 204) {
      form.submit();
      return;
    }
    if (panel.open) await load(panel.querySelector("[data-pick][aria-pressed=true]")?.dataset.pick);
    document.activeElement?.blur();
    changed();
    ask();
  });

  // Hộp cảnh báo mới

  const spotOf = ({ id }) => `/su-co/${id}/cho-loi`;
  // Đang trong phiên SSH, RDP thì mở ở tab khác, không làm ngắt phiên.
  if (isLive) for (const link of box.querySelectorAll("a")) link.target = "_blank";
  const part = (name) => box.querySelector(`[data-new-${name}]`);
  let shown = [];

  function fill(rows) {
    const [first, ...rest] = rows;
    shown = rows;
    box.toggleAttribute("data-critical", rows.some((row) => row.critical));
    part("head").textContent = rows.length > 1 ? `${rows.length} cảnh báo chưa xử lý` : `Cảnh báo mới, mức ${first.level}`;
    part("at").textContent = first.at;
    part("title").textContent = first.title;
    // Bấm vào cảnh báo nào thì mở đúng trang, đúng dòng đang lỗi của cảnh báo đó.
    for (const link of [part("title"), part("go")]) link.href = spotOf(first);
    part("place").textContent = first.place ? `Địa điểm: ${first.place}` : "";
    part("first").textContent = first.first;
    part("more").replaceChildren(
      ...rest.slice(0, 3).map((row) => {
        const item = document.createElement("li");
        const link = Object.assign(document.createElement("a"), { href: spotOf(row), textContent: row.title });
        if (isLive) link.target = "_blank";
        item.append(`${row.at}, `, link);
        return item;
      }),
      ...(rest.length > 3 ? [Object.assign(document.createElement("li"), { textContent: `Còn ${rest.length - 3} cảnh báo nữa` })] : []),
    );
    box.querySelector("[data-new=nhan]").hidden = !rows.some((row) => row.ack);
    box.querySelector("[data-new=nhan] svg").nextSibling.textContent = rows.length > 1 ? `Nhận cả ${rows.length}` : "Nhận xử lý";
  }

  function show(rows) {
    fill(rows);
    remember(rows);
    if (box.matches(":popover-open")) return;
    const typing = isTyping();
    box.toggleAttribute("data-quiet", typing);
    box.showPopover();
    if (!typing) box.querySelector(".alert-card").focus({ preventScroll: true });
  }
  function hide() {
    if (box.matches(":popover-open")) box.hidePopover();
    shown = [];
  }

  box.addEventListener("click", async (event) => {
    if (event.target.closest("a")) return hide();
    const what = event.target.closest("[data-new]")?.dataset.new;
    if (!what) return;
    const rows = shown;
    if (what === "xem") return open(rows[0].id);
    if (what === "nhan") {
      const wanted = rows.filter((row) => row.ack);
      const answers = await Promise.allSettled(wanted.map((row) => post(`/su-co/${row.id}/nhan`, { nhanh: "1" })));
      if (answers.some((item) => item.value?.status !== 204)) return open(rows[0].id);
      changed();
      ask();
    }
    hide();
  });
  box.addEventListener("keydown", (event) => event.key === "Escape" && hide());

  // Đang ở tab khác: tên tab nhấp nháy, thông báo Windows nếu đã cho phép.
  function blink(rows) {
    clearInterval(flash);
    flash = null;
    document.title = title;
    if (!rows.length) return;
    let on = false;
    flash = setInterval(() => {
      on = !on;
      document.title = on ? `(${rows.length}) CẢNH BÁO: ${rows[0].title}` : title;
    }, 1000);
  }
  function notify(rows) {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    // Cùng tag thì nhiều tab đang mở cũng chỉ ra một thông báo.
    const tag = `eve-${rows[0].id}`;
    const text = rows.length > 1 ? `Tất cả có ${rows.length} cảnh báo chưa xử lý` : rows[0].first;
    const one = new Notification(rows[0].title, { body: text, tag, icon: "/static/eve.svg" });
    one.onclick = () => {
      window.focus();
      one.close();
      if (isLive) open(rows[0].id);
      else location.href = spotOf(rows[0]);
    };
  }

  let told = "";
  function review() {
    const old = seen();
    const due = waiting.filter(({ id }) => !old[id] || Date.now() - old[id] >= AGAIN);
    if (document.hidden) {
      blink(due);
      const key = due.map((row) => row.id).join();
      if (due.length && key !== told) notify(due);
      told = key;
      return;
    }
    blink([]);
    told = "";
    if (box.matches(":popover-open")) {
      // Có người ở máy khác đã nhận hoặc sự cố đã hết thì hộp tự đóng.
      const still = shown.filter((row) => waiting.some(({ id }) => id === row.id));
      const rows = [...due.filter((row) => !still.some(({ id }) => id === row.id)), ...still];
      if (!rows.length) hide();
      else if (rows.length !== shown.length || due.length) show(rows);
      return;
    }
    if (!due.length || panel.open) return;
    // Trang Tổng quan đã có ô Cảnh báo, đổi số tại chỗ là đủ.
    if (isDesk) remember(due);
    else show(due);
  }

  async function ask() {
    clearTimeout(timer);
    const answer = await fetch(panel.dataset.feed, { redirect: "manual" }).catch(() => null);
    // Hết phiên thì thôi hỏi. Mất kết nối thì hỏi lại lượt sau.
    if (answer?.type === "opaqueredirect") return;
    timer = setTimeout(ask, EVERY);
    if (!answer?.ok) return;
    const body = await answer.json();
    waiting = body.waiting;
    for (const count of document.querySelectorAll("[data-count]")) {
      count.hidden = !body.open;
      count.classList.toggle("count-danger", body.critical > 0);
      count.firstElementChild.textContent = body.open;
    }
    const now = JSON.stringify([body.open, waiting.map((row) => row.id)]);
    if (known !== null && known !== now) changed();
    known = now;
    ring();
    review();
  }
  document.addEventListener("visibilitychange", () => !document.hidden && ask());
  ask();
})();
