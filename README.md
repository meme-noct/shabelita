# しゃべりーた

普段は無機質な業務ダッシュボード、ボタン一つで美少女うちの子の画面に変わる Web アプリ。

- 通常モード: メモと、プラグインで項目を増やせる情報パネル
- うちの子モード: 立ち絵が現れ、OpenRouter 経由の LLM で会話できる。同じボタンで即座に通常モードへ戻る

## 状態

実装中。通常モードの画面とメモ、モード切り替えまで動く。詳しくは [REQUIREMENTS.md](REQUIREMENTS.md) を参照。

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

### Docker で動かす場合の注意

このアプリは認証を持たない。コンテナ内では `SHABERRYTA_HOST=0.0.0.0` で待ち受け、ポートは**ホストの `127.0.0.1` にだけ公開する**こと。

```powershell
docker run -e SHABERRYTA_HOST=0.0.0.0 -p 127.0.0.1:37283:37283 ...
```

`-p 37283:37283` のように書くと、同じネットワークの他の端末からも接続できてしまう。

## 開発

```powershell
uv run pytest
uv run ruff check
```
