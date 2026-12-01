// うちの子モードの表示部分(立ち絵と会話欄)。
// 通常モードの画面に一切残さないよう、切り替えのたびに作り直し、戻るときは DOM から取り除く。
// 会話履歴などの状態は DOM ではなくこのモジュールの変数に持たせ、作り直すときに描き直す。

// 会話の記録。{ role: "user" | "assistant", text, error, failed, streaming }
// failed の発言と返答は、次から LLM へ送る履歴に含めない
const entries = [];
let sending = false;
let characterName = null;

// 表示中だけ存在する要素
let pane = null;
let log = null;
let input = null;
let sendButton = null;
let nodes = new WeakMap(); // 記録 → 表示している要素

export function mountCompanion(container) {
  if (pane) return;
  pane = buildPane();
  container.append(pane);
  entries.forEach(appendEntry);
  updateSending();
  scrollToBottom();
  loadCharacter();
}

export function unmountCompanion() {
  if (!pane) return;
  pane.remove();
  pane = log = input = sendButton = null;
  nodes = new WeakMap();
}

function buildPane() {
  const section = document.createElement("section");
  section.className = "panel companion";

  const figure = document.createElement("div");
  figure.className = "companion-figure";
  figure.append(buildPortrait());

  const chat = document.createElement("div");
  chat.className = "companion-chat";

  log = document.createElement("ol");
  log.className = "chat-log";

  const form = document.createElement("form");
  form.className = "chat-form";
  input = document.createElement("textarea");
  input.rows = 2;
  input.placeholder = "メッセージ(Enter で送信、Shift+Enter で改行)";
  input.addEventListener("keydown", (event) => {
    // 日本語入力の変換確定の Enter では送らない
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  sendButton = document.createElement("button");
  sendButton.type = "submit";
  sendButton.textContent = "送信";
  form.append(input, sendButton);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    send();
  });

  chat.append(log, form);
  section.append(figure, chat);
  return section;
}

// 立ち絵。画像がなければ仮の表示にする
function buildPortrait() {
  const img = document.createElement("img");
  img.className = "portrait";
  img.alt = "";
  img.hidden = true;
  img.addEventListener("load", () => {
    img.hidden = false;
  });
  img.addEventListener("error", () => {
    img.replaceWith(buildPlaceholder());
  });
  img.src = "/api/portraits/neutral";
  return img;
}

function buildPlaceholder() {
  const box = document.createElement("div");
  box.className = "portrait-placeholder";
  box.innerHTML = `
    <svg viewBox="0 0 100 140" aria-hidden="true">
      <circle cx="50" cy="38" r="24"/>
      <path d="M8 140 C8 96 26 74 50 74 C74 74 92 96 92 140 Z"/>
    </svg>`;
  const caption = document.createElement("p");
  caption.className = "portrait-name";
  caption.textContent = characterName ?? "";
  box.append(caption);
  return box;
}

async function loadCharacter() {
  if (characterName !== null) return;
  try {
    const response = await fetch("/api/character");
    if (!response.ok) return;
    characterName = (await response.json()).name;
  } catch {
    return;
  }
  // 名前を待たずに描いた部分を埋める
  pane?.querySelectorAll(".portrait-name").forEach((el) => {
    el.textContent = characterName;
  });
  pane?.querySelectorAll(".chat-speaker").forEach((el) => {
    el.textContent = characterName;
  });
}

async function send() {
  const text = input.value;
  if (sending || !text.trim()) return;
  input.value = "";

  const userEntry = { role: "user", text, error: null, failed: false, streaming: false };
  const replyEntry = { role: "assistant", text: "", error: null, failed: false, streaming: true };
  const messages = [...entries, userEntry]
    .filter((e) => !e.failed)
    .map((e) => ({ role: e.role, content: e.text }));
  entries.push(userEntry, replyEntry);
  appendEntry(userEntry);
  appendEntry(replyEntry);
  scrollToBottom();

  sending = true;
  updateSending();
  try {
    await streamReply(messages, (delta) => {
      replyEntry.text += delta;
      updateEntry(replyEntry);
    });
  } catch (error) {
    // 失敗した往復は次から送らず、続けて会話できるようにする
    replyEntry.error = error.message;
    userEntry.failed = replyEntry.failed = true;
  }
  replyEntry.streaming = false;
  updateEntry(replyEntry);
  sending = false;
  updateSending();
  input?.focus();
}

// 返答を受け取り、断片ごとに onDelta を呼ぶ。失敗したら会話欄に出す文言で例外を投げる
async function streamReply(messages, onDelta) {
  let response;
  try {
    response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages }),
    });
  } catch {
    throw new Error("サーバーに接続できません");
  }
  if (!response.ok) {
    throw new Error(`エラーが発生しました(${response.status})`);
  }

  // 1 行に 1 件の JSON が届く
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    let chunk;
    try {
      chunk = await reader.read();
    } catch {
      throw new Error("通信が途中で切れました");
    }
    if (chunk.done) break;
    buffer += chunk.value;
    let newline;
    while ((newline = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, newline);
      buffer = buffer.slice(newline + 1);
      if (!line.trim()) continue;
      let event;
      try {
        event = JSON.parse(line);
      } catch {
        throw new Error("サーバーの応答を読み取れませんでした");
      }
      if (event.type === "delta") onDelta(event.text);
      else if (event.type === "error") throw new Error(event.message);
      else if (event.type === "done") return;
    }
  }
  throw new Error("通信が途中で切れました");
}

function appendEntry(entry) {
  if (!log) return;
  const item = document.createElement("li");
  item.className = `chat-entry chat-${entry.role}`;
  if (entry.role === "assistant") {
    const speaker = document.createElement("div");
    speaker.className = "chat-speaker";
    speaker.textContent = characterName ?? "";
    item.append(speaker);
  }
  const bubble = document.createElement("div");
  bubble.className = "chat-bubble";
  const error = document.createElement("p");
  error.className = "error";
  item.append(bubble, error);
  log.append(item);
  nodes.set(entry, { item, bubble, error });
  renderEntry(entry);
}

function updateEntry(entry) {
  if (!nodes.has(entry)) return;
  const nearBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  renderEntry(entry);
  // 読み返しているときは勝手にスクロールしない
  if (nearBottom) scrollToBottom();
}

function renderEntry(entry) {
  const { item, bubble, error } = nodes.get(entry);
  bubble.textContent = entry.text || (entry.streaming ? "…" : "");
  bubble.hidden = !entry.text && !entry.streaming;
  item.classList.toggle("chat-failed", entry.failed);
  error.hidden = !entry.error;
  error.textContent = entry.error ?? "";
}

function updateSending() {
  if (sendButton) sendButton.disabled = sending;
}

function scrollToBottom() {
  if (log) log.scrollTop = log.scrollHeight;
}
