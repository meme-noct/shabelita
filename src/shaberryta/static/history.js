// 会話の一覧: 検索、開く、タイトル変更、アーカイブ、削除。
// 会話の内容が通常モードに残らないよう、要素はうちの子の表示部分の中だけに作る。
import { api } from "./api.js";

// 一覧とアーカイブの切り替えと検索語は、画面を作り直しても保つ
let archived = false;
let query = "";

const dateFormat = new Intl.DateTimeFormat("ja-JP", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});

export function buildHistory({ isBusy, onBack, onOpen, onChanged, onDeleted }) {
  const root = document.createElement("div");
  root.className = "history";

  const header = document.createElement("div");
  header.className = "history-header";
  const activeTab = button("会話", () => switchTab(false));
  const archiveTab = button("アーカイブ", () => switchTab(true));
  const spacer = document.createElement("span");
  spacer.className = "history-spacer";
  header.append(activeTab, archiveTab, spacer, button("戻る", onBack));

  const search = document.createElement("input");
  search.type = "search";
  search.placeholder = "タイトル・本文・名前で検索";
  search.autocomplete = "off";
  search.value = query;
  search.addEventListener("input", () => {
    query = search.value;
    reload();
  });

  const errorBox = document.createElement("p");
  errorBox.className = "error";
  errorBox.hidden = true;

  const list = document.createElement("ul");
  list.className = "history-list";

  root.append(header, search, errorBox, list);

  let sequence = 0; // 検索が重なったとき、最後の結果だけを表示する

  function switchTab(next) {
    archived = next;
    reload();
  }

  async function reload() {
    activeTab.setAttribute("aria-pressed", String(!archived));
    archiveTab.setAttribute("aria-pressed", String(archived));
    const requested = ++sequence;
    const params = new URLSearchParams({ archived, q: query });
    try {
      const data = await api("GET", `/api/conversations?${params}`);
      if (requested !== sequence) return;
      list.replaceChildren(...data.conversations.map(renderItem));
      if (data.conversations.length === 0) {
        const empty = document.createElement("li");
        empty.className = "muted";
        empty.textContent = query.trim() ? "見つかりません" : "会話はありません";
        list.append(empty);
      }
      showError(
        data.broken_files.length ? `読めない会話があります: ${data.broken_files.join(", ")}` : null,
      );
    } catch (error) {
      if (requested === sequence) showError(error.message);
    }
  }

  // 操作を実行し、一覧を読み直す。失敗したらエラーを表示する
  async function run(action) {
    try {
      await action();
    } catch (error) {
      showError(error.message);
      return;
    }
    await reload();
  }

  function showError(message) {
    errorBox.hidden = !message;
    errorBox.textContent = message ?? "";
  }

  function url(conversation) {
    return `/api/conversations/${encodeURIComponent(conversation.id)}`;
  }

  function patch(conversation, change) {
    return run(async () => onChanged(await api("PATCH", url(conversation), change)));
  }

  function renderItem(conversation) {
    const item = document.createElement("li");
    item.className = "history-item";

    const open = button(conversation.title, async () => {
      if (isBusy()) {
        showError("返答が終わるまで、ほかの会話は開けません");
        return;
      }
      try {
        await onOpen(conversation.id);
      } catch (error) {
        showError(error.message);
      }
    });
    open.className = "history-open";

    const meta = document.createElement("div");
    meta.className = "history-meta";
    const info = document.createElement("span");
    const speaker = document.createElement("span");
    speaker.className = "history-speaker";
    speaker.textContent = conversation.assistant.name;
    info.append(speaker, dateFormat.format(new Date(conversation.updated_at)));

    const actions = document.createElement("div");
    actions.className = "history-actions";
    actions.append(button("名前変更", () => startRename(item, conversation)));
    if (conversation.archived) {
      actions.append(
        button("元に戻す", () => patch(conversation, { archived: false })),
        button("削除", () => confirmDelete(actions, item, conversation)),
      );
    } else {
      actions.append(button("アーカイブ", () => patch(conversation, { archived: true })));
    }
    meta.append(info, actions);

    item.append(open, meta);
    return item;
  }

  // 確認や入力は画面内で行う(ダイアログは、表示中に通常モードへ戻れなくなるため使わない)
  function confirmDelete(actions, item, conversation) {
    const label = document.createElement("span");
    label.textContent = "元に戻せません。";
    actions.replaceChildren(
      label,
      button("削除する", () =>
        run(async () => {
          await api("DELETE", url(conversation));
          onDeleted(conversation.id);
        }),
      ),
      button("キャンセル", () => item.replaceWith(renderItem(conversation))),
    );
  }

  function startRename(item, conversation) {
    const form = document.createElement("form");
    const editor = document.createElement("input");
    editor.maxLength = 200;
    editor.autocomplete = "off";
    editor.value = conversation.title;
    editor.placeholder = "空にすると最初の発言がタイトルになります";
    editor.addEventListener("keydown", (event) => {
      // 日本語入力の変換確定の Enter では保存しない
      if (event.key === "Enter" && event.isComposing) event.preventDefault();
    });
    const actions = document.createElement("div");
    actions.className = "form-actions";
    const save = document.createElement("button");
    save.type = "submit";
    save.textContent = "保存";
    actions.append(
      button("キャンセル", () => item.replaceWith(renderItem(conversation))),
      save,
    );
    form.append(editor, actions);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      patch(conversation, { title: editor.value });
    });
    item.replaceChildren(form);
    editor.focus();
  }

  reload();
  return root;
}

function button(label, onClick) {
  const el = document.createElement("button");
  el.type = "button";
  el.textContent = label;
  el.addEventListener("click", onClick);
  return el;
}
