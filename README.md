# しゃべりーた

普段は無機質なダッシュボード、ボタン一つでうちの子の画面に変わる Web アプリ。

- 通常モード: メモと、プラグインで項目を増やせる情報パネル
- うちの子モード: 右上の田マークを押すと立ち絵が表示され、OpenRouter 等の OpenAI API 互換 LLM でチャットできます。同じボタンで即座に通常モードへ戻ります

## 状態

実装中。通常モードの画面(メモ、情報パネル)、モード切り替え、うちの子モードの立ち絵表示とチャットまで動作。

設計は [docs/design.md](docs/design.md)、今後の予定は [docs/roadmap.md](docs/roadmap.md) を参照。

## 動作要件

- Webブラウザ
- Python
- [uv](https://docs.astral.sh/uv/)

## 起動

`shaberryta.bat` または `./shaberryta` を実行し、ブラウザで <http://127.0.0.1:37283/> を開いてください。

### 設定

- `config.example.toml` を `config.toml` にコピーして編集する。ファイルがなければ既定値で動く
- API キーなどの秘密情報は `.env` に書く
- 起動環境に関わる値は環境変数で指定する(`.env` に書いてもよい)

| 環境変数 | 内容 | 既定値 |
| --- | --- | --- |
| `SHABERRYTA_HOST` | 待ち受けアドレス | `127.0.0.1` |
| `SHABERRYTA_PORT` | 待ち受けポート | `37283` |
| `SHABERRYTA_CONFIG` | 設定ファイルの場所 | `config.toml` |
| `OPENROUTER_API_KEY` | OpenRouter の API キー(チャットに使う。`.env` に書く) | なし |

### Docker で動かす場合の注意

現在このアプリには認証機構がありません。コンテナ内では `SHABERRYTA_HOST=0.0.0.0` で待ち受け、コンテナのポートは**ホストの `127.0.0.1` にだけ公開**してください。

```powershell
docker run -e SHABERRYTA_HOST=0.0.0.0 -p 127.0.0.1:37283:37283 ...
```

`-p 37283:37283` のように書くと、同じネットワークの他の端末からも接続できてしまいます。

## うちの子モード

Web UI右上の田マークをクリックすると表示される。

### チャット

`.env` に OpenRouter の API キーを書き、`config.toml` の `[chat]` でモデルを設定する。話し相手の名前や口調は[アシスタント](#アシスタント)のフォルダで決まる。

```dotenv
OPENROUTER_API_KEY=sk-or-...
```

- ブラウザをリロードすると、うちの子モードが解除されチャットもクリアされます
- API の失敗やクレジット切れはチャット欄に表示されます。失敗したプロンプトも保存されますが、LLM へは送られていません
- LLM には、最新のプロンプトのほか `max_turns` 回分の履歴が送られます
- `config.toml` で `repetition_penalty`(0〜2)を設定すると、同じ表現の繰り返しを抑制できます

### アシスタント

「うちの子」の人格(名前・振る舞いを決めるシステムプロンプト・立ち絵)は `assistants/<フォルダ名>/` に置きます。

デフォルトは「御園 蕾」(`assistants/tsubomi/`、立ち絵は MOSS-Image-SFT で生成)。

差し替えるときは `assistants/` 内のフォルダ名を `config.toml` で指定します。
指定できるのはフォルダ名(英数字・`_`・`-`)だけで、パスは指定できません。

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
口調や性格を指示するシステムプロンプト。

プロンプトを送るたびに、本文とは別のシステムプロンプトとして LLM へ送られます。
"""
```

### 追加システムプロンプト

チャット欄の「追加システムプロンプト」に書いて「保存」を押すと、アシスタント設定の末尾に付け足されて送られます。

- 保存ボタンを押すまで反映されません。保存した内容はその次のレスポンスから反映されます
- 追加システムプロンプトの設定はすべてのアシスタントやチャットセッションで共有されます
- 保存先は `data/settings.yaml`(`[storage] data_dir` の下)です

## 情報パネルのプラグイン

組み込みのプラグインは `pc_status`(CPU・メモリ・ディスクの使用状況)。

カスタマイズするときは、`plugins/<名前>.py` に `collect` 関数を書き、`config.toml` の `[panel] plugins` にモジュール名を追加してください。
組み込みモジュールと同じ名前だった場合は追加モジュールが優先されます。

```python
from shaberryta.panel import Item

TITLE = "あいさつ"       # 表示名(省略するとプラグイン名)
DEFAULT_INTERVAL = 60   # 更新間隔の秒数(省略すると 60)


def collect(options):
    # options には [plugins.<名前>] の設定(interval と title を除く)が入る
    return [Item("挨拶", options.get("greeting", "こんにちは"))]
```

- 1つのプラグインが複数の `Item` を返せます
- 通信を伴う処理では `async def collect(options)` も利用できます
- `async` でない `collect()` は、処理が終わるまでしゃべりーた本体から重複して呼ばないよう制御されます
- 例外を出したり 10 秒以内に返らなかったりすると、そのプラグインの欄にエラーが出ます。他のプラグインには影響しません
- 結果は次の更新までキャッシュされるので、タブを複数開いてもプラグイン呼び出し回数は増えません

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
