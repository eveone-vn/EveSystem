"use strict";

// Vẽ sơ đồ bằng Cytoscape. Mỗi ô là một tấm hình vẽ bằng canvas để dùng đúng phông chữ, màu của
// EveSystem, nhờ vậy ảnh tải về giống hệt sơ đồ trên màn hình.
(() => {
  const form = document.getElementById("form-so-do");
  if (!form) return;
  const stage = document.getElementById("so-do");
  const rack = document.getElementById("so-do-rack");
  const source = document.getElementById("so-do-du-lieu");
  const graph = source ? JSON.parse(source.textContent) : null;
  const isTree = /^(mang|may-chu|de-xuat)-/.test(form.elements["so-do"].value);
  const said = document.getElementById("so-do-bao");
  const say = (text) => (said.textContent = text);
  const FONT = 'Inter, "Segoe UI", system-ui, Roboto, Arial, sans-serif';
  const SHARP = 2;
  const READABLE = 0.55;
  const SAME_ROW = 40;
  // Ảnh quá lớn thì trình duyệt không vẽ được, máy chủ cũng không nhận.
  const MAX_PIXELS = 20_000_000;
  const WIRES = { copper: "wire-copper", fiber: "wire-fiber" };
  const TONES = { ok: "ok", warning: "warn", danger: "danger", primary: "primary", neutral: "neutral" };

  // Ảnh, PDF tải về luôn dùng bảng màu này trên nền sáng, in ra giấy không tốn mực.
  function onPaper(box) {
    box.dataset.mau = "eve-blue";
    box.dataset.nen = "sang";
  }

  // Màu nằm trong mau.css. Canvas chỉ hiểu màu đã tính xong.
  function palette(paper) {
    const probe = document.createElement("span");
    probe.hidden = true;
    if (paper) onPaper(probe);
    document.body.append(probe);
    const colors = {};
    const names = "text muted surface border control primary link ok warn danger neutral primary-soft warn-fill wire-copper wire-fiber";
    for (const name of [...names.split(" "), ...Object.values(TONES).map((tone) => `${tone}-soft`)]) {
      probe.style.color = `var(--${name})`;
      colors[name] = getComputedStyle(probe).color;
    }
    probe.remove();
    // Chữ, viền nhấn dùng màu liên kết, màu nút của vài bảng màu quá sáng để làm chữ.
    colors.primary = colors.link;
    return colors;
  }

  const pictures = new Map();
  function iconPicture(name, color) {
    const key = `${name} ${color}`;
    if (!pictures.has(key)) {
      const svg = document.querySelector(`#so-do-hinh [data-icon="${name}"] svg`).cloneNode(true);
      const looks = {
        xmlns: "http://www.w3.org/2000/svg",
        width: 48,
        height: 48,
        fill: "none",
        stroke: color,
        "stroke-width": 1.8,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
      };
      for (const [attribute, value] of Object.entries(looks)) svg.setAttribute(attribute, value);
      // Hình rời không đọc được eve.css nên ghi thẳng màu của phần tô.
      const fill = svg.querySelector(".f");
      for (const [attribute, value] of Object.entries({ fill: color, "fill-opacity": 0.22, stroke: "none" }))
        fill?.setAttribute(attribute, value);
      const image = new Image();
      image.src = `data:image/svg+xml,${encodeURIComponent(svg.outerHTML)}`;
      pictures.set(key, image.decode().then(() => image));
    }
    return pictures.get(key);
  }

  function clip(ctx, text, width) {
    if (ctx.measureText(text).width <= width) return text;
    let end = text.length;
    while (end && ctx.measureText(`${text.slice(0, end)}…`).width > width) end -= 1;
    return `${text.slice(0, end).trimEnd()}…`;
  }

  const SIGNS = { ok: "ok", warning: "warn", danger: "bad" };

  async function card(node, colors) {
    const canvas = document.createElement("canvas");
    canvas.width = node.w * SHARP;
    canvas.height = node.h * SHARP;
    const ctx = canvas.getContext("2d");
    ctx.scale(SHARP, SHARP);
    const tone = TONES[node.tone];
    const level = TONES[node.level];
    const loud = node.level === "danger" || node.level === "warning";
    const ink = tone ? colors[tone] : colors.link;
    const mark = level === "warn" ? colors["warn-fill"] : colors[level];
    const [icon, sign] = await Promise.all([
      iconPicture(node.icon, loud ? colors[level] : ink),
      SIGNS[node.level] ? iconPicture(SIGNS[node.level], colors[level]) : null,
    ]);
    ctx.beginPath();
    ctx.roundRect(1, 1, node.w - 2, node.h - 2, 10);
    ctx.fillStyle = tone ? colors[`${tone}-soft`] : colors.surface;
    ctx.fill();
    ctx.lineWidth = loud ? 2 : 1.4;
    ctx.strokeStyle = tone ? colors[tone] : loud ? mark : colors.control;
    ctx.stroke();
    // Vạch bên trái theo tình trạng, đứng xa vẫn thấy ô nào có chuyện.
    ctx.beginPath();
    ctx.roundRect(7, 14, 4, node.h - 28, 2);
    ctx.fillStyle = level ? mark : tone ? colors[tone] : colors.control;
    ctx.fill();
    const box = 40;
    ctx.beginPath();
    ctx.roundRect(19, (node.h - box) / 2, box, box, 8);
    ctx.fillStyle = loud ? colors[`${level}-soft`] : tone ? colors.surface : colors["primary-soft"];
    ctx.fill();
    ctx.drawImage(icon, 27, node.h / 2 - 12, 24, 24);
    const rows = node.lines.length + 1 + (node.state ? 1 : 0);
    const [line, left] = [21, 69];
    const room = node.w - left - 12;
    let y = (node.h - rows * line) / 2 + line / 2;
    ctx.textBaseline = "middle";
    ctx.font = `600 16px ${FONT}`;
    ctx.fillStyle = tone ? colors[tone] : colors.text;
    ctx.fillText(clip(ctx, node.title, room), left, y);
    ctx.font = `400 14px ${FONT}`;
    ctx.fillStyle = tone ? colors.text : colors.muted;
    for (const text of node.lines) {
      y += line;
      ctx.fillText(clip(ctx, text, room), left, y);
    }
    if (node.state) {
      y += line;
      ctx.font = `600 14px ${FONT}`;
      ctx.fillStyle = level ? colors[level] : colors.muted;
      if (sign) ctx.drawImage(sign, left, y - 8, 16, 16);
      ctx.fillText(clip(ctx, node.state, room - (sign ? 21 : 0)), left + (sign ? 21 : 0), y);
    }
    return canvas.toDataURL();
  }

  function looks(colors) {
    // Dây có chuyện thì theo màu tình trạng, còn lại theo màu vỏ dây.
    const line = (name) => (edge) => colors[TONES[edge.data("level")] || name];
    const cover = (edge) => colors[TONES[edge.data("level")] || WIRES[edge.data("wire")] || "control"];
    return [
      {
        selector: "node",
        style: {
          shape: "round-rectangle",
          "corner-radius": 10,
          width: "data(w)",
          height: "data(h)",
          "background-opacity": 0,
          "background-image": "data(picture)",
          "background-width": "100%",
          "background-height": "100%",
          "overlay-opacity": 0,
        },
      },
      {
        selector: "node:selected",
        style: { "border-width": 3, "border-color": colors.primary, "border-position": "outside" },
      },
      {
        selector: "edge",
        style: {
          width: (edge) => (edge.data("wire") === "fiber" ? 3.5 : 2.5),
          "line-color": cover,
          "curve-style": isTree ? "taxi" : "bezier",
          "taxi-direction": "vertical",
          "taxi-turn": "50%",
          "control-point-step-size": 60,
          // Sơ đồ dạng cây: chữ nằm sát ô phía dưới để tên cổng của các dây cạnh nhau không đè nhau.
          [isTree ? "target-label" : "label"]: "data(label)",
          "target-text-offset": 24,
          "text-wrap": "ellipsis",
          "text-max-width": 190,
          "font-family": FONT,
          "font-size": 14,
          "font-weight": 400,
          color: line("muted"),
          "text-background-color": colors.surface,
          "text-background-opacity": 1,
          "text-background-padding": 4,
          "min-zoomed-font-size": 7,
          "overlay-opacity": 0,
          events: "no",
        },
      },
      { selector: "edge[wire = 'vpn'], edge[wire = 'internet']", style: { "line-style": "dashed", "line-dash-pattern": [9, 5] } },
      { selector: "edge[wire = 'wireless']", style: { "line-style": "dotted" } },
      { selector: "edge[?dash]", style: { "line-style": "dashed", "line-dash-pattern": [4, 5] } },
      {
        // Hai ô cùng hàng, hoặc dây mới là gợi ý: đi vòng cung để không nằm dưới ô, không đè dây có sẵn.
        selector: "edge[?arc]",
        style: {
          "curve-style": "unbundled-bezier",
          "control-point-distances": (edge) => {
            const [from, to] = [edge.source().position(), edge.target().position()];
            return Math.abs(from.y - to.y) < SAME_ROW ? 150 : 420;
          },
          "control-point-weights": 0.5,
          "source-endpoint": "outside-to-node",
          "target-endpoint": "outside-to-node",
          "target-label": "",
          label: "data(label)",
        },
      },
      {
        selector: "edge[?arrow]",
        style: { "target-arrow-shape": "triangle", "target-arrow-color": line("control"), "arrow-scale": 1.4 },
      },
    ];
  }

  // Đầu dây tính từ ô phía trên xuống ô phía dưới, chữ hai cổng đảo theo.
  function wire({ a, b, ...edge }, height) {
    const flip = isTree && height[a] > height[b];
    const label = flip ? edge.label.split(" – ").reverse().join(" – ") : edge.label;
    const arc = isTree && (edge.suggested || Math.abs(height[a] - height[b]) < SAME_ROW);
    return { data: { ...edge, label, arc, source: flip ? b : a, target: flip ? a : b } };
  }

  async function build(container, colors, positions) {
    await Promise.all([document.fonts.load(`600 16px ${FONT}`, "Ađ"), document.fonts.load(`400 14px ${FONT}`, "Ađ")]);
    const cards = await Promise.all(graph.nodes.map((node) => card(node, colors)));
    const height = Object.fromEntries(
      graph.nodes.map((node) => [node.id, positions?.[node.id]?.y ?? node.y]),
    );
    return cytoscape({
      container,
      elements: {
        nodes: graph.nodes.map((node, index) => ({
          data: { ...node, picture: cards[index] },
          position: positions?.[node.id] ?? { x: node.x, y: node.y },
        })),
        edges: graph.edges.map((edge) => wire(edge, height)),
      },
      layout: { name: "preset" },
      style: looks(colors),
      minZoom: 0.1,
      maxZoom: 2,
      userZoomingEnabled: false,
      autoungrabify: true,
      boxSelectionEnabled: false,
      selectionType: "single",
    });
  }

  // ---- Phần hiện trên trang

  let cy = null;
  const picker = document.getElementById("chon-o");
  const editButton = document.querySelector("[data-edit]");

  function show(id) {
    if (picker) picker.value = id;
    const panels = [...document.querySelectorAll(".map-panel")];
    const found = panels.find((panel) => panel.dataset.node === id);
    for (const panel of panels) panel.hidden = panel !== (found || panels.find((item) => !item.dataset.node));
  }

  function choose(id, scroll) {
    cy.nodes().unselect();
    const node = cy.getElementById(id);
    node.select();
    show(id);
    const { x1, x2, y1, y2 } = cy.extent();
    const { x, y } = node.position();
    if (scroll && (x < x1 || x > x2 || y < y1 || y > y2)) cy.center(node);
  }

  function fit() {
    cy.resize();
    cy.fit(undefined, 24);
    if (cy.zoom() > 1) {
      cy.zoom(1);
      cy.center();
    }
  }

  // Mở trang thì chữ phải đọc được: sơ đồ lớn, màn hình nhỏ thì bắt đầu ở thiết bị cửa ngõ.
  function open(first) {
    fit();
    if (cy.zoom() >= READABLE) return;
    cy.zoom(READABLE);
    cy.center(cy.getElementById(first));
    // Còn hình khuất ở bên này thì không để trống ở bên kia.
    const { x1, x2 } = cy.elements().renderedBoundingBox();
    const right = cy.width() - 24 - x2;
    const left = 24 - x1;
    const x = right > 0 ? Math.max(0, Math.min(right, left)) : Math.min(0, Math.max(right, left));
    cy.panBy({ x, y: -cy.height() / 4 });
  }

  async function post(url, data) {
    const answer = await fetch(url, { method: "POST", body: data });
    // Hết phiên thì máy chủ chuyển sang trang đăng nhập.
    if (answer.redirected) throw new Error("Phiên đăng nhập đã hết. Tải lại trang rồi đăng nhập.");
    return answer;
  }

  const changed = new Set();
  let timer = 0;
  function moved(node) {
    changed.add(node.id());
    clearTimeout(timer);
    timer = setTimeout(save, 600);
  }

  async function save() {
    const data = new FormData(form);
    // Kéo một ô thì ghi chỗ của mọi ô, tránh việc ô khác tự xếp lại ở lần mở sau.
    const rows = cy.nodes().map((node) => ({ id: node.id(), ...node.position() }));
    data.append("cho", JSON.stringify(rows));
    changed.clear();
    try {
      const answer = await post(form.dataset.save, data);
      if (!answer.ok) throw new Error("Chưa lưu được vị trí. Kiểm tra mạng rồi kéo lại.");
      say("Đã lưu vị trí");
    } catch (error) {
      fail(error);
    }
  }

  function fail(error) {
    const box = document.getElementById("loi-gui");
    box.textContent = error instanceof TypeError ? "Không kết nối được EveSystem. Thử lại sau." : error.message;
    box.hidden = false;
  }

  const STEPS = { left: [-20, 0], right: [20, 0], up: [0, -20], down: [0, 20] };

  function listen() {
    cy.on("tap", "node", (event) => choose(event.target.id()));
    cy.on("dbltap", "node", (event) => {
      if (graph.key === "lien-dia-diem" && cy.autoungrabify()) {
        document.querySelector(`.map-panel[data-node="${event.target.id()}"] a`)?.click();
      }
    });
    cy.on("dragfree", "node", (event) => moved(event.target));
    picker.addEventListener("change", () => choose(picker.value, true));
    document.addEventListener("click", (event) => {
      const button = event.target.closest("[data-zoom], [data-go], [data-edit], [data-reset]");
      if (!button) return;
      if (button.dataset.zoom === "fit") return fit();
      if (button.dataset.zoom) {
        const level = cy.zoom() * (button.dataset.zoom === "in" ? 1.3 : 1 / 1.3);
        return cy.zoom({ level, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
      }
      if (button.dataset.go) {
        const node = cy.getElementById(picker.value);
        const [x, y] = STEPS[button.dataset.go];
        node.shift({ x, y });
        moved(node);
        return say(`Đã di chuyển ${node.data("title")}`);
      }
      if (button.matches("[data-reset]")) {
        const data = new FormData(form);
        data.append("cho", "[]");
        clearTimeout(timer);
        return post(form.dataset.save, data).then(() => location.reload(), fail);
      }
      const editing = cy.autoungrabify();
      cy.autoungrabify(!editing);
      button.setAttribute("aria-pressed", editing);
      button.textContent = editing ? "Xong bố cục" : "Chỉnh bố cục";
      document.getElementById("chinh-bo-cuc").hidden = !editing;
      stage.closest(".map").toggleAttribute("data-editing", editing);
    });
    addEventListener("beforeunload", (event) => changed.size && event.preventDefault());
    // Đổi nền sáng, tối thì vẽ lại theo màu mới.
    document.addEventListener("eve:look", async () => {
      const colors = palette();
      const cards = await Promise.all(graph.nodes.map((node) => card(node, colors)));
      graph.nodes.forEach((node, index) => cy.getElementById(node.id).data("picture", cards[index]));
      cy.style(looks(colors));
    });
  }

  async function start() {
    cy = await build(stage, palette());
    const first = graph.start || graph.nodes[0].id;
    open(first);
    document.querySelector(".map-zoom").hidden = false;
    if (editButton) editButton.hidden = false;
    listen();
    choose(first);
    stage.dataset.ready = "1";
  }

  // ---- Tải ảnh, PDF.

  async function drawGraph() {
    const holder = document.createElement("div");
    holder.className = "map-paper";
    document.body.append(holder);
    const colors = palette(true);
    const positions = cy && Object.fromEntries(cy.nodes().map((node) => [node.id(), node.position()]));
    const copy = await build(holder, colors, positions);
    try {
      const box = copy.elements().boundingBox();
      const scale = Math.min(SHARP, Math.sqrt(MAX_PIXELS / (box.w * box.h)), 12000 / Math.max(box.w, box.h));
      // Ảnh của từng ô nạp xong thì mới vẽ, vẽ sớm sẽ ra ô trống.
      await new Promise((done) => setTimeout(done, 150));
      return await copy.png({ output: "blob-promise", full: true, scale, bg: colors.surface });
    } finally {
      copy.destroy();
      holder.remove();
    }
  }

  async function drawRack() {
    const svg = rack.cloneNode(true);
    const holder = document.createElement("div");
    onPaper(holder);
    holder.className = "map-paper";
    holder.append(svg);
    document.body.append(holder);
    // Hình rời không đọc được eve.css nên chép màu, cỡ chữ vào từng phần tử.
    for (const item of svg.querySelectorAll("rect, circle, text")) {
      const style = getComputedStyle(item);
      const kept = ["fill", "stroke", "stroke-width", "font-size", "font-weight", "font-family"];
      for (const name of kept) item.setAttribute(name, style.getPropertyValue(name));
    }
    holder.remove();
    const { width, height } = rack.viewBox.baseVal;
    svg.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    svg.setAttribute("width", width * SHARP);
    svg.setAttribute("height", height * SHARP);
    const image = new Image();
    image.src = `data:image/svg+xml,${encodeURIComponent(svg.outerHTML)}`;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = (width + 40) * SHARP;
    canvas.height = (height + 40) * SHARP;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 20 * SHARP, 20 * SHARP);
    return new Promise((done) => canvas.toBlob(done, "image/png"));
  }

  async function toJpeg(blob) {
    const image = await createImageBitmap(blob);
    const canvas = document.createElement("canvas");
    canvas.width = image.width;
    canvas.height = image.height;
    canvas.getContext("2d").drawImage(image, 0, 0);
    return new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.9));
  }

  function download(blob, name) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
  }

  for (const button of document.querySelectorAll("[data-export]")) {
    button.hidden = false;
    button.addEventListener("click", async () => {
      button.disabled = true;
      say("Đang tạo file");
      try {
        const picture = await (rack ? drawRack() : drawGraph());
        const key = form.elements["so-do"].value;
        if (button.dataset.export === "png") {
          download(picture, `so-do-${key}.png`);
        } else {
          const data = new FormData(form);
          data.append("anh", await toJpeg(picture), "so-do.jpg");
          const answer = await post(form.dataset.pdf, data);
          if (!answer.ok) throw new Error("Chưa tạo được PDF. Thử lại sau.");
          download(await answer.blob(), `so-do-${key}.pdf`);
        }
        say("Đã tải file về");
      } catch (error) {
        fail(error);
      } finally {
        button.disabled = false;
      }
    });
  }

  if (stage && graph) start().catch(fail);
})();
