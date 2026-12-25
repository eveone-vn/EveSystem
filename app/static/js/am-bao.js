"use strict";

// Âm báo mức Khẩn cấp, dùng chung cho hộp cảnh báo, màn hình giám sát.
const eveSound = (() => {
  let audio = null;
  const speaker = () => {
    audio ??= new AudioContext();
    return audio;
  };
  return {
    // Trình duyệt chỉ cho kêu sau khi có người bấm vào trang.
    isReady: () => speaker().state === "running",
    allow: () => speaker().resume(),
    // Hai nốt cao, thấp lặp ba lần, khoảng hai giây. Tự tạo nên không phải tải file nào.
    beep() {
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
    },
  };
})();
