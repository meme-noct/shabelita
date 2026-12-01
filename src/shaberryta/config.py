"""設定の読み込み。

人が編集する設定は TOML ファイル、待ち受けアドレスなど起動環境に関わる値は環境変数から読む。
"""

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path("config.toml")
DEFAULT_DATA_DIR = Path("data")
DEFAULT_PLUGIN_DIR = Path("plugins")
DEFAULT_PANEL_PLUGINS = ("pc_status",)
# assistants/ 以下のフォルダ名。同梱のデフォルトは「御園 蕾」
DEFAULT_ASSISTANT_FOLDER = "tsubomi"
# assistants/ の外を指せないよう、フォルダ名に使える文字を絞る(パスでの指定は受け付けない)
_ASSISTANT_FOLDER_RE = re.compile(r"^[A-Za-z0-9_-]+$")
# OpenRouter のモデル ID。既定は OpenRouter がモデルを自動で選ぶもの
DEFAULT_CHAT_MODEL = "openrouter/auto"
DEFAULT_CHAT_MAX_TURNS = 10
DEFAULT_LISTEN_HOST = "127.0.0.1"
DEFAULT_LISTEN_PORT = 37283

ENV_LISTEN_HOST = "SHABERRYTA_HOST"
ENV_LISTEN_PORT = "SHABERRYTA_PORT"
ENV_CONFIG_PATH = "SHABERRYTA_CONFIG"
ENV_OPENROUTER_API_KEY = "OPENROUTER_API_KEY"


class ConfigError(Exception):
    """設定の内容が不正なときに送出する。"""


@dataclass(frozen=True)
class ServerConfig:
    # 既定の localhost 系に加えて許可するホスト名
    allowed_hosts: tuple[str, ...] = ()


@dataclass(frozen=True)
class StorageConfig:
    # メモや会話など、プログラムが書き込むデータの置き場所
    data_dir: Path = DEFAULT_DATA_DIR


@dataclass(frozen=True)
class PanelConfig:
    # 情報パネルに表示するプラグインの名前(表示順)
    plugins: tuple[str, ...] = DEFAULT_PANEL_PLUGINS
    # 自作プラグインを置くフォルダ
    plugin_dir: Path = DEFAULT_PLUGIN_DIR
    # プラグインごとの設定([plugins.<名前>] の中身)
    plugin_settings: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class AssistantConfig:
    # 使うアシスタントの、assistants/ 以下のフォルダ名
    folder: str = DEFAULT_ASSISTANT_FOLDER


@dataclass(frozen=True)
class ChatConfig:
    # OpenRouter のモデル ID
    model: str = DEFAULT_CHAT_MODEL
    # 今回の発言に加えて LLM へ送る、直前の往復数
    max_turns: int = DEFAULT_CHAT_MAX_TURNS


@dataclass(frozen=True)
class Config:
    server: ServerConfig = field(default_factory=ServerConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    panel: PanelConfig = field(default_factory=PanelConfig)
    assistant: AssistantConfig = field(default_factory=AssistantConfig)
    chat: ChatConfig = field(default_factory=ChatConfig)


@dataclass(frozen=True)
class RuntimeSettings:
    """環境変数から決まる起動時の値。"""

    listen_host: str
    listen_port: int
    config_path: Path
    # 未設定なら None。会話のときに会話欄でエラーとして知らせる
    openrouter_api_key: str | None


def parse_config(text: str) -> Config:
    """TOML 文字列から設定を作る。"""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"設定ファイルを TOML として読めません: {e}") from e

    server = _table(data, "server")
    allowed_hosts = server.get("allowed_hosts", [])
    if not isinstance(allowed_hosts, list) or not all(isinstance(h, str) for h in allowed_hosts):
        raise ConfigError("server.allowed_hosts は文字列の配列で指定してください")

    storage = _table(data, "storage")
    data_dir = storage.get("data_dir", str(DEFAULT_DATA_DIR))
    if not isinstance(data_dir, str) or not data_dir:
        raise ConfigError("storage.data_dir は空でない文字列で指定してください")

    panel = _table(data, "panel")
    plugins = panel.get("plugins", list(DEFAULT_PANEL_PLUGINS))
    if not isinstance(plugins, list) or not all(isinstance(p, str) for p in plugins):
        raise ConfigError("panel.plugins は文字列の配列で指定してください")
    plugin_dir = panel.get("plugin_dir", str(DEFAULT_PLUGIN_DIR))
    if not isinstance(plugin_dir, str) or not plugin_dir:
        raise ConfigError("panel.plugin_dir は空でない文字列で指定してください")

    plugin_settings = _table(data, "plugins")
    for name, settings in plugin_settings.items():
        if not isinstance(settings, dict):
            raise ConfigError(f"[plugins.{name}] はテーブルで指定してください")

    assistant = _table(data, "assistant")
    folder = assistant.get("folder", DEFAULT_ASSISTANT_FOLDER)
    if not isinstance(folder, str) or not is_valid_assistant_folder(folder):
        raise ConfigError(
            "assistant.folder は assistants/ 以下のフォルダ名(英数字・_・-)で指定してください"
        )

    chat = _table(data, "chat")
    model = chat.get("model", DEFAULT_CHAT_MODEL)
    if not isinstance(model, str) or not model:
        raise ConfigError("chat.model は空でない文字列で指定してください")
    max_turns = chat.get("max_turns", DEFAULT_CHAT_MAX_TURNS)
    # TOML の true / false は Python では int の一種なので先に除く
    if isinstance(max_turns, bool) or not isinstance(max_turns, int) or max_turns < 0:
        raise ConfigError("chat.max_turns は 0 以上の整数で指定してください")

    return Config(
        server=ServerConfig(allowed_hosts=tuple(allowed_hosts)),
        storage=StorageConfig(data_dir=Path(data_dir)),
        panel=PanelConfig(
            plugins=tuple(plugins),
            plugin_dir=Path(plugin_dir),
            plugin_settings=plugin_settings,
        ),
        assistant=AssistantConfig(folder=folder),
        chat=ChatConfig(model=model, max_turns=max_turns),
    )


def is_valid_assistant_folder(folder: str) -> bool:
    """フォルダ名として使えるか(パスの区切りや .. を含まないか)。"""
    return bool(_ASSISTANT_FOLDER_RE.fullmatch(folder))


def _table(data: dict, name: str) -> dict:
    table = data.get(name, {})
    if not isinstance(table, dict):
        raise ConfigError(f"[{name}] はテーブルで指定してください")
    return table


def load_config(path: Path) -> Config:
    """設定ファイルを読む。ファイルがなければ既定値で動かす。"""
    if not path.exists():
        return Config()
    return parse_config(path.read_text(encoding="utf-8"))


def load_runtime_settings(env: Mapping[str, str]) -> RuntimeSettings:
    """環境変数から待ち受けアドレスなどを決める。"""
    port_text = env.get(ENV_LISTEN_PORT, str(DEFAULT_LISTEN_PORT))
    try:
        port = int(port_text)
    except ValueError as e:
        raise ConfigError(f"{ENV_LISTEN_PORT} は整数で指定してください: {port_text!r}") from e
    if not 0 < port < 65536:
        raise ConfigError(f"{ENV_LISTEN_PORT} は 1〜65535 で指定してください: {port}")

    return RuntimeSettings(
        listen_host=env.get(ENV_LISTEN_HOST, DEFAULT_LISTEN_HOST),
        listen_port=port,
        config_path=Path(env.get(ENV_CONFIG_PATH, str(DEFAULT_CONFIG_PATH))),
        openrouter_api_key=env.get(ENV_OPENROUTER_API_KEY) or None,
    )
