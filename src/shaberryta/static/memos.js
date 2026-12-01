// メモの一覧・作成・編集・削除。
import { api } from "./api.js";

const form = document.getElementById("memo-form");
const input = document.getElementById("memo-input");
const list = document.getElementById("memo-list");
const errorBox = document.getElementById("memo-error");

const dateFormat = new Intl.DateTimeFormat("ja-JP", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});

export function initMemos() {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const body = input.value;
    if (!body.trim()) return;
    await run(async () => {
      await api("POST", "/api/memos", { body });
      input.value = "";
    });
  });
  submitOnCtrlEnter(input, () => form.requestSubmit());
  run(async () => {});
}

// 操作を実行し、一覧を読み直す。失敗したらエラーを表示する
async function run(action) {
  try {
    await action();
    render(await api("GET", "/api/memos"));
    showError(null);
  } catch (error) {
    showError(error.message);
  }
}

function showError(message) {
  errorBox.hidden = !message;
  errorBox.textContent = message ?? "";
}

function render(memos) {
  list.replaceChildren(...memos.map(renderItem));
  if (memos.length === 0) {
    const empty = document.createElement("li");
    empty.className = "muted";
    empty.textContent = "メモはありません";
    list.append(empty);
  }
}

function renderItem(memo) {
  const item = document.createElement("li");
  item.className = "memo-item";

  const body = document.createElement("div");
  body.className = "memo-body";
  body.textContent = memo.body;

  const meta = document.createElement("div");
  meta.className = "memo-meta";
  const updated = document.createElement("span");
  updated.textContent = `更新 ${dateFormat.format(new Date(memo.updated_at))}`;
  const actions = document.createElement("div");
  actions.className = "memo-actions";
  actions.append(
    button("編集", () => startEdit(item, memo)),
    button("削除", () => {
      if (confirm("このメモを削除しますか？")) {
        run(() => api("DELETE", `/api/memos/${encodeURIComponent(memo.id)}`));
      }
    }),
  );
  meta.append(updated, actions);

  item.append(body, meta);
  return item;
}

function startEdit(item, memo) {
  const editor = document.createElement("textarea");
  editor.rows = Math.max(3, memo.body.split("\n").length);
  editor.value = memo.body;

  const save = () => {
    if (!editor.value.trim()) return;
    run(() =>
      api("PUT", `/api/memos/${encodeURIComponent(memo.id)}`, { body: editor.value }),
    );
  };
  submitOnCtrlEnter(editor, save);

  const actions = document.createElement("div");
  actions.className = "form-actions";
  const saveButton = button("保存", save);
  saveButton.type = "submit";
  actions.append(
    button("キャンセル", () => item.replaceWith(renderItem(memo))),
    saveButton,
  );

  item.replaceChildren(editor, actions);
  editor.focus();
}

function button(label, onClick) {
  const el = document.createElement("button");
  el.type = "button";
  el.textContent = label;
  el.addEventListener("click", onClick);
  return el;
}

function submitOnCtrlEnter(textarea, submit) {
  textarea.addEventListener("keydown", (event) => {
    // 日本語入力の変換確定中の Enter は無視する
    if (event.isComposing) return;
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      submit();
    }
  });
}
