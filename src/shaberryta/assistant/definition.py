"""アシスタント(うちの子の人格)の読み込み。

assistants/<フォルダ名>/ に、名前と口調の指示を書いた assistant.toml と、
立ち絵の portraits/ を置く。
"""

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shaberryta.config import ConfigError, is_valid_assistant_folder

ASSISTANT_FILE_NAME = "assistant.toml"
PORTRAIT_DIR_NAME = "portraits"


@dataclass(frozen=True)
class AssistantDef:
    name: str
    # 口調や性格の指示。会話のたびに LLM へシステムプロンプトとして送る
    prompt: str
    # 立ち絵(<表情名>.png / .webp)を置くフォルダ
    portrait_dir: Path


class AssistantDefRepository:
    """フォルダ名を元にアシスタントオブジェクトを構築する。
    過去のチャットログを、そのときのアシスタントで再開するために使う。"""

    def __init__(
        self, directories: Sequence[Path], default_folder: str, default: AssistantDef
    ) -> None:
        self.directories = tuple(directories)
        # 新しい会話の相手。起動時に読み込んだものを使い続ける
        self.default_folder = default_folder
        self.default = default

    def get(self, folder: str) -> AssistantDef | None:
        """フォルダがない、または読めなければ None。"""
        if folder == self.default_folder:
            return self.default
        try:
            return load_assistant_def(self.directories, folder)
        except (ConfigError, OSError, UnicodeError):
            return None


def load_assistant_def(assistant_dirs: Sequence[Path], folder: str) -> AssistantDef:
    """assistant_dirs を順に見て、最初に folder が見つかった場所からアシスタント定義を読み込む。

    フォルダはあるのに中身が読めない場合は、
    ユーザーが異常に気付きやすいように即座に ConfigError にする。
    """
    if not is_valid_assistant_folder(folder):
        raise ConfigError(f"アシスタントのフォルダ名に使えない文字が含まれています: {folder!r}")
    directory = next((d / folder for d in assistant_dirs if (d / folder).is_dir()), None)
    if directory is None:
        searched = ", ".join(str(d) for d in assistant_dirs)
        raise ConfigError(
            f"アシスタントのフォルダ {folder!r} が見つかりません(探した場所: {searched})"
        )
    path = directory / ASSISTANT_FILE_NAME
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise ConfigError(f"アシスタントの設定ファイルがありません: {path}") from e
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path} を TOML として読めません: {e}") from e

    name = data.get("name")
    if not isinstance(name, str) or not name:
        raise ConfigError(f"{path} の name は空でない文字列で指定してください")
    prompt = data.get("prompt", "")
    if not isinstance(prompt, str):
        raise ConfigError(f"{path} の prompt は文字列で指定してください")
    return AssistantDef(name=name, prompt=prompt, portrait_dir=directory / PORTRAIT_DIR_NAME)
