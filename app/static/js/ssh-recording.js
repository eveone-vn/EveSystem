"use strict";

// Dựng lại chữ của phiên bằng chính bộ hiển thị dòng lệnh, không vẽ ra màn hình,
// rồi đưa vào trang dạng chữ thường để tìm, sao chép được.
{
  const box = document.querySelector("[data-recording]");
  const problem = (text) => {
    const note = document.querySelector("[data-recording-problem]");
    note.querySelector("span").textContent = text;
    note.hidden = false;
  };

  const frames = function* (bytes) {
    const view = new DataView(bytes.buffer);
    for (let at = 0; at + 5 <= bytes.length; ) {
      const length = view.getUint32(at + 1);
      yield [String.fromCharCode(bytes[at]), bytes.subarray(at + 5, at + 5 + length)];
      at += 5 + length;
    }
  };

  (async () => {
    const answer = await fetch(box.dataset.recording, { redirect: "error" }).catch(() => null);
    if (!answer?.ok) {
      box.textContent = "";
      return problem(answer ? await answer.text() : "Không tải được bản ghi, thử lại.");
    }
    const term = new Terminal({ allowProposedApi: true, scrollback: 1000000, cols: 80, rows: 24, scrollOnEraseInDisplay: true });
    // Lệnh xoá màn hình, chuyển màn hình phụ làm mất chữ cũ nên bỏ qua, để người xem thấy đủ.
    const has = (values) => (parameters) => values.includes(parameters[0]);
    term.parser.registerCsiHandler({ final: "J" }, has([3]));
    for (const final of ["h", "l"]) term.parser.registerCsiHandler({ prefix: "?", final }, has([47, 1047, 1049]));
    term.parser.registerEscHandler({ final: "c" }, () => true);

    let last = "";
    for (const [kind, data] of frames(new Uint8Array(await answer.arrayBuffer()))) {
      last = kind;
      if (kind === "s") {
        const view = new DataView(data.buffer, data.byteOffset);
        await new Promise((done) => term.write("", done));
        term.resize(view.getUint16(0), view.getUint16(2));
      } else if (kind === "o") {
        await new Promise((done) => term.write(data, done));
      }
    }
    if (last === "x") problem("Phần sau của bản ghi bị sửa hoặc bị hỏng, chỉ hiện phần còn đọc được.");
    else if (last !== "e") problem("Bản ghi không có phần kết thúc, có thể do VM mất điện hoặc file bị cắt.");
    const buffer = term.buffer.normal;
    const lines = [];
    for (let row = 0; row < buffer.length; row++) {
      const line = buffer.getLine(row);
      const text = line.translateToString(true);
      if (line.isWrapped && lines.length) lines[lines.length - 1] += text;
      else lines.push(text);
    }
    box.textContent = lines.join("\n").replace(/\n{4,}/g, "\n\n").trim() || "Phiên này không có chữ nào.";
    document.querySelector("[data-copy=ban-ghi]").hidden = false;
  })();
}
