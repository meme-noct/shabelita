# しゃべりーた

普段は無機質なダッシュボード、ボタン一つでうちの子の画面に変わる Web アプリ。

- 通常モード: メモと、プラグインで項目を増やせる情報パネル
- うちの子モード: 右上の田マークを押すと立ち絵が表示され、OpenRouter 等の OpenAI API 互換 LLM でチャットできます。同じボタンで即座に通常モードへ戻ります

## 状態

実装中。通常モードの画面(メモ、情報パネル)、モード切り替え、うちの子モードの立ち絵表示とチャットまで動作。

設計は [docs/design.md](docs/design.md)、今後の予定は [docs/roadmap.md](docs/roadmap.md) を参照。

## 動作要件

- Webブラウザ
- [uv](https://docs.astral.sh/uv/)

## 起動

`shabelita.bat` または `./shabelita` を実行し、ブラウザで <http://127.0.0.1:37283/> を開いてください。

起動スクリプトを使わず `uv` を直接叩くとエラーで落ちます。現状仕様です。

### v0.2.0 以前からの更新

v0.2.0 までの名前「shaberryta」は綴りの誤りだったため、「shabelita」に改めました。

- 起動スクリプトは `shabelita.bat` / `./shabelita` に変わりました
- 環境変数の `SHABERRYTA_` は `SHABELITA_` に変わりました(例: `SHABERRYTA_HOME` → `SHABELITA_HOME`)。OS の環境変数や `.env` に旧名が残っていると、新しい名前を案内してエラーで止まります
- データフォルダの既定の場所も新しい名前に変わりました。新しい名前のフォルダがまだなければ、起動時に旧名のフォルダ(例: `~/.local/share/shaberryta`)を丸ごとコピーします。元のフォルダは残るので、確認してから消してください
- 追加プラグインの `from shaberryta.panel import ...` は `from shabelita.panel import ...` に書き換えてください。書き換えるまで、そのプラグインの項目はエラー表示になります

### データフォルダ

設定ファイルやメモ、会話などはデータフォルダにまとめて置きます。使っているデータフォルダは起動時にコンソールに表示されます。

既定の場所は OS のユーザーデータフォルダです。

- Windows: `C:\Users\<ユーザー名>\AppData\Local\shabelita`
- Linux: `~/.local/share/shabelita`
- macOS: `~/Library/Application Support/shabelita`

別の場所にするときは `SHABELITA_HOME` を指定します。

```text
<データフォルダ>/
  .env                ← 秘密情報など(任意)
  .env.example        ← .env の見本(起動のたびに最新の内容で上書きされる)
  config/
    config.toml       ← ユーザーが手動で編集する設定
    preferences.yaml  ← UI上で変更可能な設定
  memos.yaml          ← メモ
  chats/              ← うちの子とのチャットログ
  assistants/         ← 自分で用意したアシスタント(任意。使うときに作る)
```

### 設定

- データフォルダの `config/config.toml` を編集する。初回起動時に、既定値をコメントで示した見本が自動で作られる。変えたいキーだけ行頭の `#` を外す。書いていないキーは既定値で動く
- API キーなどの秘密情報は `.env` に書く。書けるキーは `.env.example` を参照する(`.env.example` 自体は上書きされるので編集しない)
- 起動環境に関わる値は環境変数で指定する(`.env` に書いてもよい)

| 環境変数 | 内容 | 既定値 |
| --- | --- | --- |
| `SHABELITA_HOME` | データフォルダ | OS のユーザーデータフォルダ |
| `SHABELITA_HOST` | 待ち受けアドレス | `127.0.0.1` |
| `SHABELITA_PORT` | 待ち受けポート | `37283` |
| `OPENROUTER_API_KEY` | OpenRouter の API キー(チャットに使う。`.env` に書く) | なし |

`.env` は次の順に後勝ちで読み込まれます。
OS の環境変数で設定された値は `.env` より優先されます。

1. 起動スクリプト(`shabelita.bat` / `shabelita`)と同じフォルダの `.env`
2. OS のユーザーデータフォルダの `.env`
3. 環境変数または上記1.2.に書かれた `SHABELITA_HOME` の中の `.env`

- 上記1.2.のみ `.env` から `SHABELITA_HOME` を設定できます。
- 上記3.の `.env` では `SHABELITA_HOME` は設定できません。エラーになります。
- `.env` に記載する場合のみ、 `SHABELITA_HOME` に相対パスを指定することが可能で、 `.env` を基準に解決されます。
- OSの環境変数から `SHABELITA_HOME` を指定する場合は絶対パスしか指定できません。相対パスはエラーになります。

### Docker で動かす場合の注意

現在このアプリには認証機構がありません。コンテナ内では `SHABELITA_HOST=0.0.0.0` で待ち受け、コンテナのポートは**ホストの `127.0.0.1` にだけ公開**してください。

```powershell
docker run -e SHABELITA_HOST=0.0.0.0 -p 127.0.0.1:37283:37283 ...
```

`-p 37283:37283` のように書くと、同じネットワークの他の端末からも接続できてしまいます。

データを永続化するには、環境変数 `SHABELITA_HOME` にボリュームをマウントしたフォルダ(絶対パス)を指定してください。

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

差し替えるときは、データフォルダに `assistants/` を作ってその中にフォルダを置き、フォルダ名を `config.toml` で指定します。
指定できるのはフォルダ名(英数字・`_`・`-`)だけで、パスは指定できません。

フォルダは次の順に探し、先に見つかったものを使います。同じフォルダ名があれば、データフォルダ側が優先されます。

1. データフォルダの `assistants/`
2. 起動スクリプトと同じフォルダの `assistants/`(同梱の `tsubomi` があるところ)
   - 起動スクリプトを使わずに起動したときは検索されません

```toml
[assistant]
folder = "waifu"
```

```text
<データフォルダ>/assistants/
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

## 情報パネルのプラグイン

組み込みのプラグインは `pc_status`(CPU・メモリ・ディスクの使用状況)。

カスタマイズするときは、次のようにします。

1. 追加プラグインを置くフォルダを `config.toml` の `[panel] plugin_dir` に書く(例: `plugin_dir = "plugins"`)。相対パスはデータフォルダが基準
2. そのフォルダに `<名前>.py` を作り、`collect` 関数を書く
3. `[panel] plugins` にモジュール名を追加する

組み込みプラグインと同じ名前のプラグインが `plugin_dir` 以下に存在する場合、追加プラグインが優先されます。

```python
from shabelita.panel import Item, PluginContext

TITLE = "あいさつ"       # 表示名(省略するとプラグイン名)
DEFAULT_INTERVAL = 60   # 更新間隔の秒数(省略すると 60)


def collect(ctx: PluginContext):
    # ctx.options  には [plugins.<名前>] の設定(interval と title を除く)が入る
    # ctx.data_dir にはデータフォルダのパスが入る
    return [Item("挨拶", ctx.options.get("greeting", "こんにちは"))]
```

- 1つのプラグインが複数の `Item` を返せます
- 通信を伴う処理では `async def collect(ctx)` も利用できます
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
