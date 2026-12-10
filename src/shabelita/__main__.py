"""起動処理。`uv run shabelita` または `uv run python -m shabelita` で起動する。"""

import os
import sys
from pathlib import Path

import uvicorn
from platformdirs import user_data_dir

from shabelita.app import create_app
from shabelita.assistant.chat import OpenRouterClient
from shabelita.assistant.definition import load_assistant_def
from shabelita.config import ConfigError, ensure_config_file, load_config, load_runtime_env
from shabelita.home import copy_env_example, resolve_home
from shabelita.migration.legacy_layout import MigrationError, v_0_2_migrate_legacy_layout
from shabelita.migration.renamed_user_data_dir import (
    OLD_APP_NAME,
    v_0_3_migrate_renamed_user_data_dir,
)
from shabelita.paths import DataPaths, assistant_search_dirs

APP_NAME = "shabelita"


def main() -> None:
    try:
        app_user_dir = Path(user_data_dir(APP_NAME, appauthor=False))
        # ユーザーデータフォルダの .env は HOME を決めるのに使うため、その前に移す。
        # 直後の設定エラー(旧名の環境変数など)で止まっても伝わるよう、メッセージはすぐ出す
        renamed = v_0_3_migrate_renamed_user_data_dir(
            Path(user_data_dir(OLD_APP_NAME, appauthor=False)), app_user_dir
        )
        for message in renamed.messages:
            print(message, flush=True)
        resolved = resolve_home(os.environ, app_user_dir)
        # .env の値は秘密情報を含むため os.environ には入れず、必要な値だけを取り出して使う
        env = load_runtime_env(resolved.env)
        paths = DataPaths(
            home=resolved.home,
            assistant_dirs=assistant_search_dirs(resolved.home, resolved.base_dir),
        )
        # マイグレーションは見本のコピーより前に行う
        # (先にコピーすると、移行すべき設定がすでにあるように見えるため)
        migration = v_0_2_migrate_legacy_layout(resolved.base_dir, paths)
        config_created = ensure_config_file(paths.config_file)
        copy_env_example(resolved.base_dir, paths.home)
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
