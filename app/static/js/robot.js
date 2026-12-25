"use strict";

// Robot Trợ lý Eve: nét mặt, quay người, hộp thoại. Nội dung trả lời đều do máy chủ EveSystem dựng.
(() => {
  const AGAIN = 1200;
  const bot = document.getElementById("robot");
  const button = bot.querySelector(".rb-open");
  const figure = button.querySelector(".rb-svg");
  const box = bot.querySelector(".rb-box");
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const isOpen = () => Boolean(box) && !box.hidden;

  // Mắt nhìn theo con trỏ, người quay về phía hộp thoại

  const eyes = figure.querySelector(".rb-look");
  function look(x, y, isNear = false) {
    const at = figure.getBoundingClientRect();
    const across = x - at.left - at.width / 2;
    const down = y - at.top - at.height * 0.35;
    const far = Math.hypot(across, down) || 1;
    const share = isNear ? 1 : Math.min(1, far / 260);
    eyes.style.transform = `translate(${(across / far) * 3.2 * share}px, ${(down / far) * 2.6 * share}px)`;
  }
  let frame = 0;
  addEventListener(
    "pointermove",
    (event) => {
      if (frame || isOpen() || calm.matches || event.pointerType === "touch") return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        look(event.clientX, event.clientY);
      });
    },
    { passive: true },
  );

  const PARTS = ["face", "sheen", "ant", "ear-l", "ear-r", "ear-rf", "collar", "torso", "lens", "arm-l", "arm-r", "shade"];
  function stand() {
    for (const part of figure.querySelectorAll(PARTS.map((name) => `.rb-${name}`).join())) {
      part.style.transform = "";
      part.style.opacity = "";
    }
  }
  // Góc tính bằng độ: quay sang trái, ngẩng lên.
  function turn(yaw, pitch) {
    const rad = Math.PI / 180;
    const [sin, up] = [Math.sin(yaw * rad), Math.sin(pitch * rad)];
    const wide = 1 - (1 - Math.cos(yaw * rad)) * 0.9;
    const tall = 1 - (1 - Math.cos(pitch * rad)) * 0.9;
    const share = Math.min(1, sin / Math.sin(40 * rad));
    // Tai bên phải đổi hẳn từ sau đầu ra mặt bên, không để nửa trong suốt.
    const isAside = share > 0.25;
    const set = (name, move, opacity) => {
      const part = figure.querySelector(`.rb-${name}`);
      part.style.transform = move;
      if (opacity !== undefined) part.style.opacity = opacity;
    };
    set("face", `translate(${-24 * sin}px, ${-12 * up}px) scale(${wide}, ${tall})`);
    set("sheen", `translateX(${-11 * sin}px)`);
    set("ant", `translate(${-3 * sin}px, ${2 * up}px) scaleX(${wide})`);
    set("ear-l", `translateX(${11 * sin}px) scaleX(${1 - 0.6 * share})`);
    set("ear-r", "none", isAside ? 0 : 1);
    set("ear-rf", `translateX(${-17 * sin}px) scaleX(${1 - 0.25 * share})`, isAside ? 1 : 0);
    set("collar", `translateX(${-6 * sin}px) scaleX(${1 - 0.15 * share})`);
    set("torso", `translateX(${-4 * sin}px) scaleX(${1 - 0.06 * share})`);
    set("lens", `translate(${-16 * sin}px, ${-4 * up}px) scale(${wide}, ${tall})`);
    set("arm-l", `translateX(${12 * sin}px)`);
    set("arm-r", `translateX(${-5 * sin}px)`);
    for (const shade of figure.querySelectorAll(".rb-shade")) shade.style.opacity = share * 0.95;
  }

  document.addEventListener("eve:waiting", (event) => bot.classList.toggle("is-alert", event.detail > 0));

  // Màn hình giám sát chỉ có robot, bấm vào thì man-hinh.js mở danh sách cảnh báo.
  if (!box) {
    document.addEventListener("eve:wall", ({ detail }) => {
      bot.hidden = !detail.robot;
      const waiting = detail.alerts?.new.length ?? 0;
      const open = detail.alerts?.open ?? 0;
      bot.classList.toggle("is-alert", waiting > 0);
      const count = bot.querySelector(".rb-count");
      count.hidden = !open;
      count.firstElementChild.textContent = open;
    });
    return;
  }

  // Tia sáng từ ăng-ten tới hộp thoại
  const beam = bot.querySelector(".rb-beam");
  function face() {
    if (!isOpen() || calm.matches) {
      beam.setAttribute("hidden", "");
      stand();
      return;
    }
    const to = box.getBoundingClientRect();
    const from = figure.getBoundingClientRect();
    if (!from.width) return;
    const across = (to.left + to.right) / 2 - from.left - from.width / 2;
    const down = (to.top + to.bottom) / 2 - from.top - from.height / 2;
    const far = Math.hypot(across, down) || 1;
    const yaw = 40 * Math.max(0, Math.min(1, (-across / far) * 1.4));
    const pitch = 22 * Math.max(0, Math.min(1, -down / far));
    turn(yaw, pitch);
    look((to.left + to.right) / 2, (to.top + to.bottom) / 2, true);
    const unit = from.width / 120;
    const start = [from.left + 60 * unit, from.top + 5 * unit];
    const isBeside = to.right < from.left;
    const edge = (inset) =>
      isBeside
        ? [[to.right - 2, to.top + inset], [to.right - 2, to.bottom - inset]]
        : [[to.left + inset, to.bottom - 2], [to.right - inset, to.bottom - 2]];
    const size = isBeside ? to.height : to.width;
    const [wide, thin] = beam.querySelectorAll("polygon");
    wide.setAttribute("points", [start, ...edge(12)].join(" "));
    thin.setAttribute("points", [start, ...edge(size * 0.34)].join(" "));
    const [one, two] = edge(12);
    const light = beam.querySelector("linearGradient");
    const line = { x1: start[0], y1: start[1], x2: (one[0] + two[0]) / 2, y2: (one[1] + two[1]) / 2 };
    for (const [name, value] of Object.entries(line)) light.setAttribute(name, value);
    beam.removeAttribute("hidden");
  }
  addEventListener("resize", face);

  // Hộp thoại

  const talk = () => box.querySelector(".rb-talk");
  const token = bot.querySelector("[name=csrfmiddlewaretoken]").value;
  let isAsking = false;

  async function send(url, fields) {
    const body = fields && new FormData();
    for (const [name, value] of Object.entries(fields ?? {})) body.set(name, value);
    const headers = { "X-CSRFToken": token };
    const answer = await fetch(url, { method: body ? "POST" : "GET", body, headers, redirect: "manual" }).catch(() => null);
    // Hết phiên thì về trang đăng nhập.
    if (answer?.type === "opaqueredirect" || answer?.status === 403) location.reload();
    return answer;
  }
  function make(html) {
    const holder = document.createElement("template");
    // Nội dung do máy chủ EveSystem dựng, chữ người dùng nhập đã được mã hoá an toàn.
    holder.innerHTML = html;
    return holder.content.querySelector(".rb-row");
  }
  function plain(said, problem = "") {
    const row = make('<article class="rb-row"><p class="rb-me"></p><div class="rb-eve"><p class="rb-dots"><i></i><i></i><i></i></p></div></article>');
    row.querySelector(".rb-me").textContent = said;
    if (problem) wrong(row, problem);
    return row;
  }
  function wrong(row, problem) {
    const eve = row.querySelector(".rb-eve");
    eve.classList.add("is-wrong");
    eve.textContent = problem;
  }
  const mood = () => bot.classList.toggle("is-busy", isAsking || Boolean(box.querySelector("[data-busy]")));
  // Đưa câu mới nhất lên gần đầu khung để đọc từ dòng đầu.
  const reach = (row) => {
    const list = talk();
    list.scrollTop += row.getBoundingClientRect().top - list.getBoundingClientRect().top - 8;
  };

  function put(html, instead) {
    const row = make(html);
    if (!row) return null;
    // Bấm lại cùng một nút thì câu cũ được thay, danh sách không dài mãi.
    for (const old of talk().querySelectorAll("[data-key]")) {
      if (old !== instead && old.dataset.key === row.dataset.key) old.remove();
    }
    if (instead) instead.replaceWith(row);
    else talk().append(row);
    follow(row);
    mood();
    return row;
  }
  // Trợ lý đang trả lời thì hỏi lại tới khi xong.
  function follow(row) {
    const url = row.querySelector("[data-busy]")?.dataset.busy;
    if (!url) return;
    setTimeout(async () => {
      if (!row.isConnected || !isOpen()) return;
      const answer = await send(url);
      if (!row.isConnected) return;
      if (answer?.ok) {
        const list = talk();
        const isAtEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
        put(await answer.text(), row);
        if (isAtEnd) list.scrollTop = list.scrollHeight;
      } else if (answer?.status === 404) {
        row.remove();
        mood();
      } else follow(row);
    }, AGAIN);
  }

  async function say(fields, said) {
    if (isAsking) return false;
    isAsking = true;
    const row = plain(said);
    talk().append(row);
    reach(row);
    mood();
    const answer = await send(`${bot.dataset.url}/noi`, { ...fields, trang: location.pathname });
    isAsking = false;
    if (answer?.status === 200) {
      const now = put(await answer.text(), row);
      reach(now);
      now.querySelector("[data-rb-form] input:not([type=hidden])")?.focus({ preventScroll: true });
      return true;
    }
    // Chưa gửi được: 422 là máy chủ nói rõ vì sao.
    const text = answer?.status === 422 ? make(await answer.text()).textContent.trim() : "Chưa gửi được, kiểm tra kết nối rồi thử lại.";
    wrong(row, text);
    mood();
    return false;
  }

  function name() {
    // Trang đang mở, để biết trợ lý hiểu "thiết bị này" là thiết bị nào.
    const here = document.querySelector(".page-head h1")?.textContent.trim();
    box.querySelector("[data-rb-here]").textContent = here ? `Đang xem: ${here}` : "";
  }
  async function open() {
    if (isOpen()) return;
    button.setAttribute("aria-expanded", "true");
    const answer = await send(bot.dataset.url);
    if (!answer?.ok) {
      button.setAttribute("aria-expanded", "false");
      return;
    }
    box.innerHTML = await answer.text();
    box.hidden = false;
    name();
    const rows = talk().querySelectorAll(".rb-row");
    for (const row of rows) follow(row);
    if (rows.length > 1) reach(rows[rows.length - 1]);
    face();
    mood();
    if (matchMedia("(pointer: fine)").matches) box.querySelector(".rb-form textarea").focus({ preventScroll: true });
    else talk().focus({ preventScroll: true });
  }
  function close() {
    if (!isOpen()) return;
    box.hidden = true;
    box.replaceChildren();
    button.setAttribute("aria-expanded", "false");
    face();
    mood();
    button.focus({ preventScroll: true });
  }

  button.addEventListener("click", () => (isOpen() ? close() : open()));
  bot.addEventListener("keydown", (event) => event.key === "Escape" && close());
  box.addEventListener("click", async (event) => {
    const at = (name) => event.target.closest(`[data-rb-${name}]`);
    if (at("close")) return close();
    if (at("wide")) {
      const isWide = box.classList.toggle("is-wide");
      at("wide").setAttribute("aria-pressed", String(isWide));
      return face();
    }
    if (at("new")) {
      if ((await send(`${bot.dataset.url}/moi`, {}))?.ok) {
        close();
        open();
      }
      return;
    }
    const quick = at("say");
    if (quick) return say({ nut: quick.dataset.rbSay, them: quick.dataset.rbMore ?? "" }, quick.textContent.trim());
    const change = at("do");
    if (change) {
      const answer = await send(change.dataset.rbDo, { lam: change.value });
      if (answer?.ok) put(await answer.text(), change.closest(".rb-row"));
    }
  });
  box.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    if (form.matches("[data-rb-form]")) {
      const row = form.closest(".rb-row");
      const { nut, them } = Object.fromEntries(new FormData(form));
      if (!them.trim()) return;
      if (await say({ nut, them }, them)) if (row.isConnected && nut === "them-viec") row.remove();
      return;
    }
    const text = form.elements.text.value.trim();
    if (!text || isAsking) return;
    form.elements.text.value = "";
    // Chưa gửi được thì trả lại chữ để sửa, không phải gõ lại.
    if (!(await say({ text }, text)) && !form.elements.text.value) form.elements.text.value = text;
  });
  box.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing || !event.target.matches(".rb-form textarea")) return;
    event.preventDefault();
    event.target.form.requestSubmit();
  });
})();
