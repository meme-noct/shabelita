# しゃべりーた

普段は無機質なダッシュボード、ボタン一つでうちの子の画面に変わる Web アプリ。

- 通常モード: メモと、プラグインで項目を増やせる情報パネル
- うちの子モード: 立ち絵が現れ、OpenRouter 経由の LLM で会話できる。同じボタンで即座に通常モードへ戻る

## 状態

実装中。通常モードの画面(メモ、情報パネル)、モード切り替え、うちの子モードの立ち絵と会話まで動く。設計は [docs/design.md](docs/design.md)、今後の予定は [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) を参照。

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

`.env` に OpenRouter の API キーを書き、`config.toml` の `[chat]` でモデルを設定する。話し相手の名前や口調は[アシスタント](#アシスタント)のフォルダで決まる。

```dotenv
OPENROUTER_API_KEY=sk-or-...
```

- 再読み込みすると新しい会話になる。何か話すまで、会話は保存されない
- API の失敗やクレジット切れは会話欄に表示される。失敗した往復も保存するが、LLM へは送らない
- LLM には、今回の発言に加えて直前の `max_turns` 往復だけを送る
- `repeat_penalty`(0〜2)を `[chat]` に書くと、同じ表現の繰り返しを抑制できる。省略するとモデルの既定に任せる

### アシスタント

話し相手の人格(名前・口調の指示・立ち絵)は `assistants/<フォルダ名>/` にまとめて置く。
デフォルトは「御園 蕾」(`assistants/tsubomi/`、立ち絵は MOSS-Image-SFT で生成)。

差し替えるときは `tsubomi` を書き換えず、`assistants/` に別のフォルダを作って `config.toml` でフォルダ名を指定する。
指定できるのはフォルダ名(英数字・`_`・`-`)だけで、パスは指定できない。

```toml
[assistant]
folder = "waifu"
```

```text
assistants/
  waifu/
    assistant.toml   ← 名前と口調の指示
    portraits/
      neutral.png    ← 基本の立ち絵(PNG がなければ neutral.webp)
      joy.png        ← 表情の差分(対応は未定)
```

```toml
# assistant.toml
name = "うちの子"
prompt = """
口調や性格の指示。会話のたびに LLM へシステムプロンプトとして送る
"""
```

- `assistant.toml` を書き換えたら再起動する。フォルダや `assistant.toml` がなければ起動時に設定エラーになる
- 立ち絵は [SillyTavern](https://docs.sillytavern.app/extensions/expression-images/) の表情画像と同じ規約で、`portraits/` の直下に置く。SillyTavern 用の表情セットはそのまま置ける
- 画像がなければ仮の表示になる
- 差し替えた画像は、次にうちの子モードへ切り替えたときに反映される

### 追加システムプロンプト

会話欄の「追加システムプロンプト」に書いて「保存」を押すと、アシスタントの口調の指示の末尾に付け足して LLM へ送る。

- 保存した内容は、次の発言から反映される。未保存の内容は送らない
- すべての会話とアシスタントに共通。空にして保存すると何も足さない
- 保存先は `data/settings.yaml`(`[storage] data_dir` の下)。暗号化しない
- このファイルを読めないと、直すまで会話を送れない(理由は会話欄に表示される)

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
- 結果は次の更新までキャッシュされるので、タブを複数開いてもプラグイン呼び出し回数は増えない

## 開発

```powershell
uv run pytest
uv run ruff check
```

## ライセンス

[MIT License](LICENSE)

ただし `assistants/tsubomi/`(キャラクター「御園 蕾」の設定と立ち絵)は MIT License の対象外です。

- このアプリ(改変版を含む)を動かすための利用と、リポジトリの一部としてそのまま再配布することは認めます
- それ以外の利用も、今のところ禁止しません
- 「それ以外の利用」の扱いは、今後変更することがあります
