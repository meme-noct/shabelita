// うちの子モードの表示部分(立ち絵と会話欄)。
// 通常モードの画面に一切残さないよう、切り替えのたびに作り直し、戻るときは DOM から取り除く。
// 表示中の会話などの状態は部品ではなく store に持たせ、作り直したときもそこから描く。
// 再読み込みすると、新しい会話から始まる。
import { render } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { api, conversationUrl, streamChat } from "./api.js";
import { History } from "./history.js";
import { Instruction } from "./instruction.js";
import { createStore, html, useStore } from "./ui.js";

// 会話と発言を区別する番号(画面の中だけで使う)
let nextKey = 0;

// 表示している会話。id と assistant が null なら、まだ保存していない新しい会話
function newConversation() {
  return { key: ++nextKey, id: null, title: null, assistant: null, archived: false, entries: [] };
}

function newEntry(role, text, fields = {}) {
  return { key: ++nextKey, role, text, error: null, failed: false, streaming: false, ...fields };
}

const store = createStore({
  current: newConversation(),
  defaultAssistant: null, // 新しい会話の相手
  sending: false,
  showingList: false,
  // 画面の配置。null は既定の大きさ(通常モードへ戻っても保つ)
  layout: { width: null, figureHeight: null, figureOpen: true },
});

let openSequence = 0; // 会話を開く操作が重なったとき、最後のものだけを反映する
let host = null; // 表示中だけ存在する、部品を描く場所

export function mountAssistant(container) {
  if (host) return;
  host = document.createElement("div");
  host.className = "assistant-root";
  container.append(host);
  render(html`<${AssistantView} />`, host);
  loadAssistant();
}

export function unmountAssistant() {
  if (!host) return;
  render(null, host);
  host.remove();
  host = null;
}

// ---- 状態の変更 ----

// 続けられない会話なら、その理由を返す
function readOnlyReason(conversation) {
  if (conversation.archived) {
    return "アーカイブした会話です。続けるには、会話一覧で元に戻してください";
  }
  if (conversation.assistant && !conversation.assistant.available) {
    return `アシスタント(assistants/${conversation.assistant.folder})を読み込めないため、読み取り専用になります`;
  }
  return null;
}

// key の会話が表示中のときだけ変更する(返答中に別の会話へ移った後の更新は捨てる)
function updateConversation(key, change) {
  store.set(({ current }) => (current.key === key ? { current: { ...current, ...change(current) } } : {}));
}

function updateEntries(conversationKey, entryKeys, change) {
  updateConversation(conversationKey, ({ entries }) => ({
    entries: entries.map((e) => (entryKeys.includes(e.key) ? { ...e, ...change(e) } : e)),
  }));
}

function startNewConversation() {
  openSequence += 1;
  store.set({ current: newConversation() });
}

async function loadAssistant() {
  if (store.get().defaultAssistant !== null) return;
  try {
    store.set({ defaultAssistant: await api("GET", "/api/assistant") });
  } catch {
    // 次に切り替えたときに読み直す
  }
}

// 一覧で開いた会話を表示する。失敗したら例外を投げる(一覧がエラーを表示する)
async function openConversation(id) {
  if (store.get().sending) return;
  const sequence = ++openSequence;
  const data = await api("GET", conversationUrl(id));
  if (sequence !== openSequence || store.get().sending) return;
  const entries = data.exchanges.flatMap((e) => {
    const failed = e.error !== null;
    return [newEntry("user", e.user, { failed }), newEntry("assistant", e.reply, { error: e.error, failed })];
  });
  const { title, assistant, archived } = data;
  store.set({
    current: { ...newConversation(), id, title, assistant, archived, entries },
    showingList: false,
  });
}

// 一覧でタイトル変更やアーカイブをした会話が表示中なら、反映する
function applyChange(summary) {
  const { current, sending } = store.get();
  if (current.id !== summary.id) return;
  // アーカイブした会話は表示から外す(返答中は外さず、読むだけにする)
  if (summary.archived && !current.archived && !sending) {
    startNewConversation();
    return;
  }
  updateConversation(current.key, () => ({ title: summary.title, archived: summary.archived }));
}

function applyDelete(id) {
  if (store.get().current.id === id) startNewConversation();
}

// 発言を送り、返答を受け取る。送れたら true を返す
function send(text) {
  const { current, sending } = store.get();
  if (sending || readOnlyReason(current) || !text.trim()) return false;
  receiveReply(current, text);
  return true;
}

async function receiveReply(conversation, text) {
  const { key } = conversation;
  const user = newEntry("user", text);
  const reply = newEntry("assistant", "", { streaming: true });
  store.set({ sending: true });
  updateConversation(key, ({ entries }) => ({ entries: [...entries, user, reply] }));

  let result = {};
  let error = null;
  try {
    result = await streamChat({ message: text, conversation_id: conversation.id }, (delta) => {
      updateEntries(key, [reply.key], (e) => ({ text: e.text + delta }));
    });
    if (result.type === "error") error = result.message;
  } catch (e) {
    error = e.message;
  }
  // 失敗した往復は次から送らず、続けて会話できるようにする(保存の失敗は返答の失敗にしない)
  const failed = error !== null;
  if (result.save_error) {
    error = [error, `保存できませんでした: ${result.save_error}`].filter(Boolean).join("\n");
  }
  updateEntries(key, [reply.key], () => ({ streaming: false, error }));
  if (failed) updateEntries(key, [user.key, reply.key], () => ({ failed: true }));

  if (result.conversation_id) {
    const id = result.conversation_id;
    updateConversation(key, () => ({ id }));
    // 一覧と同じタイトルを表示する(取得できなくても会話は続けられる)
    try {
      const { title } = await api("GET", conversationUrl(id));
      updateConversation(key, () => ({ title }));
    } catch {
      // 次に開いたときに表示される
    }
  }
  store.set({ sending: false });
}

// ---- 部品 ----

const setLayout = (change) => store.set(({ layout }) => ({ layout: { ...layout, ...change } }));
const clamp = (value, min, max) => Math.max(min, Math.min(value, Math.max(min, max)));

// 掴んで動かせる境界線。axis が "x" なら列の幅、"y" なら立ち絵の高さを変える
function Splitter({ axis, label, start, onResize, children }) {
  const drag = useRef(null);
  const pos = (e) => (axis === "x" ? e.clientX : e.clientY);
  return html`
    <div
      class=${`splitter splitter-${axis}`}
      role="separator"
      aria-orientation=${axis === "x" ? "vertical" : "horizontal"}
      aria-label=${label}
      tabindex="0"
      onPointerDown=${(e) => {
        if (e.target.closest("button")) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        drag.current = { from: pos(e), value: start(e.currentTarget) };
      }}
      onPointerMove=${(e) => {
        if (drag.current) onResize(drag.current.value, pos(e) - drag.current.from, e.currentTarget);
      }}
      onPointerUp=${() => (drag.current = null)}
      onPointerCancel=${() => (drag.current = null)}
      onKeyDown=${(e) => {
        const keys = axis === "x" ? ["ArrowLeft", "ArrowRight"] : ["ArrowUp", "ArrowDown"];
        const i = keys.indexOf(e.key);
        if (i < 0) return;
        e.preventDefault();
        onResize(start(e.currentTarget), (i === 0 ? -1 : 1) * 24, e.currentTarget);
      }}
    >
      ${children}
    </div>
  `;
}

function AssistantView() {
  const { current, defaultAssistant, sending, showingList, layout } = useStore(store);
  const assistant = current.assistant ?? defaultAssistant;

  // 列の幅は、グリッドを持つ親の変数で渡す(戻るときに外す)
  useLayoutEffect(() => {
    const root = document.documentElement;
    if (layout.width) root.style.setProperty("--assistant-width", `${layout.width}px`);
    return () => root.style.removeProperty("--assistant-width");
  }, [layout.width]);

  return html`
    <section class="panel assistant">
      <${Splitter}
        axis="x"
        label="会話欄の幅を変える"
        start=${(el) => el.parentElement.offsetWidth}
        onResize=${(value, delta) =>
          setLayout({ width: clamp(value - delta, 320, window.innerWidth - 520) })}
      />
      ${layout.figureOpen &&
      html`<div
        class="assistant-figure"
        style=${layout.figureHeight ? { flex: `0 0 ${layout.figureHeight}px` } : null}
      >
        ${assistant && html`<${Portrait} key=${assistant.folder} assistant=${assistant} />`}
      </div>`}
      <${Splitter}
        axis="y"
        label="立ち絵の高さを変える"
        start=${(el) => el.previousElementSibling?.offsetHeight ?? 0}
        onResize=${(value, delta, el) =>
          layout.figureOpen &&
          setLayout({ figureHeight: clamp(value + delta, 80, el.parentElement.offsetHeight - 260) })}
      >
        <button type="button" aria-expanded=${layout.figureOpen} onClick=${() => setLayout({ figureOpen: !layout.figureOpen })}>
          ${layout.figureOpen ? "▲ 立ち絵をたたむ" : "▼ 立ち絵を開く"}
        </button>
      <//>
      <div class="assistant-chat">
        <${ChatView}
          hidden=${showingList}
          conversation=${current}
          speaker=${assistant?.name ?? ""}
          sending=${sending}
        />
        ${showingList &&
        html`<${History}
          busy=${sending}
          onBack=${() => store.set({ showingList: false })}
          onOpen=${openConversation}
          onChanged=${applyChange}
          onDeleted=${applyDelete}
        />`}
      </div>
    </section>
  `;
}

// 立ち絵。画像がなければ仮の表示にする(相手が変わると key で作り直す)
function Portrait({ assistant }) {
  const [status, setStatus] = useState("loading");
  if (status === "error") {
    return html`
      <div class="portrait-placeholder">
        <svg viewBox="0 0 100 140" aria-hidden="true">
          <circle cx="50" cy="38" r="24" />
          <path d="M8 140 C8 96 26 74 50 74 C74 74 92 96 92 140 Z" />
        </svg>
        <p class="portrait-name">${assistant.name}</p>
      </div>
    `;
  }
  return html`
    <img
      class="portrait"
      alt=""
      hidden=${status !== "loaded"}
      src=${`/api/assistants/${encodeURIComponent(assistant.folder)}/portraits/neutral`}
      onLoad=${() => setStatus("loaded")}
      onError=${() => setStatus("error")}
    />
  `;
}

function ChatView({ hidden, conversation, speaker, sending }) {
  const [text, setText] = useState("");
  const input = useRef(null);
  const wasSending = useRef(sending);
  const reason = readOnlyReason(conversation);
  const title = conversation.title ?? "新しい会話";

  // 返答を受け取り終えたら、続けて入力できるようにする
  useEffect(() => {
    if (wasSending.current && !sending) input.current?.focus();
    wasSending.current = sending;
  }, [sending]);

  function submit() {
    if (send(text)) setText("");
  }

  return html`
    <div class="chat-view" hidden=${hidden}>
      <div class="chat-header">
        <button type="button" onClick=${() => store.set({ showingList: true })}>会話一覧</button>
        <span class="chat-title" title=${title}>${title}</span>
        <button
          type="button"
          disabled=${sending}
          onClick=${() => {
            startNewConversation();
            input.current.focus();
          }}
        >
          新しい会話
        </button>
      </div>
      <${Instruction} />
      <${ChatLog} conversation=${conversation} speaker=${speaker} visible=${!hidden} />
      <p class="muted chat-notice" hidden=${!reason}>${reason ?? ""}</p>
      <form
        class="chat-form"
        onSubmit=${(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <textarea
          ref=${input}
          rows="2"
          placeholder="メッセージ(Enter で送信、Shift+Enter で改行)"
          disabled=${!!reason}
          value=${text}
          onInput=${(event) => setText(event.currentTarget.value)}
          onKeyDown=${(event) => {
            // 日本語入力の変換確定の Enter では送らない
            if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
              event.preventDefault();
              submit();
            }
          }}
        ></textarea>
        <button type="submit" disabled=${sending || !!reason}>送信</button>
      </form>
    </div>
  `;
}

function ChatLog({ conversation, speaker, visible }) {
  const log = useRef(null);
  // 末尾を見ているか。読み返しているときは勝手にスクロールしない
  const atBottom = useRef(true);
  const shown = useRef({ key: null, visible: false });

  useLayoutEffect(() => {
    // 別の会話を開いたときや、一覧から戻ったときは末尾を表示する
    if (shown.current.key !== conversation.key || (visible && !shown.current.visible)) {
      atBottom.current = true;
    }
    shown.current = { key: conversation.key, visible };
    if (atBottom.current) log.current.scrollTop = log.current.scrollHeight;
  });

  function onScroll() {
    const el = log.current;
    atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
  }

  return html`
    <ol class="chat-log" ref=${log} onScroll=${onScroll}>
      ${conversation.entries.map(
        (entry) => html`<${Entry} key=${entry.key} entry=${entry} speaker=${speaker} />`,
      )}
    </ol>
  `;
}

function Entry({ entry, speaker }) {
  const className = `chat-entry chat-${entry.role}${entry.failed ? " chat-failed" : ""}`;
  return html`
    <li class=${className}>
      ${entry.role === "assistant" && html`<div class="chat-speaker">${speaker}</div>`}
      <div class="chat-bubble" hidden=${!entry.text && !entry.streaming}>
        ${entry.text || (entry.streaming ? "…" : "")}
      </div>
      <p class="error" hidden=${!entry.error}>${entry.error ?? ""}</p>
    </li>
  `;
}
