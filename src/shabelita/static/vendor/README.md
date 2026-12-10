# 同梱ライブラリ

ビルド工程を持たず、ネットワークなしでも画面を表示できるよう、ライブラリをここに同梱する。
`index.html` の import map で `preact` / `preact/hooks` / `htm` の名前に対応付けている。

| ファイル | パッケージ | 版 | ライセンス | npm の元ファイル |
|---|---|---|---|---|
| `preact.js` | preact | 11.2.0 | MIT(`LICENSE-preact.txt`) | `dist/preact.mjs` |
| `preact-hooks.js` | preact | 11.2.0 | MIT(`LICENSE-preact.txt`) | `hooks/dist/hooks.mjs` |
| `htm.js` | htm | 3.1.1 | Apache-2.0(`LICENSE-htm.txt`) | `dist/htm.mjs` |

## 元ファイルからの変更

- 拡張子を `.js` にした(Windows では `.mjs` が JavaScript として配信されないことがあるため)
- 末尾の `//# sourceMappingURL=...` を消した(ソースマップは同梱しない)

## 更新の手順

1. `https://registry.npmjs.org/<パッケージ>/latest` で版と `dist.integrity` を確かめる
2. `dist.tarball` を取得し、SHA-512 が `dist.integrity` と一致することを確かめる
3. 上の表の元ファイルを取り出し、同じ変更を加えて置き換える。表の版も直す
