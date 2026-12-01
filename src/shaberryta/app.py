"""FastAPI アプリの組み立て。"""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from shaberryta.assistant import Assistant
from shaberryta.chat import OpenRouterClient
from shaberryta.companion_api import create_companion_router
from shaberryta.config import Config
from shaberryta.memo_api import create_memo_router
from shaberryta.memos import MEMO_FILE_NAME, MemoStore, MemoStoreError
from shaberryta.panel import Panel, load_plugins
from shaberryta.panel_api import create_panel_router
from shaberryta.security import DEFAULT_ALLOWED_HOSTS, HostOriginGuard

STATIC_DIR = Path(__file__).parent / "static"


def create_app(
    config: Config, assistant: Assistant, openrouter: OpenRouterClient | None = None
) -> FastAPI:
    """アプリを組み立てる。openrouter を省くと API キーなしの扱いになる。

    assistant は起動時に読み込んだものを渡す(読み込みの失敗を起動前に知らせるため)。
    """
    # API ドキュメントは外部 CDN を読みに行くため無効にする
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    app.add_middleware(
        HostOriginGuard,
        allowed_hosts=(*DEFAULT_ALLOWED_HOSTS, *config.server.allowed_hosts),
    )

    @app.exception_handler(MemoStoreError)
    async def memo_store_error(request: Request, exc: MemoStoreError) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    memo_store = MemoStore(config.storage.data_dir / MEMO_FILE_NAME)
    app.include_router(create_memo_router(memo_store))

    # プラグインは起動時に一度だけ読み込む(追加・変更したら再起動する)
    plugins = load_plugins(
        config.panel.plugins, config.panel.plugin_dir, config.panel.plugin_settings
    )
    app.include_router(create_panel_router(Panel(plugins)))

    app.include_router(
        create_companion_router(
            assistant, config.chat, openrouter or OpenRouterClient(api_key=None)
        )
    )

    # API のルートはこれより前に登録する(静的ファイルは "/" 以下をすべて受けるため)
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
