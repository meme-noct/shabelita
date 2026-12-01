"""起動処理。`uv run shaberryta` または `uv run python -m shaberryta` で起動する。"""

import os
import sys

import uvicorn
from dotenv import load_dotenv

from shaberryta.app import create_app
from shaberryta.config import ConfigError, load_config, load_runtime_settings


def main() -> None:
    load_dotenv()
    try:
        settings = load_runtime_settings(os.environ)
        config = load_config(settings.config_path)
    except ConfigError as e:
        sys.exit(f"設定エラー: {e}")

    app = create_app(config)
    uvicorn.run(app, host=settings.listen_host, port=settings.listen_port)


if __name__ == "__main__":
    main()
