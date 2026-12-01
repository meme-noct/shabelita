"""起動処理。`uv run shaberryta` または `uv run python -m shaberryta` で起動する。"""

import os
import sys

import uvicorn
from dotenv import load_dotenv

from shaberryta.app import create_app
from shaberryta.companion.assistant import ASSISTANTS_DIR, load_assistant
from shaberryta.companion.chat import OpenRouterClient
from shaberryta.config import ConfigError, load_config, load_runtime_settings


def main() -> None:
    load_dotenv()
    try:
        settings = load_runtime_settings(os.environ)
        config = load_config(settings.config_path)
        assistant = load_assistant(ASSISTANTS_DIR, config.assistant.folder)
    except ConfigError as e:
        sys.exit(f"設定エラー: {e}")

    app = create_app(config, assistant, OpenRouterClient(settings.openrouter_api_key))
    uvicorn.run(app, host=settings.listen_host, port=settings.listen_port)


if __name__ == "__main__":
    main()
