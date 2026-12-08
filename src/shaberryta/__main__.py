"""起動処理。`uv run shaberryta` または `uv run python -m shaberryta` で起動する。"""

import os
import sys
from pathlib import Path

import uvicorn
from platformdirs import user_data_dir

from shaberryta.app import create_app
from shaberryta.assistant.chat import OpenRouterClient
from shaberryta.assistant.definition import load_assistant_def
from shaberryta.config import ConfigError, ensure_config_file, load_config, load_runtime_env
from shaberryta.home import copy_env_example, resolve_home
from shaberryta.migration.legacy_layout import MigrationError, v_0_2_migrate_legacy_layout
from shaberryta.paths import DataPaths, assistant_search_dirs

APP_NAME = "shaberryta"
# 同梱のアシスタント定義を置くフォルダのパス(相対パスのときは起動したフォルダが基準)
BUNDLED_ASSISTANTS_DIR = Path("assistants")


def main() -> None:
    try:
        resolved = resolve_home(os.environ, Path(user_data_dir(APP_NAME, appauthor=False)))
        # .env の値は秘密情報を含むため os.environ には入れず、必要な値だけを取り出して使う
        env = load_runtime_env(resolved.env)
        paths = DataPaths(
            home=resolved.home,
            assistant_dirs=assistant_search_dirs(resolved.home, BUNDLED_ASSISTANTS_DIR),
        )
        # マイグレーションは見本のコピーより前に行う
        # (先にコピーすると、移行すべき設定がすでにあるように見えるため)
        migration = v_0_2_migrate_legacy_layout(os.environ, paths)
        config_created = ensure_config_file(paths.config_file)
        copy_env_example(os.environ, paths.home)
        config = load_config(paths.config_file)
        assistant = load_assistant_def(paths.assistant_dirs, config.assistant.folder)
    except MigrationError as e:
        sys.exit(f"移行エラー: {e}")
    except ConfigError as e:
        sys.exit(f"設定エラー: {e}")

    print(f"データフォルダ: {paths.home}", flush=True)
    for message in migration.messages:
        print(message, flush=True)
    if config_created:
        print(f"設定ファイルを作りました: {paths.config_file}", flush=True)
    app = create_app(config, assistant, paths, OpenRouterClient(env.openrouter_api_key))
    uvicorn.run(app, host=env.listen_host, port=env.listen_port)


if __name__ == "__main__":
    main()
