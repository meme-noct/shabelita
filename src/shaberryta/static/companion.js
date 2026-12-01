// うちの子モードの表示部分(立ち絵と会話欄)。
// 通常モードの画面に一切残さないよう、切り替えのたびに作り直し、戻るときは DOM から取り除く。
// 表示中の会話などの状態は DOM ではなくこのモジュールの変数に持たせ、作り直すときに描き直す。
// 再読み込みすると、新しい会話から始まる。
import { api, errorMessage } from "./api.js";
import { buildHistory } from "./history.js";

// 表示している会話。entries は { role: "user" | "assistant", text, error, failed, streaming }
// id と assistant が null なら、まだ保存していない新しい会話
let current = newConversation();
let defaultAssistant = null; // 新しい会話の相手
let sending = false;
let showingList = false;
let openSequence = 0; // 会話を開く操作が重なったとき、最後のものだけを反映する

// 表示中だけ存在する要素
let pane = null;
let figure = null;
let chatView = null;
let historyView = null;
let title = null;
let newButton = null;
let log = null;
let notice = null;
let input = null;
let sendButton = null;
let nodes = new WeakMap(); // 記録 → 表示している要素

function newConversation() {
  return { id: null, title: null, assistant: null, archived: false, entries: [] };
}

export function mountCompanion(container) {
  if (pane) return;
  pane = buildPane();
  container.append(pane);
  renderConversation();
  if (showingList) openList();
  loadAssistant();
}

export function unmountCompanion() {
  if (!pane) return;
  pane.remove();
  pane = figure = chatView = historyView = title = newButton = null;
  log = notice = input = sendButton = null;
  nodes = new WeakMap();
}

function buildPane() {
  const section = document.createElement("section");
  section.className = "panel companion";

  figure = document.createElement("div");
  figure.className = "companion-figure";

  const chat = document.createElement("div");
  chat.className = "companion-chat";
  chatView = document.createElement("div");
  chatView.className = "chat-view";

  const header = document.createElement("div");
  header.className = "chat-header";
  title = document.createElement("span");
  title.className = "chat-title";
  newButton = button("新しい会話", () => {
    startNewConversation();
    input.focus();
  });
  header.append(button("会話一覧", openList), title, newButton);

  notice = document.createElement("p");
  notice.className = "muted chat-notice";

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

  chatView.append(header, log, notice, form);
  chat.append(chatView);
  section.append(figure, chat);
  return section;
}

// いまの会話の相手
function currentAssistant() {
  return current.assistant ?? defaultAssistant;
}

function startNewConversation() {
  openSequence += 1;
  current = newConversation();
  renderConversation();
}

function renderConversation() {
  if (!pane) return;
  renderFigure();
  title.textContent = current.title ?? "新しい会話";
  title.title = title.textContent;
  nodes = new WeakMap();
  log.replaceChildren();
  current.entries.forEach(appendEntry);

  // 続けられない会話は読むだけにする
  let reason = null;
  if (current.archived) {
    reason = "アーカイブした会話です。続けるには、会話一覧で元に戻してください";
  } else if (current.assistant && !current.assistant.available) {
    reason = `アシスタント(assistants/${current.assistant.folder})を読み込めないため、読み取り専用になります`;
  }
  notice.hidden = !reason;
  notice.textContent = reason ?? "";
  input.disabled = !!reason;
  updateSending();
  scrollToBottom();
}

function renderFigure() {
  const assistant = currentAssistant();
  const folder = assistant?.folder ?? "";
  // 同じ相手なら作り直さず、ちらつきを防ぐ
  if (folder && figure.dataset.folder === folder) return;
  figure.dataset.folder = folder;
  figure.replaceChildren(...(assistant ? [buildPortrait(assistant)] : []));
}

// 立ち絵。画像がなければ仮の表示にする
function buildPortrait(assistant) {
  const img = document.createElement("img");
  img.className = "portrait";
  img.alt = "";
  img.hidden = true;
  img.addEventListener("load", () => {
    img.hidden = false;
  });
  img.addEventListener("error", () => {
    img.replaceWith(buildPlaceholder(assistant.name));
  });
  img.src = `/api/assistants/${encodeURIComponent(assistant.folder)}/portraits/neutral`;
  return img;
}

function buildPlaceholder(name) {
  const box = document.createElement("div");
  box.className = "portrait-placeholder";
  box.innerHTML = `
    <svg viewBox="0 0 100 140" aria-hidden="true">
      <circle cx="50" cy="38" r="24"/>
      <path d="M8 140 C8 96 26 74 50 74 C74 74 92 96 92 140 Z"/>
    </svg>`;
  const caption = document.createElement("p");
  caption.className = "portrait-name";
  caption.textContent = name;
  box.append(caption);
  return box;
}

async function loadAssistant() {
  if (defaultAssistant !== null) return;
  try {
    defaultAssistant = await api("GET", "/api/assistant");
  } catch {
    return;
  }
  // 相手の読み込みを待たずに描いた部分を埋める
  if (!pane || current.assistant) return;
  renderFigure();
  log.querySelectorAll(".chat-speaker").forEach((el) => {
    el.textContent = defaultAssistant.name;
  });
}

function openList() {
  showingList = true;
  historyView?.remove();
  historyView = buildHistory({
    isBusy: () => sending,
    onBack: closeList,
    onOpen: openConversation,
    onChanged: applyChange,
    onDeleted: (id) => {
      if (current.id === id) startNewConversation();
    },
  });
  chatView.hidden = true;
  chatView.after(historyView);
}

function closeList() {
  showingList = false;
  historyView?.remove();
  historyView = null;
  if (chatView) {
    chatView.hidden = false;
    scrollToBottom();
  }
}

// 一覧で開いた会話を表示する。失敗したら例外を投げる(一覧がエラーを表示する)
async function openConversation(id) {
  if (sending) return;
  const sequence = ++openSequence;
  const data = await api("GET", `/api/conversations/${encodeURIComponent(id)}`);
  if (sequence !== openSequence || sending) return;
  const entries = data.exchanges.flatMap((e) => {
    const failed = e.error !== null;
    return [
      { role: "user", text: e.user, error: null, failed, streaming: false },
      { role: "assistant", text: e.reply, error: e.error, failed, streaming: false },
    ];
  });
  const { title, assistant, archived } = data;
  current = { id, title, assistant, archived, entries };
  renderConversation();
  closeList();
}

// 一覧でタイトル変更やアーカイブをした会話が表示中なら、反映する
function applyChange(summary) {
  if (current.id !== summary.id) return;
  // アーカイブした会話は表示から外す(返答中は外さず、読むだけにする)
  if (summary.archived && !current.archived && !sending) {
    startNewConversation();
    return;
  }
  current.title = summary.title;
  current.archived = summary.archived;
  renderConversation();
}

async function send() {
  const text = input.value;
  if (sending || input.disabled || !text.trim()) return;
  input.value = "";

  const userEntry = { role: "user", text, error: null, failed: false, streaming: false };
  const replyEntry = { role: "assistant", text: "", error: null, failed: false, streaming: true };
  // 返答中は別の会話に切り替えられないので、最後まで同じ会話を指す
  const conversation = current;
  const body = { message: text, conversation_id: conversation.id };
  conversation.entries.push(userEntry, replyEntry);
  appendEntry(userEntry);
  appendEntry(replyEntry);
  scrollToBottom();

  sending = true;
  updateSending();
  let result = {};
  try {
    result = await streamReply(body, (delta) => {
      replyEntry.text += delta;
      updateEntry(replyEntry);
    });
    if (result.type === "error") throw new Error(result.message);
  } catch (error) {
    // 失敗した往復は次から送らず、続けて会話できるようにする
    replyEntry.error = error.message;
    userEntry.failed = replyEntry.failed = true;
  }
  replyEntry.streaming = false;
  updateEntry(replyEntry);
  if (result.conversation_id) {
    conversation.id = result.conversation_id;
    // 一覧と同じタイトルを表示する(取得できなくても会話は続けられる)
    try {
      const url = `/api/conversations/${encodeURIComponent(conversation.id)}`;
      conversation.title = (await api("GET", url)).title;
    } catch {
      // 次に開いたときに表示される
    }
  }
  if (result.save_error) {
    replyEntry.error = [replyEntry.error, `保存できませんでした: ${result.save_error}`]
      .filter(Boolean)
      .join("\n");
    updateEntry(replyEntry);
  }
  sending = false;
  if (title && current === conversation) {
    title.textContent = conversation.title ?? "新しい会話";
    title.title = title.textContent;
  }
  updateSending();
  input?.focus();
}

// 返答を受け取り、断片ごとに onDelta を呼ぶ。最後に届く done か error の行を返す。
// 最後まで受け取れなければ、会話欄に出す文言で例外を投げる
async function streamReply(body, onDelta) {
  let response;
  try {
    response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("サーバーに接続できません");
  }
  if (!response.ok) {
    throw new Error(await errorMessage(response));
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
      else if (event.type === "error" || event.type === "done") return event;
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
    speaker.textContent = currentAssistant()?.name ?? "";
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
  if (!sendButton) return;
  sendButton.disabled = sending || input.disabled;
  newButton.disabled = sending;
}

function button(label, onClick) {
  const el = document.createElement("button");
  el.type = "button";
  el.textContent = label;
  el.addEventListener("click", onClick);
  return el;
}

function scrollToBottom() {
  if (log) log.scrollTop = log.scrollHeight;
}
