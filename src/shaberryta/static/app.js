// 画面全体の初期化とモード切り替え。
import { mountCompanion, unmountCompanion } from "./companion.js";
import { initMemos } from "./memos.js";
import { initPanel } from "./panel.js";

const root = document.documentElement;
const layout = document.getElementById("layout");

// モードは保存しない。ページを開く・再読み込みすると必ず通常モードで始まる
let mode = "normal";

function setMode(next) {
  if (next === "companion") {
    root.dataset.mode = "companion";
    mountCompanion(layout);
  } else {
    // うちの子の表示部分は隠すのではなく DOM から取り除き、通常モードの画面に残さない
    unmountCompanion();
    root.dataset.mode = "normal";
  }
  mode = next;
}

document.getElementById("mode-toggle").addEventListener("click", () => {
  setMode(mode === "normal" ? "companion" : "normal");
});

// 「戻る」「進む」でページがキャッシュから復元されたときも通常モードにする
window.addEventListener("pageshow", (event) => {
  if (event.persisted) setMode("normal");
});

// 時計
const clock = document.getElementById("clock");
const clockFormat = new Intl.DateTimeFormat("ja-JP", {
  month: "2-digit",
  day: "2-digit",
  weekday: "short",
  hour: "2-digit",
  minute: "2-digit",
});
function updateClock() {
  clock.textContent = clockFormat.format(new Date());
}
updateClock();
setInterval(updateClock, 10_000);

setMode("normal");
initMemos(document.getElementById("memo-panel"));
initPanel(document.getElementById("info-panel"));
