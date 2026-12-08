"""起動処理。`uv run shaberryta` または `uv run python -m shaberryta` で起動する。"""

import os
import sys
from pathlib import Path

import uvicorn
from platformdirs import user_data_dir

from shaberryta.app import create_app
from shaberryta.assistant.chat import OpenRouterClient
from shaberryta.assistant.definition import load_assistant_def
from shaberryta.config import ConfigError, load_config, load_runtime_env
from shaberryta.home import resolve_home
from shaberryta.paths import DataPaths

APP_NAME = "shaberryta"
# アシスタント定義ファイルを置くフォルダのパス(相対パスのときは起動したフォルダが基準)
ASSISTANTS_DIR = Path("assistants")


def main() -> None:
    try:
        resolved = resolve_home(os.environ, Path(user_data_dir(APP_NAME, appauthor=False)))
        # プラグインなども環境変数として読めるよう、OS の環境変数にない値だけを足す
        for key, value in resolved.dotenv.items():
            os.environ.setdefault(key, value)
        env = load_runtime_env(os.environ)
        paths = DataPaths(home=resolved.home, assistant_dirs=(ASSISTANTS_DIR,))
        config = load_config(paths.config_file)
        assistant = load_assistant_def(paths.assistant_dirs, config.assistant.folder)
    except ConfigError as e:
        sys.exit(f"設定エラー: {e}")

    print(f"データフォルダ: {paths.home}", flush=True)
    app = create_app(config, assistant, paths, OpenRouterClient(env.openrouter_api_key))
    uvicorn.run(app, host=env.listen_host, port=env.listen_port)


if __name__ == "__main__":
    main()
