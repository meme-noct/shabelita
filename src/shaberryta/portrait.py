"""立ち絵の画像探し。

SillyTavern の表情画像と同じく、フォルダ直下の <表情名>.png / .webp を立ち絵とする。
"""

import re
from pathlib import Path

# 同名で複数あるときは前にあるものを使う
PORTRAIT_EXTENSIONS = (".png", ".webp")
# 基本の立ち絵の表情名
DEFAULT_EXPRESSION = "neutral"

# フォルダの外を指せないよう、表情名に使える文字を絞る
EXPRESSION_PATTERN = r"^[A-Za-z0-9_]+$"
_EXPRESSION_RE = re.compile(EXPRESSION_PATTERN)


def find_portrait(directory: Path, expression: str) -> Path | None:
    """表情名に対応する画像を探す。なければ None。"""
    if not _EXPRESSION_RE.fullmatch(expression):
        return None
    for extension in PORTRAIT_EXTENSIONS:
        path = directory / f"{expression}{extension}"
        if path.is_file():
            return path
    return None
