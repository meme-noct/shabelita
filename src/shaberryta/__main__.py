"""起動処理。`uv run shaberryta` または `uv run python -m shaberryta` で起動する。"""

import os
import sys
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from shaberryta.app import create_app
from shaberryta.assistant.chat import OpenRouterClient
from shaberryta.assistant.definition import load_assistant_def
from shaberryta.config import ConfigError, load_config, load_runtime_env
from shaberryta.paths import DataPaths

# アシスタント定義ファイルを置くフォルダのパス(相対パスのときは起動したフォルダが基準)
ASSISTANTS_DIR = Path("assistants")


def main() -> None:
    load_dotenv()
    try:
        env = load_runtime_env(os.environ)
        config = load_config(env.config_path)
        paths = DataPaths(home=config.storage.data_dir, assistant_dirs=(ASSISTANTS_DIR,))
        assistant = load_assistant_def(paths.assistant_dirs, config.assistant.folder)
    except ConfigError as e:
        sys.exit(f"設定エラー: {e}")

    app = create_app(config, assistant, paths, OpenRouterClient(env.openrouter_api_key))
    uvicorn.run(app, host=env.listen_host, port=env.listen_port)


if __name__ == "__main__":
    main()
