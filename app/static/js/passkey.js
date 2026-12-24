"use strict";

// Face ID, vân tay, Windows Hello. Tự đổi dữ liệu thay vì dùng hàm có sẵn
// vì Safari trên iPhone đời cũ chưa có parseRequestOptionsFromJSON.
{
  const toBytes = (text) =>
    Uint8Array.from(atob(text.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0));
  const toText = (buffer) => {
    const bytes = Array.from(new Uint8Array(buffer), (byte) => String.fromCharCode(byte));
    return btoa(bytes.join("")).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
  };
  const decode = (options) => {
    const known = (list) => (list || []).map((item) => ({ ...item, id: toBytes(item.id) }));
    const ready = { ...options, challenge: toBytes(options.challenge) };
    if (options.user) ready.user = { ...options.user, id: toBytes(options.user.id) };
    if (options.allowCredentials) ready.allowCredentials = known(options.allowCredentials);
    if (options.excludeCredentials) ready.excludeCredentials = known(options.excludeCredentials);
    return ready;
  };
  const encode = ({ id, rawId, type, response }) => {
    const names = ["clientDataJSON", "attestationObject", "authenticatorData", "signature", "userHandle"];
    const parts = names.filter((name) => response[name]).map((name) => [name, toText(response[name])]);
    return JSON.stringify({ id, rawId: toText(rawId), type, response: Object.fromEntries(parts) });
  };
  const REASONS = {
    NotAllowedError: "Chưa xác minh: đã huỷ, hết giờ chờ hoặc máy này chưa đăng ký. Bấm nút để thử lại.",
    InvalidStateError: "Máy này đã đăng ký rồi, không cần đăng ký lại.",
    SecurityError: "Trình duyệt từ chối vì chưa tin chứng chỉ hoặc trang không mở bằng tên miền.",
    NotSupportedError: "Máy này không có Face ID, vân tay hoặc Windows Hello.",
  };

  for (const box of document.querySelectorAll("[data-passkey]")) {
    const button = box.querySelector("button");
    const label = button.querySelector("span");
    const error = box.querySelector("[role=alert]");
    const { form } = button;
    const before = label.textContent;
    const say = (text) => {
      error.textContent = text;
      error.hidden = !text;
    };
    button.addEventListener("click", async () => {
      say("");
      if (!window.PublicKeyCredential) {
        return say("Trình duyệt này không dùng được Face ID, vân tay. Kiểm tra chứng chỉ hoặc nhập mã 6 số.");
      }
      // Điền đủ các ô khác trước, máy quét xong là gửi đi luôn.
      const empty = [...form.querySelectorAll("input[required]:not([name=code])")].find((i) => !i.value);
      if (empty) {
        empty.focus();
        return say(`Điền ô ${empty.labels[0]?.textContent.trim() || "còn trống"} trước.`);
      }
      button.disabled = true;
      label.textContent = "Đang chờ máy xác minh…";
      try {
        const answer = await fetch(box.dataset.passkey, {
          method: "POST",
          headers: { "X-CSRFToken": form.elements.csrfmiddlewaretoken.value },
          redirect: "error",
        });
        const isJson = answer.headers.get("Content-Type")?.includes("json");
        if (!isJson) return say("Phiên đã hết. Tải lại trang rồi thử lại.");
        const options = await answer.json();
        if (!answer.ok) return say(options.loi);
        const publicKey = decode(options);
        const credential = await ("passkeyNew" in box.dataset
          ? navigator.credentials.create({ publicKey })
          : navigator.credentials.get({ publicKey }));
        form.elements.passkey.value = encode(credential);
        form.requestSubmit();
      } catch (problem) {
        say(
          REASONS[problem.name] ||
            (problem instanceof TypeError
              ? "Mất kết nối tới EveSystem. Kiểm tra mạng rồi thử lại."
              : "Máy chưa xác minh được. Thử lại hoặc nhập mã 6 số."),
        );
      } finally {
        button.disabled = false;
        label.textContent = before;
      }
    });
  }
}
