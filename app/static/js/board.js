"use strict";

// Sửa bố cục trang Tổng quan: kéo thả bằng GridStack, mỗi ô có đủ nút bấm thay cho kéo thả.
(() => {
  const form = document.getElementById("form-bo-cuc");
  const store = document.getElementById("kho-an");
  const hiddenCard = document.getElementById("dang-an");
  const hiddenList = hiddenCard.querySelector("ul");
  const said = document.getElementById("bo-cuc-bao");
  const removed = new Set();
  let dirty = false;

  // Chiều cao, khoảng cách khớp với .board trong eve.css: 76 + 20.
  const grid = GridStack.init({
    column: 12,
    cellHeight: 96,
    margin: 10,
    float: false,
    animate: !matchMedia("(prefers-reduced-motion: reduce)").matches,
    draggable: { handle: "h2, .tools" },
    resizable: { handles: "se" },
  });
  const nodeOf = (item) => item.gridstackNode;
  const say = (text) => (said.textContent = text);
  const title = (item) => item.dataset.title;

  // Ô nằm sát trên hoặc sát dưới, có chung cột.
  function neighbour(node, below) {
    const near = grid.engine.nodes.filter(
      (other) =>
        other !== node &&
        other.x < node.x + node.w &&
        node.x < other.x + other.w &&
        (below ? other.y >= node.y + node.h : other.y + other.h <= node.y),
    );
    near.sort((a, b) => (below ? a.y - b.y : b.y - a.y));
    return near[0];
  }

  const place = (node) => `cột ${node.x + 1}, hàng ${node.y + 1}, rộng ${node.w}, cao ${node.h}`;
  const moves = {
    left: (item, node) => node.x > 0 && grid.update(item, { x: node.x - 1 }),
    right: (item, node) => node.x + node.w < 12 && grid.update(item, { x: node.x + 1 }),
    wide: (item, node) => {
      if (node.x + node.w < 12) grid.update(item, { w: node.w + 1 });
      else if (node.x > 0) grid.update(item, { x: node.x - 1, w: node.w + 1 });
    },
    thin: (item, node) => node.w > (node.minW || 1) && grid.update(item, { w: node.w - 1 }),
    tall: (item, node) => node.h < 12 && grid.update(item, { h: node.h + 1 }),
    short: (item, node) => node.h > (node.minH || 1) && grid.update(item, { h: node.h - 1 }),
    up: (item, node) => {
      const other = neighbour(node, false);
      if (other) grid.update(item, { y: other.y });
    },
    down: (item, node) => {
      const other = neighbour(node, true);
      if (other) grid.update(other.el, { y: node.y });
    },
    hide,
  };

  function hide(item) {
    const row = document.getElementById("dong-an").content.cloneNode(true).firstElementChild;
    row.dataset.row = item.dataset.id;
    row.querySelector("strong").textContent = title(item);
    hiddenList.append(row);
    hiddenCard.hidden = false;
    const { x, y, w, h } = nodeOf(item);
    grid.removeWidget(item, false);
    store.append(item);
    for (const [name, value] of Object.entries({ x, y, w, h })) item.setAttribute(`gs-${name}`, value);
    row.querySelector("[data-show]").focus();
  }

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-move]");
    if (button) {
      const item = button.closest(".grid-stack-item");
      const before = place(nodeOf(item));
      moves[button.dataset.move](item, nodeOf(item));
      dirty = true;
      if (button.dataset.move === "hide") return say(`Đã ẩn ${title(item)}`);
      const after = place(nodeOf(item));
      say(after === before ? `${title(item)} không đi xa hơn được` : `${title(item)}: ${after}`);
      return button.focus();
    }
    const action = event.target.closest("[data-show], [data-remove]");
    if (!action) return;
    const row = action.closest("[data-row]");
    const item = store.querySelector(`[data-id="${row.dataset.row}"]`);
    dirty = true;
    if (action.matches("[data-show]")) {
      const size = { w: Number(item.getAttribute("gs-w")), h: Number(item.getAttribute("gs-h")) };
      const bottom = grid.getRow();
      document.querySelector(".grid-stack").append(item);
      for (const name of ["x", "y"]) item.removeAttribute(`gs-${name}`);
      grid.makeWidget(item, { x: 0, y: bottom, ...size });
      say(`Đã hiện lại ${title(item)} ở cuối trang`);
      item.scrollIntoView({ block: "center" });
      item.querySelector("[data-move]").focus({ preventScroll: true });
    } else {
      removed.add(row.dataset.row);
      say(`Đã bỏ ${title(item)}`);
    }
    row.remove();
    hiddenCard.hidden = !hiddenList.children.length;
  });
  grid.on("change", () => (dirty = true));

  form.addEventListener(
    "submit",
    () => {
      const rows = grid.engine.nodes.map(({ el, x, y, w, h }) => ({ id: Number(el.dataset.id), x, y, w, h }));
      for (const item of store.children) {
        const read = (name) => Number(item.getAttribute(`gs-${name}`)) || 0;
        const id = item.dataset.id;
        rows.push({
          id: Number(id),
          x: read("x"),
          y: read("y"),
          w: read("w"),
          h: read("h"),
          hidden: true,
          removed: removed.has(id),
        });
      }
      form.elements["bo-cuc"].value = JSON.stringify(rows);
      dirty = false;
    },
    true,
  );
  addEventListener("beforeunload", (event) => dirty && event.preventDefault());
})();
