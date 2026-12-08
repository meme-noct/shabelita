"""データの置き場所。

プログラムが書き込むデータは、すべて1つのデータフォルダ(home)の下に置く。
"""

from dataclasses import dataclass
from pathlib import Path

MEMO_FILE_NAME = "memos.yaml"
CONVERSATION_DIR_NAME = "chats"
PREFERENCES_FILE_NAME = "settings.yaml"


@dataclass(frozen=True)
class DataPaths:
    # データフォルダ
    home: Path
    # アシスタント定義フォルダを含む親フォルダのリスト。フォルダ名が重複した場合は先勝ち
    assistant_dirs: tuple[Path, ...]

    @property
    def memo_file(self) -> Path:
        return self.home / MEMO_FILE_NAME

    @property
    def conversation_dir(self) -> Path:
        return self.home / CONVERSATION_DIR_NAME

    @property
    def preferences_file(self) -> Path:
        return self.home / PREFERENCES_FILE_NAME
