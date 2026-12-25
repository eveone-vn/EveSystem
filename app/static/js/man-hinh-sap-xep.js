"use strict";

// Trang sắp xếp khối của màn hình giám sát: kéo, đổi cỡ, đổi chỗ trên lưới 8 x 6.
(() => {
  const COLUMNS = 8;
  const ROWS = 6;
  const WIDTH = 1920;
  const HEIGHT = 1080;
  const FIXED = "canh-bao";
  const UNDO = 50;
  const START = 6;

  const read = (id) => JSON.parse(document.getElementById(id).textContent);
  const kinds = Object.fromEntries(read("khoi-loai").map((kind) => [kind.id, kind]));
  const presets = Object.fromEntries(read("khoi-mau").map((preset) => [preset.id, preset]));
  const form = document.getElementById("man-hinh-form");
  const field = form.elements.layout;
  const holder = document.querySelector(".wall-holder");
  const frame = holder.querySelector(".wall");
  const grid = frame.querySelector(".w-grid-area");
  const part = (name) => document.querySelector(`[data-edit=${name}]`);
  const say = (text) => {
    part("say").textContent = text;
  };

  let layout = JSON.parse(field.value);
  let saved = field.value;
  let chosen = "";
  let drag = null;
  const undo = [];
  const pages = new Map();

  // Lưới

  const touches = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
  const isInside = (b) => b.x >= 0 && b.y >= 0 && b.x + b.w <= COLUMNS && b.y + b.h <= ROWS;
  const fits = (rows, b) => isInside(b) && !rows.some((row) => row.id !== b.id && touches(row, b));
  const area = ({ w, h }) => w * h;

  // Chỗ trống gần nhất vừa đúng cỡ w x h.
  function nearest(rows, b, w, h) {
    let found = null;
    let best = Infinity;
    for (let y = 0; y <= ROWS - h; y += 1) {
      for (let x = 0; x <= COLUMNS - w; x += 1) {
        const far = Math.abs(x - b.x) + Math.abs(y - b.y);
        if (far < best && fits(rows, { ...b, x, y, w, h })) {
          found = { ...b, x, y, w, h };
          best = far;
        }
      }
    }
    return found;
  }
  // Giữ cỡ cũ nếu còn chỗ, không thì thu nhỏ dần tới cỡ nhỏ nhất.
  function place(rows, b) {
    const [least, low] = kinds[b.id].least;
    const sizes = [];
    for (let w = b.w; w >= least; w -= 1) for (let h = b.h; h >= low; h -= 1) sizes.push({ w, h });
    sizes.sort((a, c) => area(c) - area(a));
    for (const { w, h } of sizes) {
      const found = nearest(rows, b, w, h);
      if (found) return found;
    }
    return null;
  }
  // Đặt khối vào chỗ mới. Khối bị đè đổi chỗ hoặc dời sang chỗ trống, hết chỗ thì trả về null.
  function put(rows, b) {
    if (!isInside(b)) return null;
    const before = rows.find((row) => row.id === b.id);
    const others = rows.filter((row) => row.id !== b.id);
    const hit = others.filter((row) => touches(row, b));
    if (hit.some((row) => row.id === FIXED)) return null;
    const result = [...others.filter((row) => !hit.includes(row)), b];
    for (const row of hit.sort((a, c) => area(c) - area(a))) {
      const swapped = before && hit.length === 1 ? { ...row, x: before.x, y: before.y } : row;
      const spot = fits(result, swapped) ? swapped : place(result, swapped);
      if (!spot) return null;
      result.push(spot);
    }
    return result;
  }
  function fill(rows) {
    const result = rows.map((row) => ({ ...row }));
    for (let grown = true; grown; ) {
      grown = false;
      for (const b of [...result].sort((a, c) => area(a) - area(c))) {
        const [wide, tall] = kinds[b.id].most;
        const next = [
          { ...b, w: b.w + 1 },
          { ...b, h: b.h + 1 },
          { ...b, x: b.x - 1, w: b.w + 1 },
          { ...b, y: b.y - 1, h: b.h + 1 },
        ].find((row) => row.w <= wide && row.h <= tall && fits(result, row));
        if (next) {
          Object.assign(b, next);
          grown = true;
        }
      }
    }
    return result;
  }

  // Vẽ

  let scale = 1;
  function fit() {
    scale = holder.clientWidth / WIDTH;
    holder.style.height = `${HEIGHT * scale}px`;
    frame.style.transform = `scale(${scale})`;
    // Viền chọn, góc kéo giữ đúng cỡ dễ bấm dù khung đang thu nhỏ.
    frame.style.setProperty("--k", 1 / scale);
  }

  async function show(block, { id, w, h }) {
    const wanted = `${id}:${w}x${h}`;
    if (block.dataset.size === wanted) return;
    block.dataset.size = wanted;
    const body = block.firstElementChild;
    if (!pages.has(wanted)) {
      const url = new URL(holder.dataset.block.replace("KHOI", id), location.origin);
      url.searchParams.set("w", w);
      url.searchParams.set("h", h);
      if (form.elements.site.value) url.searchParams.set("dia-diem", form.elements.site.value);
      const answer = await fetch(url, { redirect: "manual" }).catch(() => null);
      if (answer?.ok) pages.set(wanted, await answer.text());
    }
    if (block.dataset.size !== wanted) return;
    // Nội dung do máy chủ EveSystem dựng, tên thiết bị đã được mã hoá an toàn.
    body.innerHTML = pages.get(wanted) ?? "";
    if (!pages.has(wanted)) body.append(Object.assign(document.createElement("h2"), { textContent: kinds[id].title }));
  }

  function draw() {
    const seen = new Set();
    for (const row of layout) {
      const { id, x, y, w, h } = row;
      seen.add(id);
      let block = grid.querySelector(`[data-id="${id}"]`);
      if (!block) {
        block = document.createElement("div");
        block.className = "w-block";
        block.dataset.id = id;
        block.tabIndex = 0;
        block.setAttribute("role", "button");
        const inside = document.createElement("div");
        inside.className = "w-inside";
        inside.inert = true;
        block.append(inside);
        if (id !== FIXED) block.append(Object.assign(document.createElement("span"), { className: "w-corner" }));
        grid.append(block);
      }
      block.style.gridArea = `${y + 1} / ${x + 1} / span ${h} / span ${w}`;
      block.setAttribute("aria-label", `${kinds[id].title}, cột ${x + 1}, hàng ${y + 1}, rộng ${w}, cao ${h}`);
      block.setAttribute("aria-pressed", id === chosen);
      block.classList.toggle("is-chosen", id === chosen);
      show(block, row);
    }
    for (const block of grid.querySelectorAll(".w-block")) if (!seen.has(block.dataset.id)) block.remove();
    field.value = JSON.stringify(layout);
    const isChanged = field.value !== saved;
    part("undo").disabled = !undo.length;
    part("state").hidden = !isChanged;
    for (const button of document.querySelectorAll("[data-add]")) {
      const isUsed = layout.some((row) => row.id === button.dataset.add);
      button.setAttribute("aria-pressed", isUsed);
    }
    drawBar();
  }

  function drawBar() {
    const row = layout.find(({ id }) => id === chosen);
    const left = COLUMNS * ROWS - layout.reduce((sum, item) => sum + area(item), 0);
    part("left").textContent = left ? `Còn trống ${left} trên ${COLUMNS * ROWS} ô` : "Đã kín màn hình";
    part("fill").disabled = !left;
    part("bar").toggleAttribute("data-none", !row);
    part("name").textContent = row ? `${kinds[row.id].title}: ${row.w} x ${row.h} ô` : "Bấm vào một khối để đổi cỡ, đổi chỗ, bỏ khối.";
    if (!row) return;
    const { least, most } = kinds[row.id];
    const isFixed = row.id === FIXED;
    for (const button of part("bar").querySelectorAll("[data-size]")) {
      const [side, step] = button.dataset.size.split(":");
      const at = side === "w" ? 0 : 1;
      const next = row[side] + Number(step);
      button.disabled = isFixed || next < least[at] || next > most[at];
    }
    for (const button of part("bar").querySelectorAll("[data-move], [data-edit=remove]")) button.disabled = isFixed;
  }

  function change(next, text) {
    if (!next) {
      say("Không đủ chỗ. Thu nhỏ hoặc bỏ bớt khối khác trước.");
      return false;
    }
    undo.push(layout);
    if (undo.length > UNDO) undo.shift();
    layout = next;
    say(text ?? "");
    draw();
    return true;
  }

  // Đổi một cạnh hoặc vị trí. Lớn thêm ở mép phải, mép dưới thì tự lùi vào trong khung.
  function adjust(id, name, step) {
    const row = layout.find((item) => item.id === id);
    if (!row || id === FIXED) return;
    const next = { ...row, [name]: row[name] + step };
    const { least, most } = kinds[id];
    if (next.w < least[0] || next.w > most[0] || next.h < least[1] || next.h > most[1]) {
      say(`Khối này rộng từ ${least[0]} tới ${most[0]} ô, cao từ ${least[1]} tới ${most[1]} ô.`);
      return;
    }
    if (name === "w") next.x = Math.min(next.x, COLUMNS - next.w);
    if (name === "h") next.y = Math.min(next.y, ROWS - next.h);
    if (isInside(next)) change(put(layout, next));
  }

  function add(id, at) {
    chosen = id;
    if (layout.some((row) => row.id === id)) return draw();
    const [w, h] = kinds[id].size;
    const [least, low] = kinds[id].least;
    let next = null;
    if (at) next = put(layout, { id, ...at, w, h }) ?? put(layout, { id, ...at, w: least, h: low });
    else {
      const spot = place(layout, { id, x: 0, y: 0, w, h });
      next = spot && [...layout, spot];
    }
    if (!change(next, `Đã thêm ${kinds[id].title}.`)) {
      chosen = "";
      draw();
    }
  }
  function remove(id) {
    if (id === FIXED || !id) return;
    chosen = "";
    change(layout.filter((row) => row.id !== id), `Đã bỏ ${kinds[id].title}. Bấm Hoàn tác để lấy lại.`);
  }

  // Kéo thả bằng chuột, bút, ngón tay

  const cell = (event) => {
    const box = grid.getBoundingClientRect();
    return { x: ((event.clientX - box.left) / box.width) * COLUMNS, y: ((event.clientY - box.top) / box.height) * ROWS, isIn: event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom };
  };
  const ghost = document.createElement("div");
  ghost.className = "w-ghost";

  function target(event) {
    const { x, y, isIn } = cell(event);
    const { id, row, isResize, from } = drag;
    const { least, most } = kinds[id];
    if (isResize) {
      const w = Math.min(Math.max(Math.round(x - row.x), least[0]), most[0], COLUMNS - row.x);
      const h = Math.min(Math.max(Math.round(y - row.y), least[1]), most[1], ROWS - row.y);
      return { ...row, w, h };
    }
    if (!isIn && !row) return null;
    const [w, h] = row ? [row.w, row.h] : kinds[id].size;
    const at = (value, size, most) => Math.min(Math.max(Math.round(value), 0), most - size);
    return { id, w, h, x: at(x - (row ? from.x - row.x : w / 2), w, COLUMNS), y: at(y - (row ? from.y - row.y : h / 2), h, ROWS) };
  }
  document.addEventListener("pointerdown", (event) => {
    if (event.button) return;
    const block = event.target.closest(".wall-holder [data-id]");
    const item = event.target.closest("[data-add]");
    // Trên điện thoại, kéo ở danh sách khối là để cuộn trang, muốn thêm thì chạm.
    if (!block && (!item || event.pointerType === "touch" || item.ariaPressed === "true")) return;
    const id = block ? block.dataset.id : item.dataset.add;
    const row = block && layout.find((one) => one.id === id);
    drag = { id, row, from: cell(event), isResize: Boolean(event.target.closest(".w-corner")), startX: event.clientX, startY: event.clientY, isOn: false };
  });
  document.addEventListener("pointermove", (event) => {
    if (!drag) return;
    if (!drag.isOn) {
      if (drag.id === FIXED || Math.hypot(event.clientX - drag.startX, event.clientY - drag.startY) < START) return;
      drag.isOn = true;
      document.body.classList.add("is-dragging");
      grid.append(ghost);
    }
    const next = target(event);
    ghost.hidden = !next;
    drag.next = next && put(layout, next);
    if (!next) return;
    ghost.style.gridArea = `${next.y + 1} / ${next.x + 1} / span ${next.h} / span ${next.w}`;
    ghost.classList.toggle("is-wrong", !drag.next);
  });
  function drop(isGivenUp) {
    if (!drag) return;
    const { isOn, next, id } = drag;
    drag = null;
    if (!isOn) return;
    document.body.classList.remove("is-dragging");
    ghost.remove();
    // Thả chuột xong trình duyệt còn gửi thêm một lần bấm, bỏ qua lần đó.
    const skip = (event) => event.stopPropagation();
    addEventListener("click", skip, true);
    setTimeout(() => removeEventListener("click", skip, true));
    if (isGivenUp || next === undefined) return;
    chosen = id;
    change(next);
  }
  addEventListener("pointerup", () => drop(false));
  addEventListener("pointercancel", () => drop(true));

  // Bấm, bàn phím

  document.addEventListener("click", (event) => {
    const block = event.target.closest(".wall-holder [data-id]");
    const item = event.target.closest("[data-add]");
    const size = event.target.closest("[data-size]")?.dataset.size.split(":");
    const move = event.target.closest("[data-move]")?.dataset.move.split(":");
    if (block) {
      chosen = block.dataset.id;
      draw();
    } else if (item) add(item.dataset.add);
    else if (size) adjust(chosen, size[0], Number(size[1]));
    else if (move) adjust(chosen, move[0], Number(move[1]));
  });
  part("remove").addEventListener("click", () => remove(chosen));
  part("fill").addEventListener("click", () => change(fill(layout), "Đã lấp chỗ trống."));
  function back() {
    if (!undo.length) return;
    layout = undo.pop();
    if (!layout.some((row) => row.id === chosen)) chosen = "";
    say("Đã hoàn tác.");
    draw();
  }
  part("undo").addEventListener("click", back);
  part("preset").addEventListener("change", (event) => {
    const preset = presets[event.target.value];
    event.target.value = "";
    if (!preset) return;
    chosen = "";
    change(preset.layout.map((row) => ({ ...row })), `Đã dùng mẫu ${preset.title}. Bấm Hoàn tác để quay lại.`);
  });
  const ARROWS = { ArrowLeft: ["x", -1], ArrowRight: ["x", 1], ArrowUp: ["y", -1], ArrowDown: ["y", 1] };
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "z" && !event.target.closest("input, textarea")) {
      event.preventDefault();
      back();
      return;
    }
    if (event.key === "Escape" && drag?.isOn) return drop(true);
    const block = event.target.closest?.(".wall-holder [data-id]");
    if (!block) return;
    const { id } = block.dataset;
    const arrow = ARROWS[event.key];
    if (!arrow && !["Enter", " ", "Delete"].includes(event.key)) return;
    event.preventDefault();
    if (event.key === "Delete") return remove(id);
    chosen = id;
    if (!arrow) return draw();
    // Giữ Shift thì đổi cỡ, không giữ thì dời chỗ.
    const [side, step] = arrow;
    adjust(id, event.shiftKey ? { x: "w", y: "h" }[side] : side, step);
  });

  form.elements.site.addEventListener("change", () => {
    pages.clear();
    for (const block of grid.querySelectorAll(".w-block")) block.removeAttribute("data-size");
    draw();
  });
  form.addEventListener("submit", () => {
    saved = field.value;
  });
  addEventListener("beforeunload", (event) => field.value !== saved && event.preventDefault());
  new ResizeObserver(fit).observe(holder);
  saved = JSON.stringify(layout);
  fit();
  draw();
})();
