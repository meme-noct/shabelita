"""設定の読み込み。

人が編集する設定は TOML ファイル、待ち受けアドレスなど起動環境に関わる値は環境変数から読む。
"""

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from shabelita.storage import atomic_write

# パッケージに同梱した設定ファイルの見本。初回起動時にデータフォルダへコピーする
EXAMPLE_CONFIG_NAME = "config.example.toml"

DEFAULT_PANEL_PLUGINS = ("pc_status",)
# assistants/ 以下のフォルダ名。同梱のデフォルトは「御園 蕾」
DEFAULT_ASSISTANT_FOLDER = "tsubomi"
# assistants/ の外を指せないよう、フォルダ名に使える文字を絞る(パスでの指定は受け付けない)
_ASSISTANT_FOLDER_RE = re.compile(r"^[A-Za-z0-9_-]+$")
# OpenRouter のモデル ID。既定は OpenRouter がモデルを自動で選ぶもの
DEFAULT_CHAT_MODEL = "openrouter/auto"
DEFAULT_CHAT_MAX_TURNS = 100
DEFAULT_LISTEN_HOST = "127.0.0.1"
DEFAULT_LISTEN_PORT = 37283

ENV_LISTEN_HOST = "SHABELITA_HOST"
ENV_LISTEN_PORT = "SHABELITA_PORT"
ENV_PREFIX = "SHABELITA_"
# 綴りを誤っていた旧名の接頭辞(v0.2.0 まで)。旧名が残っていたら新しい名前を案内してエラーにする
OLD_ENV_PREFIX = "SHABERRYTA_"
# 廃止した環境変数。設定されていたらエラーにする
ENV_REMOVED_CONFIG_PATH = "SHABERRYTA_CONFIG"
ENV_OPENROUTER_API_KEY = "OPENROUTER_API_KEY"


class ConfigError(Exception):
    """設定の内容が不正なときに送出する。"""


@dataclass(frozen=True)
class ServerConfig:
    # 既定の localhost 系に加えて許可するホスト名
    allowed_hosts: tuple[str, ...] = ()


@dataclass(frozen=True)
class PanelConfig:
    # 情報パネルに表示するプラグインの名前(表示順)
    plugins: tuple[str, ...] = DEFAULT_PANEL_PLUGINS
    # 追加プラグインを置くフォルダ。None なら組み込みのプラグインだけを使う。
    # 相対パスはデータフォルダが基準(HOME を知る呼び出し側で組み合わせる)
    plugin_dir: Path | None = None
    # プラグインごとの設定([plugins.<名前>] の中身)
    plugin_options: dict[str, dict[str, Any]] = field(default_factory=dict)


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
    # 繰り返しを抑える度合い(1.0 で抑制なし)。None ならリクエストに含めず、モデルの既定に任せる
    repetition_penalty: float | None = None


@dataclass(frozen=True)
class Config:
    server: ServerConfig = field(default_factory=ServerConfig)
    panel: PanelConfig = field(default_factory=PanelConfig)
    assistant: AssistantConfig = field(default_factory=AssistantConfig)
    chat: ChatConfig = field(default_factory=ChatConfig)


@dataclass(frozen=True)
class RuntimeEnv:
    """環境変数から決まる起動時の値。"""

    listen_host: str
    listen_port: int
    # 未設定なら None。会話のときに会話欄でエラーとして知らせる
    openrouter_api_key: str | None


def parse_config(text: str) -> Config:
    """TOML 文字列から設定を作る。"""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"設定ファイルを TOML として読めません: {e}") from e

    allowed_hosts = _str_list(_table(data, "server"), "server.allowed_hosts", ())
    if "data_dir" in _table(data, "storage"):
        raise ConfigError(
            "[storage] data_dir は廃止しました。"
            "データフォルダは環境変数 SHABELITA_HOME で指定してください"
        )

    panel = _table(data, "panel")
    plugins = _str_list(panel, "panel.plugins", DEFAULT_PANEL_PLUGINS)
    plugin_dir = None
    if "plugin_dir" in panel:
        plugin_dir = Path(_non_empty_str(panel, "panel.plugin_dir", ""))

    plugin_options = _table(data, "plugins")
    for name, options in plugin_options.items():
        if not isinstance(options, dict):
            raise ConfigError(f"[plugins.{name}] はテーブルで指定してください")

    folder = _table(data, "assistant").get("folder", DEFAULT_ASSISTANT_FOLDER)
    if not isinstance(folder, str) or not is_valid_assistant_folder(folder):
        raise ConfigError(
            "assistant.folder は assistants/ 以下のフォルダ名(英数字・_・-)で指定してください"
        )

    chat = _table(data, "chat")
    model = _non_empty_str(chat, "chat.model", DEFAULT_CHAT_MODEL)
    max_turns = chat.get("max_turns", DEFAULT_CHAT_MAX_TURNS)
    # TOML の true / false は Python では int の一種なので先に除く
    if isinstance(max_turns, bool) or not isinstance(max_turns, int) or max_turns < 0:
        raise ConfigError("chat.max_turns は 0 以上の整数で指定してください")
    repetition_penalty = chat.get("repetition_penalty")
    if repetition_penalty is not None:
        if (
            isinstance(repetition_penalty, bool)
            or not isinstance(repetition_penalty, int | float)
            or not 0 <= repetition_penalty <= 2
        ):
            raise ConfigError("chat.repetition_penalty は 0 以上 2 以下の数値で指定してください")
        repetition_penalty = float(repetition_penalty)

    return Config(
        server=ServerConfig(allowed_hosts=allowed_hosts),
        panel=PanelConfig(
            plugins=plugins, plugin_dir=plugin_dir, plugin_options=plugin_options
        ),
        assistant=AssistantConfig(folder=folder),
        chat=ChatConfig(model=model, max_turns=max_turns, repetition_penalty=repetition_penalty),
    )


def is_valid_assistant_folder(folder: str) -> bool:
    """フォルダ名として使えるか(パスの区切りや .. を含まないか)。"""
    return bool(_ASSISTANT_FOLDER_RE.fullmatch(folder))


def _table(data: dict, name: str) -> dict:
    table = data.get(name, {})
    if not isinstance(table, dict):
        raise ConfigError(f"[{name}] はテーブルで指定してください")
    return table


def _str_list(table: dict, name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """table から文字列の配列を取り出す。name は「セクション.キー」で、エラーの文言に使う。"""
    value = table.get(name.rpartition(".")[2], list(default))
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{name} は文字列の配列で指定してください")
    return tuple(value)


def _non_empty_str(table: dict, name: str, default: str) -> str:
    """table から空でない文字列を取り出す。name は「セクション.キー」で、エラーの文言に使う。"""
    value = table.get(name.rpartition(".")[2], default)
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{name} は空でない文字列で指定してください")
    return value


def load_config(path: Path) -> Config:
    """設定ファイルを読む。ファイルがなければ既定値で動かす。"""
    if not path.exists():
        return Config()
    return parse_config(path.read_text(encoding="utf-8"))


def example_config_text() -> str:
    """パッケージに同梱した設定ファイルの見本の内容。"""
    return resources.files("shabelita").joinpath(EXAMPLE_CONFIG_NAME).read_text(encoding="utf-8")


def ensure_config_file(path: Path) -> bool:
    """設定ファイルがなければ見本をコピーして作る。作ったときは True を返す。"""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, example_config_text())
    return True


def load_runtime_env(env: Mapping[str, str]) -> RuntimeEnv:
    """環境変数から待ち受けアドレスなどを決める。"""
    if ENV_REMOVED_CONFIG_PATH in env:
        raise ConfigError(
            f"{ENV_REMOVED_CONFIG_PATH} は廃止しました。"
            "設定ファイルはデータフォルダの config/config.toml に置いてください"
        )
    old_names = sorted(name for name in env if name.startswith(OLD_ENV_PREFIX))
    if old_names:
        renames = "、".join(
            f"{name} → {ENV_PREFIX}{name.removeprefix(OLD_ENV_PREFIX)}" for name in old_names
        )
        raise ConfigError(
            "環境変数の名前を変えました。"
            f"OS の環境変数や .env の名前を書き換えてください: {renames}"
        )
    port_text = env.get(ENV_LISTEN_PORT, str(DEFAULT_LISTEN_PORT))
    try:
        port = int(port_text)
    except ValueError as e:
        raise ConfigError(f"{ENV_LISTEN_PORT} は整数で指定してください: {port_text!r}") from e
    if not 0 < port < 65536:
        raise ConfigError(f"{ENV_LISTEN_PORT} は 1〜65535 で指定してください: {port}")

    return RuntimeEnv(
        listen_host=env.get(ENV_LISTEN_HOST, DEFAULT_LISTEN_HOST),
        listen_port=port,
        openrouter_api_key=env.get(ENV_OPENROUTER_API_KEY) or None,
    )
