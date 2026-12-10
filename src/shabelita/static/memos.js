// メモの一覧・作成・編集・並べ替え(ドラッグ&ドロップ)・アーカイブ・削除。
// うちの子モードでも表示するため、確認や入力は画面内で行う
// (ダイアログは、表示中に通常モードへ戻れなくなるため使わない)。
import { render } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { api } from "./api.js";
import { formatDateTime, html } from "./ui.js";

export function initMemos(container) {
  render(html`<${Memos} />`, container);
}

function memoUrl(memo) {
  return `/api/memos/${encodeURIComponent(memo.id)}`;
}

// Ctrl+Enter(Mac では Cmd+Enter)で submit を呼ぶ keydown の処理
function onCtrlEnter(submit) {
  return (event) => {
    // 日本語入力の変換確定中の Enter は無視する
    if (event.isComposing) return;
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      submit();
    }
  };
}

function Memos() {
  const [memos, setMemos] = useState(null);
  const [error, setError] = useState(null);
  const [draft, setDraft] = useState("");
  const [archived, setArchived] = useState(false);
  const [dragId, setDragId] = useState(null);
  const [overId, setOverId] = useState(null);

  // 操作を実行し、一覧を読み直す。失敗したらエラーを表示し、false を返す
  async function run(action) {
    try {
      await action();
      setMemos(await api("GET", `/api/memos?archived=${archived}`));
      setError(null);
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    }
  }

  useEffect(() => {
    setMemos(null);
    run(async () => {});
  }, [archived]);

  async function add() {
    const body = draft;
    if (!body.trim()) return;
    if (await run(() => api("POST", "/api/memos", { body }))) setDraft("");
  }

  // ドロップしたメモを、ドロップ先のメモの位置へ移す
  async function drop(targetId) {
    const from = memos.findIndex((m) => m.id === dragId);
    const to = memos.findIndex((m) => m.id === targetId);
    setDragId(null);
    setOverId(null);
    if (from < 0 || to < 0 || from === to) return;
    const ids = memos.map((m) => m.id);
    ids.splice(to, 0, ...ids.splice(from, 1));
    await run(() => api("POST", "/api/memos/order", { ids }));
  }

  const actions = {
    update: (memo, body) => run(() => api("PUT", memoUrl(memo), { body })),
    archive: (memo, value) => run(() => api("PATCH", memoUrl(memo), { archived: value })),
    remove: (memo) => run(() => api("DELETE", memoUrl(memo))),
  };
  const drag = {
    id: dragId,
    overId,
    start: setDragId,
    over: setOverId,
    end: () => {
      setDragId(null);
      setOverId(null);
    },
    drop,
  };

  return html`
    <div class="memo-tabs">
      <button type="button" aria-pressed=${String(!archived)} onClick=${() => setArchived(false)}>
        メモ
      </button>
      <button type="button" aria-pressed=${String(archived)} onClick=${() => setArchived(true)}>
        アーカイブ
      </button>
    </div>
    <form
      class="memo-form"
      hidden=${archived}
      onSubmit=${(event) => {
        event.preventDefault();
        add();
      }}
    >
      <textarea
        rows="3"
        placeholder="新しいメモ(Ctrl+Enter で追加)"
        value=${draft}
        onInput=${(event) => setDraft(event.currentTarget.value)}
        onKeyDown=${onCtrlEnter(add)}
      ></textarea>
      <div class="form-actions">
        <button type="submit">追加</button>
      </div>
    </form>
    <p class="error" hidden=${!error}>${error ?? ""}</p>
    <ul class="memo-list">
      ${memos?.map(
        (memo) =>
          html`<${MemoItem} key=${memo.id} memo=${memo} actions=${actions} drag=${archived ? null : drag} />`,
      )}
      ${memos?.length === 0 &&
      html`<li class="muted">${archived ? "アーカイブしたメモはありません" : "メモはありません"}</li>`}
    </ul>
  `;
}

function MemoItem({ memo, actions, drag }) {
  const [mode, setMode] = useState("view"); // view | edit | confirmDelete

  if (mode === "edit") {
    return html`
      <li class="memo-item">
        <${MemoEditor}
          body=${memo.body}
          onSave=${async (body) => {
            if (await actions.update(memo, body)) setMode("view");
          }}
          onCancel=${() => setMode("view")}
        />
      </li>
    `;
  }

  // 並べ替えはつまみ(ハンドル)からだけ始められる。本文の文字選択を邪魔しないため
  const dragging = drag?.id === memo.id;
  const dropTarget = drag?.id && !dragging && drag.overId === memo.id;
  return html`
    <li
      class=${`memo-item${dragging ? " dragging" : ""}${dropTarget ? " drop-target" : ""}`}
      onDragOver=${drag &&
      ((event) => {
        if (!drag.id) return;
        event.preventDefault();
        drag.over(memo.id);
      })}
      onDrop=${drag &&
      ((event) => {
        event.preventDefault();
        drag.drop(memo.id);
      })}
    >
      ${drag &&
      html`<span
        class="memo-handle"
        draggable="true"
        title="ドラッグして並べ替え"
        aria-label="ドラッグして並べ替え"
        onDragStart=${(event) => {
          event.dataTransfer.effectAllowed = "move";
          event.dataTransfer.setData("text/plain", memo.id);
          event.dataTransfer.setDragImage(event.currentTarget.closest("li"), 0, 0);
          drag.start(memo.id);
        }}
        onDragEnd=${drag.end}
        >⠿</span
      >`}
      <div class="memo-body">${memo.body}</div>
      <div class="memo-meta">
        <span>更新 ${formatDateTime(memo.updated_at)}</span>
        <div class="memo-actions">
          ${mode === "confirmDelete"
            ? html`
                <span>元に戻せません。</span>
                <button type="button" onClick=${() => actions.remove(memo)}>削除する</button>
                <button type="button" onClick=${() => setMode("view")}>キャンセル</button>
              `
            : memo.archived
              ? html`
                  <button type="button" onClick=${() => actions.archive(memo, false)}>元に戻す</button>
                  <button type="button" onClick=${() => setMode("confirmDelete")}>削除</button>
                `
              : html`
                  <button type="button" onClick=${() => setMode("edit")}>編集</button>
                  <button type="button" onClick=${() => actions.archive(memo, true)}>アーカイブ</button>
                `}
        </div>
      </div>
    </li>
  `;
}

function MemoEditor({ body, onSave, onCancel }) {
  const [value, setValue] = useState(body);
  const editor = useRef(null);
  useLayoutEffect(() => editor.current.focus(), []);

  function save() {
    if (value.trim()) onSave(value);
  }

  return html`
    <form
      onSubmit=${(event) => {
        event.preventDefault();
        save();
      }}
    >
      <textarea
        ref=${editor}
        rows=${Math.max(3, body.split("\n").length)}
        value=${value}
        onInput=${(event) => setValue(event.currentTarget.value)}
        onKeyDown=${onCtrlEnter(save)}
      ></textarea>
      <div class="form-actions">
        <button type="button" onClick=${onCancel}>キャンセル</button>
        <button type="submit">保存</button>
      </div>
    </form>
  `;
}
