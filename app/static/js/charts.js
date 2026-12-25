"use strict";

// Biểu đồ, số liệu tự làm mới mỗi 60 giây. Máy chủ không tính các lần gọi này là thao tác,
// nên để trang mở cả ngày vẫn tự đăng xuất đúng giờ.
(() => {
  const REFRESH = 60 * 1000;
  const VIETNAM = 7 * 60 * 60;
  const DAY = 24 * 60 * 60;
  const number = (value, digits) =>
    value.toLocaleString("vi-VN", { maximumFractionDigits: digits });

  // Giờ Việt Nam luôn là UTC+7, không phụ thuộc múi giờ của máy đang xem.
  const local = (seconds) => new Date((seconds + VIETNAM) * 1000).toISOString();
  const clockOf = (seconds) => local(seconds).slice(11, 16);
  const dayOf = (seconds) => local(seconds).slice(5, 10).split("-").reverse().join("/");
  const fullTime = (seconds) => `${clockOf(seconds)} ngày ${dayOf(seconds)}`;

  // Màu nằm trong eve.css để đi theo nền sáng, tối. Canvas chỉ hiểu màu đã tính xong.
  const probe = document.createElement("span");
  probe.hidden = true;
  document.body.append(probe);
  const color = (name) => {
    probe.className = `ink-${name}`;
    return getComputedStyle(probe).color;
  };
  const faded = (value, much) => value.replace(/^rgb\((.+)\)$/, `rgba($1, ${much})`);
  // Mảng màu dưới đường nhạt dần xuống đáy để hai đường chồng nhau vẫn đọc được.
  const shade = (ink) => ({ chart }) => {
    const area = chart.chartArea;
    if (!area) return faded(ink, 0.1);
    const fill = chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
    fill.addColorStop(0, faded(ink, 0.34));
    fill.addColorStop(1, faded(ink, 0));
    return fill;
  };

  // Vạch thời gian rơi vào giờ tròn, ngày tròn theo giờ Việt Nam.
  function ticks(first, last) {
    const width = last - first;
    const step = [900, 4 * 3600, DAY, 15 * DAY].find((size) => width / size <= 7) || 15 * DAY;
    const marks = [];
    let mark = Math.ceil((first + VIETNAM) / step) * step - VIETNAM;
    for (; mark <= last; mark += step) marks.push({ value: mark });
    return marks;
  }

  // Đường dóng theo con trỏ, đường ngưỡng nét đứt kèm chữ.
  const guides = {
    id: "guides",
    beforeDatasetsDraw(chart, _, options) {
      const { ctx, chartArea: area, scales } = chart;
      ctx.save();
      ctx.lineWidth = 1;
      ctx.strokeStyle = options.control;
      const [active] = chart.tooltip?.getActiveElements() || [];
      if (active) {
        ctx.beginPath();
        ctx.moveTo(active.element.x, area.top);
        ctx.lineTo(active.element.x, area.bottom);
        ctx.stroke();
      }
      if (options.limit && options.limit <= scales.y.max) {
        const y = scales.y.getPixelForValue(options.limit);
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = options.muted;
        ctx.setLineDash([6, 4]);
        ctx.beginPath();
        ctx.moveTo(area.left, y);
        ctx.lineTo(area.right, y);
        ctx.stroke();
        ctx.fillStyle = options.muted;
        ctx.font = options.font;
        ctx.textAlign = "right";
        ctx.textBaseline = "top";
        ctx.fillText(`Ngưỡng ${number(options.limit, 0)}%`, area.right - 4, y + 4);
      }
      ctx.restore();
    },
  };

  function draw(box, body) {
    const canvas = box.querySelector("canvas");
    const inks = ["1", "2", "3"].map(color);
    const [text, muted, line, control, surface] = ["text", "muted", "border", "control", "surface"].map(color);
    const font = getComputedStyle(document.body).fontFamily;
    const size = 14;
    const datasets = body.lines.map(({ name, values }, index) => ({
      label: name,
      data: values.map((value, place) => ({ x: body.times[place], y: value })),
      borderColor: inks[index],
      backgroundColor: shade(inks[index]),
      // Ba mảng màu chồng nhau thì không đọc được.
      fill: body.lines.length < 3 ? "origin" : false,
      borderWidth: 2,
      borderJoinStyle: "round",
      borderCapStyle: "round",
      pointRadius: values.map((value, place) =>
        // Điểm lẻ giữa hai khoảng trống không tạo thành đường nên phải vẽ thành chấm.
        value !== null && (values[place - 1] ?? null) === null && (values[place + 1] ?? null) === null ? 2 : 0,
      ),
      pointHoverRadius: 5,
      pointHoverBorderWidth: 2,
      pointHoverBorderColor: surface,
      pointHoverBackgroundColor: inks[index],
    }));
    const first = body.times[0];
    const last = body.times[body.times.length - 1];
    const options = {
      animation: false,
      responsive: true,
      maintainAspectRatio: false,
      parsing: false,
      interaction: { mode: "index", intersect: false },
      layout: { padding: { top: 6 } },
      scales: {
        x: {
          type: "linear",
          min: first,
          max: last,
          grid: { display: false },
          border: { color: line },
          afterBuildTicks: (axis) => (axis.ticks = ticks(first, last)),
          ticks: {
            color: muted,
            font: { family: font, size },
            maxRotation: 0,
            autoSkipPadding: 12,
            callback: (value) => (body.day ? clockOf(value) : dayOf(value)),
          },
        },
        y: {
          min: 0,
          max: body.top ?? undefined,
          suggestedMax: body.top ? undefined : 1,
          grid: { color: line },
          border: { display: false },
          ticks: {
            color: muted,
            font: { family: font, size },
            maxTicksLimit: 5,
            callback: (value) => number(value, 1),
          },
        },
      },
      plugins: {
        legend: { display: false },
        guides: { limit: body.limit, muted, control, font: `${size}px ${font}` },
        tooltip: {
          backgroundColor: surface,
          borderColor: control,
          borderWidth: 1,
          titleColor: muted,
          bodyColor: text,
          titleFont: { family: font, size, weight: "normal" },
          bodyFont: { family: font, size: 15, weight: "600" },
          padding: 10,
          boxWidth: 14,
          boxHeight: 2,
          callbacks: {
            title: (items) => fullTime(items[0].parsed.x),
            label: (item) => {
              const value = `${number(item.parsed.y, body.digits)} ${body.unit}`;
              return body.lines.length > 1 ? `${value}  ${item.dataset.label}` : value;
            },
            labelColor: (item) => ({
              borderColor: item.dataset.borderColor,
              backgroundColor: item.dataset.borderColor,
            }),
          },
        },
      },
    };
    const old = Chart.getChart(canvas);
    if (old) {
      old.data.datasets = datasets;
      old.options = options;
      old.update("none");
    } else {
      canvas.hidden = false;
      new Chart(canvas, { type: "line", data: { datasets }, options, plugins: [guides] });
    }
  }

  function legend(box, body) {
    const place = box.querySelector("[data-legend]");
    place.hidden = body.lines.length < 2;
    place.replaceChildren(
      ...body.lines.map(({ name, values }, index) => {
        const item = document.createElement("span");
        const key = document.createElement("i");
        key.className = `key ink-${index + 1}`;
        item.append(key, name);
        const latest = values.slice(-3).findLast((value) => value !== null);
        if (latest !== undefined) {
          const now = document.createElement("strong");
          now.textContent = `${number(latest, body.digits)} ${body.unit}`;
          item.append(now);
        }
        return item;
      }),
    );
  }

  // Bảng số liệu thay cho biểu đồ, dùng được với bàn phím, trình đọc màn hình.
  function table(box, body) {
    const details = box.querySelector(".numbers");
    details.hidden = false;
    const fill = () => {
      const head = document.createElement("tr");
      for (const title of ["Thời gian", ...body.lines.map((line) => `${line.name} (${body.unit})`)]) {
        const cell = document.createElement("th");
        cell.scope = "col";
        cell.textContent = title;
        head.append(cell);
      }
      const rows = [];
      for (let place = body.times.length - 1; place >= 0; place--) {
        if (body.lines.every((line) => line.values[place] === null)) continue;
        const row = document.createElement("tr");
        const when = document.createElement("td");
        when.textContent = fullTime(body.times[place]);
        row.append(when);
        for (const line of body.lines) {
          const cell = document.createElement("td");
          const value = line.values[place];
          cell.textContent = value === null ? "không có" : number(value, body.digits);
          cell.dataset.label = line.name;
          row.append(cell);
        }
        rows.push(row);
      }
      const [top, main] = ["thead", "tbody"].map((name) => document.createElement(name));
      top.append(head);
      main.append(...rows);
      details.querySelector("table").replaceChildren(top, main);
    };
    details.ontoggle = () => details.open && fill();
    if (details.open) fill();
  }

  function summary(box, body) {
    const now = [];
    const spoken = [];
    for (const { name, values } of body.lines) {
      const known = values.filter((value) => value !== null);
      const latest = values.slice(-3).findLast((value) => value !== null);
      const prefix = body.lines.length > 1 ? `${name} ` : "";
      if (latest !== undefined && body.lines.length === 1) now.push(`Hiện tại ${number(latest, body.digits)} ${body.unit}`);
      if (known.length) spoken.push(`${prefix}cao nhất ${number(Math.max(...known), body.digits)} ${body.unit}`);
    }
    box.querySelector("[data-now]").textContent =
      body.lines.length > 1 ? "" : now[0]?.replace(" %", "%").replace(" °C", "°C") || body.unit;
    const canvas = box.querySelector("canvas");
    canvas.dataset.title ||= canvas.getAttribute("aria-label");
    canvas.setAttribute("aria-label", [canvas.dataset.title, ...now, ...spoken].join(", "));
  }

  const signedOut = () => Object.assign(new Error("hết phiên"), { signedOut: true });
  async function get(url) {
    const answer = await fetch(url, { redirect: "manual" });
    if (answer.type === "opaqueredirect") throw signedOut();
    return answer;
  }

  function note(box, text) {
    const place = box.querySelector("[data-note]");
    place.textContent = text;
    place.hidden = !text;
  }

  async function loadChart(box) {
    const url = new URL(box.dataset.chart, location.origin);
    const select = box.querySelector("[data-item]");
    const period = box.closest(".card")?.querySelector("[data-period][aria-pressed=true]");
    if (period) url.searchParams.set("khoang", period.dataset.period);
    if (select) url.searchParams.set("muc", select.value);
    const asked = (box.asked = {});
    const answer = await get(url);
    // Vừa chọn cổng khác thì bỏ câu trả lời của cổng cũ.
    if (box.asked !== asked) return;
    if (!answer.ok) return note(box, "Chưa đọc được số liệu, tự thử lại sau 1 phút.");
    const body = await answer.json();
    const empty = body.lines.every((line) => line.values.every((value) => value === null));
    note(box, empty ? "Chưa có số liệu trong khoảng này." : "");
    legend(box, body);
    summary(box, body);
    table(box, body);
    draw(box, body);
  }

  async function loadPart(box) {
    // Đang bấm bên trong thì chờ lượt sau, không để nội dung biến mất dưới tay.
    if (box.contains(document.activeElement)) return;
    const answer = await get(box.dataset.live);
    // Chưa đọc được thì giữ các số đang hiện, trang tự chuyển sang màu của số cũ.
    if (!answer.ok && (box.dataset.loaded || answer.status !== 503)) {
      if ("tiles" in box.dataset) setAge(null);
      return;
    }
    if (answer.ok) box.dataset.loaded = "1";
    const open = [...box.querySelectorAll("details[open]")].map((item) => item.dataset.keep);
    // Nội dung do máy chủ EveSystem dựng, tên thiết bị đã được mã hoá an toàn.
    box.innerHTML = await answer.text();
    for (const name of open) box.querySelector(`details[data-keep="${name}"]`)?.setAttribute("open", "");
    document.dispatchEvent(new CustomEvent("eve:part"));
    for (const spot of box.querySelectorAll("[data-at]")) {
      const at = Number(spot.dataset.at);
      spot.title = `${clockOf(at - 1800)} tới ${clockOf(at)}: ${spot.title}`;
    }
    if ("tiles" in box.dataset) setAge(answer.ok ? box.querySelector("[data-age]")?.dataset.age : null);
  }

  // Tuổi của số liệu: quá 3 phút thì vàng, quá 10 phút thì đỏ, bỏ hết màu xanh trên trang.
  const desk = document.querySelector("[data-desk]");
  const ageText = document.querySelector(".age[data-updated]");
  let takenAt = null;
  function setAge(age) {
    // Không có tuổi mới thì tính tiếp từ lần đọc được gần nhất.
    if (age !== null && age !== undefined) takenAt = Date.now() - Number(age) * 1000;
    showAge(age === null);
  }
  function showAge(isDown = desk?.dataset.old !== undefined) {
    if (!desk) return;
    const minutes = takenAt === null ? null : (Date.now() - takenAt) / 60000;
    const old = minutes === null ? (isDown ? "do" : "") : minutes > 10 ? "do" : minutes > 3 ? "vang" : "";
    if (old) desk.dataset.old = old;
    else delete desk.dataset.old;
    ageText.className = `age${old ? ` is-old-${old}` : ""}`;
    const seconds = minutes === null ? 0 : Math.round(minutes * 60);
    const ago = seconds < 90 ? `${seconds} giây trước` : seconds < 5400 ? `${Math.round(seconds / 60)} phút trước` : `${Math.round(seconds / 3600)} giờ trước`;
    const text = minutes === null ? (isDown ? "Không đọc được số liệu" : "Chưa có số liệu") : old ? `Số cũ, lấy lúc ${clockOf(takenAt / 1000)}, ${ago}` : `Số liệu ${ago}`;
    const place = ageText.lastElementChild;
    if (place.textContent !== text) place.textContent = text;
  }
  if (desk) setInterval(() => takenAt !== null && showAge(), 10 * 1000);

  function stop() {
    clearInterval(timer);
    const box = document.getElementById("loi-gui");
    const link = document.createElement("a");
    link.href = `/dang-nhap?next=${encodeURIComponent(location.pathname + location.search)}`;
    link.textContent = "Đăng nhập lại";
    const line = document.createElement("span");
    line.append("Số liệu đã ngừng cập nhật vì phiên đăng nhập đã hết. ", link);
    box.replaceChildren(line);
    box.hidden = false;
  }

  let timer;
  let last = 0;
  async function refresh() {
    if (document.hidden) return;
    last = Date.now();
    const jobs = [
      ...[...document.querySelectorAll("[data-live]")].map(loadPart),
      ...[...document.querySelectorAll("[data-chart]")].map(loadChart),
    ];
    const results = await Promise.allSettled(jobs);
    const failed = results.filter((item) => item.status === "rejected").map((item) => item.reason);
    if (failed.some((reason) => reason.signedOut)) return stop();
    const place = document.querySelector("[data-updated]");
    if (!place) return;
    if (desk) {
      if (failed.length) showAge(takenAt === null);
      return;
    }
    place.textContent = failed.length
      ? "Mất kết nối tới EveSystem, số liệu trên trang là số liệu cũ"
      : `Cập nhật lúc ${clockOf(Date.now() / 1000)}, tự làm mới mỗi phút`;
  }

  document.addEventListener("change", (event) => {
    const box = event.target.matches("[data-item]") && event.target.closest("[data-chart]");
    if (box) loadChart(box).catch((reason) => reason.signedOut && stop());
  });
  // Quay lại tab sau một lúc thì lấy số liệu mới ngay.
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && Date.now() - last > REFRESH) refresh();
  });
  document.addEventListener("eve:look", refresh);
  // Có cảnh báo mới hoặc vừa có người nhận: lấy lại các ô, khối ngay, không chờ hết phút.
  document.addEventListener("eve:alerts", () => {
    for (const box of document.querySelectorAll("[data-live]")) loadPart(box).catch((reason) => reason.signedOut && stop());
  });
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-period]");
    if (!button) return;
    for (const one of button.parentElement.children) one.setAttribute("aria-pressed", String(one === button));
    for (const box of button.closest(".card").querySelectorAll("[data-chart]")) {
      loadChart(box).catch((reason) => reason.signedOut && stop());
    }
  });

  // Đặt từng ô của trang Tổng quan vào lưới. Màn hình hẹp thì eve.css xếp một cột.
  for (const box of document.querySelectorAll("[data-place]")) {
    const [x, y, w, h] = box.dataset.place.split(" ").map(Number);
    box.style.setProperty("--at-column", `${x + 1} / span ${w}`);
    box.style.setProperty("--at-row", `${y + 1} / span ${h}`);
  }

  timer = setInterval(refresh, REFRESH);
  refresh();
})();
