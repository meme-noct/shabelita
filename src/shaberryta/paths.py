"""データの置き場所。

ユーザーが手動で編集する設定と、UI操作でプログラムが書き込むデータは、すべて1つのデータフォルダ(home)の下に置く。
"""

from dataclasses import dataclass
from pathlib import Path

MEMO_FILE_NAME = "memos.yaml"
CONVERSATION_DIR_NAME = "chats"
CONFIG_DIR_NAME = "config"
CONFIG_FILE_NAME = "config.toml"
PREFERENCES_FILE_NAME = "preferences.yaml"
ASSISTANT_DIR_NAME = "assistants"


def assistant_search_dirs(home: Path, base_dir: Path | None) -> tuple[Path, ...]:
    """アシスタント定義を探す親フォルダを、優先する順に返す。

    base_dir は起動スクリプトのフォルダで、その assistants/ に同梱のアシスタントがある。
    未設定(None)なら同梱のものは探さない
    (起動時のカレントディレクトリは想定外の場所になる可能性があるので参照しない)。
    ユーザーが置いたものを同梱のものより優先するため、データフォルダの assistants/ を先にする。
    """
    user_dir = home / ASSISTANT_DIR_NAME
    if base_dir is None:
        return (user_dir,)
    return (user_dir, base_dir / ASSISTANT_DIR_NAME)


@dataclass(frozen=True)
class DataPaths:
    # データフォルダ
    home: Path
    # アシスタント定義フォルダを含む親フォルダのリスト。フォルダ名が重複した場合は先勝ち
    assistant_dirs: tuple[Path, ...]

    @property
    def config_file(self) -> Path:
        return self.home / CONFIG_DIR_NAME / CONFIG_FILE_NAME

    @property
    def memo_file(self) -> Path:
        return self.home / MEMO_FILE_NAME

    @property
    def conversation_dir(self) -> Path:
        return self.home / CONVERSATION_DIR_NAME

    @property
    def preferences_file(self) -> Path:
        return self.home / CONFIG_DIR_NAME / PREFERENCES_FILE_NAME
