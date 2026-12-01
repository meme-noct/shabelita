# しゃべりーた

普段は無機質なダッシュボード、ボタン一つでうちの子の画面に変わる Web アプリ。

- 通常モード: メモと、プラグインで項目を増やせる情報パネル
- うちの子モード: 立ち絵が現れ、OpenRouter 経由の LLM で会話できる。同じボタンで即座に通常モードへ戻る

## 状態

実装中。通常モードの画面(メモ、情報パネル)、モード切り替え、うちの子モードの立ち絵と会話まで動く。詳しくは [REQUIREMENTS.md](REQUIREMENTS.md) を参照。

## 動作要件

- Webブラウザ
- Python
- [uv](https://docs.astral.sh/uv/)

## 起動

```powershell
uv sync
uv run shaberryta
```

ブラウザで <http://127.0.0.1:37283/> を開く。

### 設定

- `config.example.toml` を `config.toml` にコピーして編集する。ファイルがなければ既定値で動く
- API キーなどの秘密情報は `.env` に書く
- 起動環境に関わる値は環境変数で指定する(`.env` に書いてもよい)

| 環境変数 | 内容 | 既定値 |
| --- | --- | --- |
| `SHABERRYTA_HOST` | 待ち受けアドレス | `127.0.0.1` |
| `SHABERRYTA_PORT` | 待ち受けポート | `37283` |
| `SHABERRYTA_CONFIG` | 設定ファイルの場所 | `config.toml` |
| `OPENROUTER_API_KEY` | OpenRouter の API キー(会話に使う。`.env` に書く) | なし |

### Docker で動かす場合の注意

このアプリは認証を持たない。コンテナ内では `SHABERRYTA_HOST=0.0.0.0` で待ち受け、コンテナのポートは**ホストの `127.0.0.1` にだけ公開する**こと。

```powershell
docker run -e SHABERRYTA_HOST=0.0.0.0 -p 127.0.0.1:37283:37283 ...
```

`-p 37283:37283` のように書くと、同じネットワークの他の端末からも接続できてしまう。

## うちの子モード

Web UI右上の田マークをクリックすると表示される。

### 会話

`.env` に OpenRouter の API キーを書き、`config.toml` の `[chat]` でモデルを、`[character]` で名前と口調の指示を設定する。

```dotenv
OPENROUTER_API_KEY=sk-or-...
```

- 会話履歴はページを開いている間だけ保持する。再読み込みすると消える
- LLM には、今回の発言に加えて直前の `max_turns` 往復だけを送る
- API の失敗やクレジット切れは会話欄に表示される。失敗した往復は次から LLM へ送らない

### 立ち絵

デフォルトの立ち絵(MOSS-Image-SFTで生成)が `portraits/` に入っている。
差し替えるときは `portraits/` を書き換えず、別のフォルダに画像を置いて `config.toml` で指定する。

```toml
[character]
portrait_dir = "waifu"   # 相対パスは起動したフォルダから
```

画像は [SillyTavern](https://docs.sillytavern.app/extensions/expression-images/) の表情画像と同じ規約で、指定したフォルダの直下に置く。SillyTavern 用の表情セットはそのまま置ける。

```text
waifu/
  neutral.png   ← 基本の立ち絵(PNG がなければ neutral.webp)
  joy.png       ← 表情の差分(対応は未定)
```

- 画像がなければ仮の表示になる
- 差し替えた画像は、次にうちの子モードへ切り替えたときに反映される

## 情報パネルのプラグイン

組み込みのプラグインは `pc_status`(CPU・メモリ・ディスクの使用状況)。

自作するときは、`plugins/<名前>.py` に `collect` 関数を書き、`config.toml` の `[panel] plugins` にモジュール名を足して再起動する。組み込みと同じ名前だった場合は追加モジュールが優先される。

```python
from shaberryta.panel import Item

TITLE = "あいさつ"       # 表示名(省略するとプラグイン名)
DEFAULT_INTERVAL = 60   # 更新間隔の秒数(省略すると 60)


def collect(options):
    # options には [plugins.<名前>] の設定(interval と title を除く)が入る
    return [Item("挨拶", options.get("greeting", "こんにちは"))]
```

- 1つのプラグインが複数の `Item` を返せる
- 通信を伴う処理は `async def collect(options)` でもよい
- 例外を出したり 10 秒以内に返らなかったりすると、そのプラグインの欄にエラーが出る。他の項目は動き続ける
- `async` でない `collect` は時間切れになっても止められないため、終わるまで同じプラグインは重ねて呼ばない。通信などには時間制限を付ける
- 結果は更新間隔のあいだ使い回されるので、タブを複数開いても呼び出し回数は増えない

## 開発

```powershell
uv run pytest
uv run ruff check
```
