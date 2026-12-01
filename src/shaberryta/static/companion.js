// うちの子モードの表示部分(立ち絵と会話欄)。
// 通常モードの画面に一切残さないよう、切り替えのたびに作り直し、戻るときは DOM から取り除く。
// 会話履歴などの状態は DOM ではなくこのモジュールの変数に持たせる(今後の段階で追加する)。

let pane = null;

export function mountCompanion(container) {
  if (pane) return;
  pane = buildPane();
  container.append(pane);
}

export function unmountCompanion() {
  if (!pane) return;
  pane.remove();
  pane = null;
}

function buildPane() {
  const section = document.createElement("section");
  section.className = "panel companion";

  const figure = document.createElement("div");
  figure.className = "companion-figure";
  figure.textContent = "(立ち絵)";

  const chat = document.createElement("div");
  chat.className = "companion-chat";
  const placeholder = document.createElement("p");
  placeholder.className = "muted";
  placeholder.textContent = "(会話欄)";
  chat.append(placeholder);

  section.append(figure, chat);
  return section;
}
