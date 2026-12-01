// 会話の一覧: 検索、開く、タイトル変更、アーカイブ、削除。
// 会話の内容が通常モードに残らないよう、うちの子の表示部分の中にだけ描く。
import { useEffect, useRef, useState } from "preact/hooks";
import { api } from "./api.js";
import { createStore, html, useStore } from "./ui.js";

// 一覧とアーカイブの切り替えと検索語は、画面を作り直しても保つ
const prefs = createStore({ archived: false, query: "" });

const dateFormat = new Intl.DateTimeFormat("ja-JP", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});

function conversationUrl(conversation) {
  return `/api/conversations/${encodeURIComponent(conversation.id)}`;
}

export function History({ busy, onBack, onOpen, onChanged, onDeleted }) {
  const { archived, query } = useStore(prefs);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [version, setVersion] = useState(0); // 増やすと読み直す

  useEffect(() => {
    let latest = true; // 検索が重なったとき、最後の結果だけを表示する
    const params = new URLSearchParams({ archived, q: query });
    api("GET", `/api/conversations?${params}`).then(
      (result) => {
        if (!latest) return;
        setData(result);
        setError(
          result.broken_files.length ? `読めない会話があります: ${result.broken_files.join(", ")}` : null,
        );
      },
      (e) => {
        if (latest) setError(e.message);
      },
    );
    return () => {
      latest = false;
    };
  }, [archived, query, version]);

  // 操作を実行し、一覧を読み直す。失敗したらエラーを表示し、false を返す
  async function run(action) {
    try {
      await action();
    } catch (e) {
      setError(e.message);
      return false;
    }
    setVersion((v) => v + 1);
    return true;
  }

  const actions = {
    async open(conversation) {
      if (busy) {
        setError("返答が終わるまで、ほかの会話は開けません");
        return;
      }
      try {
        await onOpen(conversation.id);
      } catch (e) {
        setError(e.message);
      }
    },
    patch: (conversation, change) =>
      run(async () => onChanged(await api("PATCH", conversationUrl(conversation), change))),
    remove: (conversation) =>
      run(async () => {
        await api("DELETE", conversationUrl(conversation));
        onDeleted(conversation.id);
      }),
  };

  const conversations = data?.conversations ?? [];
  return html`
    <div class="history">
      <div class="history-header">
        <button type="button" aria-pressed=${String(!archived)} onClick=${() => prefs.set({ archived: false })}>
          会話
        </button>
        <button type="button" aria-pressed=${String(archived)} onClick=${() => prefs.set({ archived: true })}>
          アーカイブ
        </button>
        <span class="history-spacer"></span>
        <button type="button" onClick=${onBack}>戻る</button>
      </div>
      <input
        type="search"
        placeholder="タイトル・本文・名前で検索"
        autocomplete="off"
        value=${query}
        onInput=${(event) => prefs.set({ query: event.currentTarget.value })}
      />
      <p class="error" hidden=${!error}>${error ?? ""}</p>
      <ul class="history-list">
        ${conversations.map(
          (c) => html`<${HistoryItem} key=${c.id} conversation=${c} actions=${actions} />`,
        )}
        ${data &&
        conversations.length === 0 &&
        html`<li class="muted">${query.trim() ? "見つかりません" : "会話はありません"}</li>`}
      </ul>
    </div>
  `;
}

// 確認や入力は画面内で行う(ダイアログは、表示中に通常モードへ戻れなくなるため使わない)
function HistoryItem({ conversation, actions }) {
  const [mode, setMode] = useState("view"); // view | rename | confirmDelete

  if (mode === "rename") {
    return html`
      <li class="history-item">
        <${RenameForm}
          title=${conversation.title}
          onSave=${async (title) => {
            if (await actions.patch(conversation, { title })) setMode("view");
          }}
          onCancel=${() => setMode("view")}
        />
      </li>
    `;
  }

  return html`
    <li class="history-item">
      <button type="button" class="history-open" onClick=${() => actions.open(conversation)}>
        ${conversation.title}
      </button>
      <div class="history-meta">
        <span>
          <span class="history-speaker">${conversation.assistant.name}</span>
          ${dateFormat.format(new Date(conversation.updated_at))}
        </span>
        <div class="history-actions">${itemActions(conversation, mode, setMode, actions)}</div>
      </div>
    </li>
  `;
}

function itemActions(conversation, mode, setMode, actions) {
  if (mode === "confirmDelete") {
    return html`
      <span>元に戻せません。</span>
      <button type="button" onClick=${() => actions.remove(conversation)}>削除する</button>
      <button type="button" onClick=${() => setMode("view")}>キャンセル</button>
    `;
  }
  const rename = html`<button type="button" onClick=${() => setMode("rename")}>名前変更</button>`;
  if (conversation.archived) {
    return html`
      ${rename}
      <button type="button" onClick=${() => actions.patch(conversation, { archived: false })}>元に戻す</button>
      <button type="button" onClick=${() => setMode("confirmDelete")}>削除</button>
    `;
  }
  return html`
    ${rename}
    <button type="button" onClick=${() => actions.patch(conversation, { archived: true })}>アーカイブ</button>
  `;
}

function RenameForm({ title, onSave, onCancel }) {
  const [value, setValue] = useState(title);
  const editor = useRef(null);
  useEffect(() => editor.current.focus(), []);
  return html`
    <form
      onSubmit=${(event) => {
        event.preventDefault();
        onSave(value);
      }}
    >
      <input
        ref=${editor}
        maxlength="200"
        autocomplete="off"
        placeholder="空にすると最初の発言がタイトルになります"
        value=${value}
        onInput=${(event) => setValue(event.currentTarget.value)}
        onKeyDown=${(event) => {
          // 日本語入力の変換確定の Enter では保存しない
          if (event.key === "Enter" && event.isComposing) event.preventDefault();
        }}
      />
      <div class="form-actions">
        <button type="button" onClick=${onCancel}>キャンセル</button>
        <button type="submit">保存</button>
      </div>
    </form>
  `;
}
