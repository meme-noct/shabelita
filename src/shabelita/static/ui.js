// Preact で画面を書くための共通部品。
import { h } from "preact";
import { useEffect, useReducer } from "preact/hooks";
import htm from "htm";

// JSX の代わりにタグ付きテンプレートで書く(ビルド工程を持たないため)
export const html = htm.bind(h);

const dateTimeFormat = new Intl.DateTimeFormat("ja-JP", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});

// サーバーから届いた日時の文字列を、画面に出す形にする
export function formatDateTime(text) {
  return dateTimeFormat.format(new Date(text));
}

// 画面を作り直しても保ちたい状態の入れ物。部品が消えても中身は残る
export function createStore(initial) {
  let state = initial;
  const listeners = new Set();
  return {
    get: () => state,
    // 変更する項目だけを渡す。今の状態から決めるときは関数を渡す
    set(change) {
      const patch = typeof change === "function" ? change(state) : change;
      state = { ...state, ...patch };
      listeners.forEach((listener) => listener());
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}

// 入れ物の状態を読み、変わったら描き直す
export function useStore(store) {
  const [, rerender] = useReducer((n) => n + 1, 0);
  useEffect(() => store.subscribe(rerender), [store]);
  return store.get();
}
