// 追加システムプロンプトの入力欄。保存した内容は、会話のたびにシステムプロンプトの末尾へ付け足される。
// 書きかけは通常モードへ戻っても保つ(再読み込みすると、保存した内容に戻る)。
import { useEffect } from "preact/hooks";
import { api } from "./api.js";
import { createStore, html, useStore } from "./ui.js";

const URL = "/api/preferences";

const store = createStore({
  saved: null, // 保存されている内容。読み込むまで null
  draft: "",
  saving: false,
  error: null,
});

let sequence = 0; // 読み込みと保存が重なったとき、古い読み込みの結果を捨てる

const isDirty = ({ saved, draft }) => saved !== null && draft !== saved;

// 手で直したファイルも反映できるよう、書きかけがなければ表示のたびに読み直す
async function load() {
  if (store.get().saving) return;
  const current = ++sequence;
  try {
    const { extra_prompt } = await api("GET", URL);
    if (current !== sequence) return;
    // 書きかけは残し、保存されている内容だけを更新する
    store.set((state) => ({
      saved: extra_prompt,
      draft: isDirty(state) ? state.draft : extra_prompt,
      error: null,
    }));
  } catch (e) {
    if (current === sequence) store.set({ error: `読み込めませんでした: ${e.message}` });
  }
}

async function save() {
  const { draft, saving } = store.get();
  if (saving) return;
  sequence += 1;
  store.set({ saving: true, error: null });
  try {
    const { extra_prompt } = await api("PUT", URL, { extra_prompt: draft });
    store.set({ saved: extra_prompt, saving: false });
  } catch (e) {
    store.set({ saving: false, error: `保存できませんでした: ${e.message}` });
  }
}

export function Instruction() {
  const state = useStore(store);
  const { saved, draft, saving, error } = state;
  const dirty = isDirty(state);

  useEffect(() => {
    load();
  }, []);

  return html`
    <details class="instruction">
    <summary class="instruction-label">
      追加システムプロンプト
      <span class="muted" role="status">${dirty ? "(未保存の変更があります)" : ""}</span>
    </summary>
    <form
      class="instruction-form"
      onSubmit=${(event) => {
        event.preventDefault();
        save();
      }}
    >
      <div class="instruction-row">
        <textarea
          aria-label="追加システムプロンプト"
          rows="2"
          placeholder="システムプロンプトの末尾に付け足す内容"
          disabled=${saved === null}
          value=${draft}
          onInput=${(event) => store.set({ draft: event.currentTarget.value })}
        ></textarea>
        <button type="submit" disabled=${!dirty || saving}>保存</button>
      </div>
      <p class="error" hidden=${!error}>${error ?? ""}</p>
    </form>
    </details>
  `;
}
