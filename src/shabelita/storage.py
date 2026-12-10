"""プログラムが書き込むデータの共通処理。

YAML は人が直接開いて読めるように書き、ファイルは一時ファイルに書いてから置き換えて、
途中で落ちても壊れないようにする。
"""

import os
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml


class StoreError(Exception):
    """保存したデータを読めない・書けないときの例外の基底。API ではサーバーのエラー(500)にする。"""


def new_id() -> str:
    return str(uuid.uuid4())


def now_local() -> datetime:
    """タイムゾーン付きの現在時刻(PC の地域時刻)。"""
    return datetime.now().astimezone()


def to_datetime(value: Any) -> datetime:
    """YAML の日時を、タイムゾーン付きの datetime にそろえる。"""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime):
        raise TypeError(f"日時として読めません: {value!r}")
    if value.tzinfo is None:
        # 手で書かれたタイムゾーンなしの日時は PC の地域時刻とみなす
        value = value.astimezone()
    return value


class _Dumper(yaml.SafeDumper):
    """人が読みやすい形で書く Dumper。

    複数行の文字列はブロック形式(|)にし、同じ値が2回出ても参照記法(&id001 / *id001)を使わない。
    """

    def ignore_aliases(self, data: Any) -> bool:
        return True


def _represent_str(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    if "\n" in value:
        return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", value)


_Dumper.add_representer(str, _represent_str)


def dump_yaml(data: Any) -> str:
    """人が読み書きしやすい YAML の文字列にする。"""
    return yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False)


def write_yaml(path: Path, data: Any) -> None:
    """data を YAML にして path に書く。フォルダがなければ作る。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, dump_yaml(data))


def atomic_write(path: Path, text: str) -> None:
    """同じフォルダの一時ファイルに書いてから置き換える。"""
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
