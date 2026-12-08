"""データフォルダ(HOME)の決定と、.env の読み込み。

.env は次の順に読み、後から読んだ値で上書きする。
OS の環境変数はどの .env よりも優先する。

1. SHABERRYTA_BASE_DIR(起動スクリプトのフォルダ)の .env
   (起動スクリプトが設定する。未設定のときやファイルがないときは飛ばす)
2. ユーザーデータフォルダの .env
3. HOME の .env(2 と同じ場所なら重複するので読まない)

SHABERRYTA_HOME は OS の環境変数、2、1 の順に優先し(空の値は未設定とみなす)、
3 に書くことはできない。

.env には API キーなどの秘密情報が入るため、読んだ値は os.environ に入れない。
必要な値は呼び出し側が env から取り出し、使う相手へ明示的に渡す。
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from shaberryta.config import ConfigError
from shaberryta.storage import atomic_write

ENV_HOME = "SHABERRYTA_HOME"
ENV_BASE_DIR = "SHABERRYTA_BASE_DIR"
ENV_FILE_NAME = ".env"
# .env の見本。読み込みの対象にならないよう、.env とは別の名前のままコピーする
ENV_EXAMPLE_SUFFIX = ".example"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolvedHome:
    # データフォルダ
    home: Path
    # 起動スクリプトのフォルダ(SHABERRYTA_BASE_DIR)。未設定なら None
    base_dir: Path | None
    # 読み込んだ .env の値を、後勝ちでまとめたもの(OS の環境変数は含まない)
    dotenv: dict[str, str]
    # .env の値に OS の環境変数を重ねたもの(OS の環境変数が優先)
    env: dict[str, str]


def resolve_home(os_env: Mapping[str, str], user_data_dir: Path) -> ResolvedHome:
    """OS の環境変数と .env から、データフォルダと .env の値を決める。

    user_data_dir は、SHABERRYTA_HOME が未設定のときに使う OS のユーザーデータフォルダ。
    """
    base_values: dict[str, str] = {}
    base_dir = None
    base_dir_text = os_env.get(ENV_BASE_DIR)
    if base_dir_text:
        base_dir = Path(base_dir_text)
        if not base_dir.is_absolute():
            raise ConfigError(f"{ENV_BASE_DIR} は絶対パスで指定してください: {base_dir}")
        base_values = _read_env_file(base_dir / ENV_FILE_NAME)

    user_env_path = user_data_dir / ENV_FILE_NAME
    user_values = _read_env_file(user_env_path)

    home = _decide_home(os_env, user_values, user_env_path, base_values, base_dir)

    # Microsft Store 版 Python だと AppContainer の影響で user_data_dir がリダイレクトされる。
    # 本来絶対パスが入っているはずだが、念のためパス解決して絶対パスに直す。
    home = home.resolve()

    home_values: dict[str, str] = {}
    home_env_path = home / ENV_FILE_NAME
    if home_env_path.resolve() != user_env_path.resolve():
        home_values = _read_env_file(home_env_path)
        if ENV_HOME in home_values:
            raise ConfigError(
                f"データフォルダの .env には {ENV_HOME} を書けません: {home_env_path}"
            )

    dotenv = {**base_values, **user_values, **home_values}
    return ResolvedHome(home=home, base_dir=base_dir, dotenv=dotenv, env={**dotenv, **os_env})


def copy_env_example(base_dir: Path | None, home: Path) -> None:
    """起動スクリプトのフォルダにある .env の見本(.env.example)を HOME へコピーする。

    見本を最新に保つため毎回上書きする。見本は必須ではないので、
    環境変数が未設定のときや見本を読めないときは、デバッグログだけ出して飛ばす。
    """
    if base_dir is None:
        logger.debug("%s が未設定のため、.env.example をコピーできません", ENV_BASE_DIR)
        return
    source = base_dir / (ENV_FILE_NAME + ENV_EXAMPLE_SUFFIX)
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as e:
        logger.debug(".env.exampleを読み込めないため、コピーできません: %s: %s", source, e)
        return
    home.mkdir(parents=True, exist_ok=True)
    atomic_write(home / (ENV_FILE_NAME + ENV_EXAMPLE_SUFFIX), text)


def _decide_home(
    os_env: Mapping[str, str],
    user_values: dict[str, str],
    user_env_path: Path,
    base_values: dict[str, str],
    base_dir: Path | None,
) -> Path:
    os_home = os_env.get(ENV_HOME)
    if os_home:
        path = Path(os_home)
        if not path.is_absolute():
            raise ConfigError(f"環境変数の {ENV_HOME} は絶対パスで指定してください: {path}")
        return path
    # .env に書いた相対パスは、その .env のフォルダが基準
    if user_values.get(ENV_HOME):
        # pathlib の parent / child では、child が絶対パスのときは parent は無視される
        return user_env_path.parent / user_values[ENV_HOME]
    if base_values.get(ENV_HOME) and base_dir is not None:
        return base_dir / base_values[ENV_HOME]
    return user_env_path.parent


def _read_env_file(path: Path) -> dict[str, str]:
    """ファイルがなければ空。値のない行(= のない行)は、書かれていないものとして扱う。"""
    if not path.is_file():
        return {}
    try:
        values = dotenv_values(path, encoding="utf-8")
    except (OSError, UnicodeError) as e:
        raise ConfigError(f".env を読めません: {path}: {e}") from e
    return {key: value for key, value in values.items() if value is not None}
