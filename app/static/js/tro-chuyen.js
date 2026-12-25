"use strict";

// Trang Trò chuyện: cột co kéo, ô nhập, lệnh nhanh, chọn model. Gửi, lưu, tìm đều do máy chủ làm.
{
  const box = document.querySelector("[data-tc]");
  const talk = document.getElementById("tc-talk");
  const form = document.getElementById("tc-form");
  const text = form?.elements.text;
  const narrow = matchMedia("(max-width: 1200px)");
  const phone = matchMedia("(max-width: 767px)");

  // Nhớ trên máy này: bề rộng, cột đang mở, công tắc gợi ý.
  const store = {
    read() {
      try {
        return JSON.parse(localStorage.getItem("eve_tro_chuyen")) || {};
      } catch {
        return {};
      }
    },
    save(change) {
      try {
        localStorage.setItem("eve_tro_chuyen", JSON.stringify({ ...store.read(), ...change }));
      } catch {
        // Trình duyệt chặn lưu thì lần sau về mặc định.
      }
    },
  };

  // Cột trái, cột phải
  const LIMIT = { list: [220, 460], side: [240, 520] };
  const START = { list: 280, side: 300 };
  const width = (name, value) => {
    const [least, most] = LIMIT[name];
    const next = Math.round(Math.min(most, Math.max(least, value)));
    box.style.setProperty(`--tc-${name}`, `${next}px`);
    return next;
  };
  const isShown = (name) => box.dataset[name] !== "dong";
  const show = (name, isOpen) => {
    if (isOpen) delete box.dataset[name];
    else box.dataset[name] = "dong";
    box.querySelector(`[data-tc-toggle=${name}]`).setAttribute("aria-expanded", String(isOpen));
  };
  const setUp = () => {
    const kept = store.read();
    show("list", !phone.matches && kept.listOpen !== false);
    show("side", !narrow.matches && kept.sideOpen !== false);
  };
  {
    const kept = store.read();
    for (const name of ["list", "side"]) if (kept[name]) width(name, kept[name]);
    setUp();
    narrow.addEventListener("change", setUp);
    phone.addEventListener("change", setUp);
  }
  box.addEventListener("click", (event) => {
    const name = event.target.closest("[data-tc-toggle]")?.dataset.tcToggle;
    if (!name) return;
    const isOpen = !isShown(name);
    show(name, isOpen);
    const isOver = name === "side" ? narrow.matches : phone.matches;
    if (!isOver) store.save({ [`${name}Open`]: isOpen });
  });
  for (const handle of box.querySelectorAll("[data-tc-drag]")) {
    const name = handle.dataset.tcDrag;
    const pane = () => document.getElementById(`tc-${name}`);
    const turn = name === "list" ? 1 : -1;
    handle.addEventListener("pointerdown", (event) => {
      const from = event.clientX;
      const zoom = box.currentCSSZoom || 1;
      const before = pane().offsetWidth;
      handle.setPointerCapture(event.pointerId);
      const move = (now) => width(name, before + ((now.clientX - from) / zoom) * turn);
      handle.addEventListener("pointermove", move);
      handle.addEventListener(
        "lostpointercapture",
        () => {
          handle.removeEventListener("pointermove", move);
          store.save({ [name]: pane().offsetWidth });
        },
        { once: true },
      );
    });
    handle.addEventListener("dblclick", () => store.save({ [name]: width(name, START[name]) }));
    handle.addEventListener("keydown", (event) => {
      const step = { ArrowLeft: -20, ArrowRight: 20 }[event.key];
      if (!step) return;
      event.preventDefault();
      store.save({ [name]: width(name, pane().offsetWidth + step * turn) });
    });
  }

  // Menu của một dòng nằm ngoài khung cuộn nên phải tự đặt chỗ.
  const place = (drop) => {
    const list = drop.querySelector(".tc-menu");
    const zoom = box.currentCSSZoom || 1;
    const at = drop.getBoundingClientRect();
    const room = innerHeight / zoom - 12;
    const left = Math.min(at.left / zoom, innerWidth / zoom - list.offsetWidth - 8);
    list.style.left = `${Math.max(8, left)}px`;
    list.style.top = `${Math.max(8, Math.min(at.bottom / zoom + 4, room - list.offsetHeight))}px`;
  };
  const openRow = () => document.querySelector(".tc-rows .tc-more[open]");
  const placeOpen = () => openRow() && place(openRow());
  document.addEventListener("toggle", placeOpen, true);
  document.addEventListener("htmx:afterSettle", placeOpen);
  document.addEventListener(
    "scroll",
    (event) => {
      if (event.target.id === "tc-rows" && openRow()) openRow().open = false;
    },
    true,
  );

  // Khung trò chuyện: mở ra ở câu cuối, đang ở cuối thì chữ mới tới đâu cuộn tới đó.
  const isAtEnd = () => talk.scrollHeight - talk.scrollTop - talk.clientHeight < 80;
  let follows = true;
  if (!location.hash || location.hash === "#cuoi") talk.scrollTop = talk.scrollHeight;
  document.addEventListener("htmx:beforeSwap", () => (follows = isAtEnd()));
  document.addEventListener("htmx:afterSwap", (event) => {
    if (talk.contains(event.target) && follows) talk.scrollTop = talk.scrollHeight;
  });

  talk.addEventListener("click", (event) => {
    const edit = event.target.closest("[data-tc-edit]");
    if (!edit) return;
    const again = document.getElementById(`sua-${edit.dataset.tcEdit}`);
    again.hidden = !again.hidden;
    if (!again.hidden) again.elements.text.focus();
  });

  // Hộp thoại
  const files = document.getElementById("tc-tep");
  const notes = document.getElementById("tc-ghi-chu");
  for (const dialog of [files, notes]) {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog || event.target.closest("[data-tc-close]")) dialog.close();
    });
  }
  const openNotes = () => {
    notes.showModal();
    htmx.trigger(notes.querySelector("input"), "moghichu");
  };

  document.addEventListener("keydown", (event) => {
    if (!event.altKey || event.ctrlKey || event.metaKey || event.code !== "KeyN") return;
    event.preventDefault();
    document.querySelector(".tc-new").click();
  });

  if (form) {
    const send = form.querySelector(".tc-send");
    const isBusy = "openTurn" in box.dataset;
    const picker = document.getElementById("tc-tep-gui");
    const planning = form.elements.planning;
    const about = form.querySelector("[data-tc-about]");
    const plan = form.querySelector("[data-tc-plan]");

    // Đang trả lời thì trang tự tải lại khi xong. Chữ đang gõ dở phải còn.
    const draft = `eve_nhap_${box.dataset.chat || ""}`;
    if (isBusy) {
      addEventListener("pagehide", () => {
        if (text.value.trim()) sessionStorage.setItem(draft, text.value);
      });
    }
    if (!text.value) text.value = sessionStorage.getItem(draft) || "";
    sessionStorage.removeItem(draft);

    const sync = () => {
      send.disabled = !isBusy && !text.value.trim();
      plan.hidden = !planning.checked;
    };
    form.querySelector("[data-tc-plan-drop]").addEventListener("click", () => {
      planning.checked = false;
      sync();
    });
    planning.addEventListener("change", sync);

    // Gợi ý câu tiếp theo: hiện mờ trong ô trống, Tab để dùng.
    const empty = text.placeholder;
    const hint = () => form.querySelector("[data-tc-hint]")?.dataset.tcHint || "";
    const showHint = () => (text.placeholder = hint() || empty);
    const useHint = () => {
      text.value = hint();
      sync();
      text.focus();
    };
    form.elements["goi-y"].checked = store.read().hint === true;
    form.elements["goi-y"].addEventListener("change", (event) => store.save({ hint: event.target.checked }));
    document.addEventListener("htmx:afterSettle", showHint);
    showHint();

    // Trang đang hỏi
    const ask = (key, title) => {
      form.elements.ve.value = key;
      about.querySelector("span").textContent = title;
      about.hidden = !key;
      text.focus();
    };
    form.querySelector("[data-tc-about-drop]").addEventListener("click", () => ask("", ""));
    notes.addEventListener("click", (event) => {
      const button = event.target.closest("[data-tc-note]");
      if (!button) return;
      notes.close();
      ask(button.dataset.tcNote, button.querySelector(".grow").firstChild.textContent);
    });

    // File: máy chủ trả bản đã che, xem xong mới đính kèm.
    const pickFile = () => picker.elements.file.click();
    document.addEventListener("htmx:afterSwap", (event) => {
      if (event.target === files) files.showModal();
    });
    document.addEventListener("htmx:afterRequest", (event) => {
      if (event.target === picker) picker.reset();
      else if (files.contains(event.target) && event.detail.successful) files.close();
    });

    // Chọn model, mức suy nghĩ
    const models = form.querySelector("[data-tc-models]");
    const name = models.querySelector("[data-tc-model]");
    const now = name.textContent;
    const range = models.querySelector("[data-tc-range]");
    const keys = range.dataset.keys.split("|");
    const names = range.dataset.names.split("|");
    const showLevel = () => {
      const at = Number(range.value);
      form.elements.muc.value = keys[at];
      models.querySelector("[data-tc-effort]").textContent = names[at];
      models.querySelector("[data-tc-level]").textContent = at ? names[at] : "";
      range.setAttribute("aria-valuetext", names[at]);
    };
    range.value = Math.max(0, keys.indexOf(form.elements.muc.value));
    showLevel();
    range.addEventListener("input", showLevel);
    const first = form.elements.chon.value;
    models.addEventListener("change", (event) => {
      if (event.target.name !== "chon") return;
      name.textContent = event.target.value === first ? now : event.target.dataset.name;
    });
    models.querySelector("[data-tc-model-find]").addEventListener("input", (event) => {
      const wanted = event.target.value.trim().toLowerCase();
      for (const row of models.querySelectorAll(".tc-option")) {
        row.hidden = !row.querySelector("input").dataset.name.toLowerCase().includes(wanted);
      }
      for (const group of models.querySelectorAll("fieldset")) {
        group.hidden = !group.querySelector(".tc-option:not([hidden])");
      }
    });

    // Lệnh nhanh: gõ / ở đầu ô nhập.
    const clear = () => {
      text.value = "";
      sync();
    };
    const go = (selector) => document.querySelector(selector)?.click();
    const COMMANDS = [
      ["/plan", "Chỉ lập kế hoạch, không làm gì", () => planning.click()],
      ["/moi", "Mở cuộc trò chuyện mới", () => go(".tc-new")],
      ["/model", "Chọn model, mức suy nghĩ cho cuộc này", () => (models.open = true)],
      ["/ghi-chu", "Chọn ghi chú trong Second Brain để hỏi", openNotes],
      ["/file", "Đính kèm file", pickFile],
      ["/anh", "Gửi ảnh chụp màn hình", () => go("[data-tc-plus] a[href*=anh]")],
    ];
    if (box.dataset.chat) {
      const page = `${location.pathname}/xuat`;
      COMMANDS.push(["/xuat", "Xuất cuộc này ra file .md", () => location.assign(page)]);
    }
    if (isBusy) COMMANDS.push(["/dung", "Dừng câu đang trả lời", () => send.click()]);
    const slash = document.getElementById("tc-lenh");
    let at = 0;
    const found = () => {
      const typed = text.value;
      return /^\/\S*$/.test(typed) ? COMMANDS.filter(([key]) => key.startsWith(typed.toLowerCase())) : [];
    };
    const run = (command) => {
      clear();
      slash.hidden = true;
      command[2]();
    };
    const drawSlash = () => {
      const rows = found();
      slash.hidden = !rows.length;
      at = Math.min(at, Math.max(0, rows.length - 1));
      slash.replaceChildren(
        ...rows.map((command, index) => {
          const row = document.createElement("li");
          const key = document.createElement("code");
          key.textContent = command[0];
          row.append(key, command[1]);
          row.id = `tc-lenh-${index}`;
          row.role = "option";
          row.setAttribute("aria-selected", String(index === at));
          row.addEventListener("mousedown", (event) => event.preventDefault());
          row.addEventListener("click", () => run(command));
          return row;
        }),
      );
      if (rows.length) text.setAttribute("aria-activedescendant", `tc-lenh-${at}`);
      else text.removeAttribute("aria-activedescendant");
    };
    text.addEventListener("input", () => {
      at = 0;
      drawSlash();
      sync();
    });
    text.addEventListener("blur", () => (slash.hidden = true));
    text.addEventListener("keydown", (event) => {
      if (event.isComposing) return;
      const rows = slash.hidden ? [] : found();
      if (rows.length && ["ArrowDown", "ArrowUp"].includes(event.key)) {
        event.preventDefault();
        at = (at + (event.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
        drawSlash();
      } else if (rows.length && ["Enter", "Tab"].includes(event.key)) {
        event.preventDefault();
        run(rows[at]);
      } else if (rows.length && event.key === "Escape") slash.hidden = true;
      else if (event.key === "Tab" && !event.shiftKey && !text.value && hint()) {
        event.preventDefault();
        useHint();
      } else if (event.key === "Enter" && !event.shiftKey && !event.ctrlKey && !event.metaKey && !phone.matches) {
        event.preventDefault();
        // Đang trả lời thì Enter không được bấm nhầm nút Dừng.
        if (!isBusy && text.value.trim()) form.requestSubmit(send);
      }
    });

    form.addEventListener("click", (event) => {
      if (event.target.closest("[data-tc-hint-use]")) useHint();
      const wanted = event.target.closest("[data-tc-do]")?.dataset.tcDo;
      if (!wanted) return;
      form.querySelector("[data-tc-plus]").open = false;
      if (wanted === "file") pickFile();
      else if (wanted === "note") openNotes();
      else {
        text.value = "/";
        text.focus();
        drawSlash();
      }
    });
    talk.addEventListener("click", (event) => {
      const idea = event.target.closest("[data-tc-idea]");
      if (!idea) return;
      text.value = idea.textContent;
      sync();
      text.focus();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key.toLowerCase() !== "u" || !(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
      event.preventDefault();
      pickFile();
    });
    form.addEventListener("submit", (event) => {
      if (event.submitter !== send || isBusy) return;
      // Cuộc mới nằm trong thư mục đang chọn ở danh sách.
      const spot = document.querySelector("[data-tc-spot][name=thu-muc]").value;
      if (!box.dataset.chat) form.elements["thu-muc"].value = spot;
      if ("sent" in form.dataset) event.preventDefault();
      form.dataset.sent = "";
    });
    addEventListener("pageshow", () => delete form.dataset.sent);
    sync();
    if (!phone.matches && !isBusy) text.focus({ preventScroll: true });
  }
}
