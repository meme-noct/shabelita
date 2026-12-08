"""FastAPI アプリの組み立て。"""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from shaberryta.assistant.api import create_assistant_router
from shaberryta.assistant.chat import OpenRouterClient
from shaberryta.assistant.definition import AssistantDef, AssistantDefRepository
from shaberryta.config import Config
from shaberryta.conversations.api import create_conversation_router
from shaberryta.conversations.store import ConversationStore
from shaberryta.memos.api import create_memo_router
from shaberryta.memos.store import MemoStore
from shaberryta.panel.api import create_panel_router
from shaberryta.panel.core import Panel, load_plugins
from shaberryta.paths import DataPaths
from shaberryta.preferences.api import create_preferences_router
from shaberryta.preferences.store import PreferencesStore
from shaberryta.security import DEFAULT_ALLOWED_HOSTS, HostOriginGuard
from shaberryta.storage import StoreError

STATIC_DIR = Path(__file__).parent / "static"


def create_app(
    config: Config,
    assistant: AssistantDef,
    paths: DataPaths,
    openrouter: OpenRouterClient | None = None,
) -> FastAPI:
    """アプリケーションオブジェクトを構築する。
    引数 openrouter が省略された場合は API キー未設定の扱いになる。

    assistant は起動時に読み込んだものを渡す(読み込み失敗を起動前に通知するため)。
    過去のチャットログを読み込むときに設定値と異なるアシスタントが指定されていた場合、
    paths.assistant_dirs から読み込み直す。
    """
    # API ドキュメントは外部 CDN を読みに行くため無効にする
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    app.add_middleware(
        HostOriginGuard,
        allowed_hosts=(*DEFAULT_ALLOWED_HOSTS, *config.server.allowed_hosts),
    )

    # 保存先の不具合は、理由を画面に出せるよう detail に入れて返す
    @app.exception_handler(StoreError)
    async def store_error(request: Request, exc: StoreError) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    memo_store = MemoStore(paths.memo_file)
    app.include_router(create_memo_router(memo_store))

    # プラグインは起動時に一度だけ読み込む(追加・変更したら再起動する)。
    # 追加プラグインのフォルダの相対パスはデータフォルダが基準(絶対パスはそのまま)
    plugin_dir = config.panel.plugin_dir
    plugins = load_plugins(
        config.panel.plugins,
        paths.home / plugin_dir if plugin_dir is not None else None,
        config.panel.plugin_options,
    )
    app.include_router(create_panel_router(Panel(plugins, data_dir=paths.home)))

    preferences_store = PreferencesStore(paths.preferences_file)
    app.include_router(create_preferences_router(preferences_store))

    assistants = AssistantDefRepository(paths.assistant_dirs, config.assistant.folder, assistant)
    conversations = ConversationStore(paths.conversation_dir)
    app.include_router(
        create_conversation_router(conversations, lambda folder: assistants.get(folder) is not None)
    )
    app.include_router(
        create_assistant_router(
            assistants,
            config.chat,
            openrouter or OpenRouterClient(api_key=None),
            conversations,
            preferences_store,
        )
    )

    # API のルートはこれより前に登録する(静的ファイルは "/" 以下をすべて受けるため)
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
