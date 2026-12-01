"""メモの保存。

メモは YAML ファイル1つにまとめて保存する。人が直接開いて読んだり直したりできるよう、
複数行の本文はブロック形式で書く。
書き込みは一時ファイルに書いてから置き換え、途中で落ちてもファイルが壊れないようにする。
"""

import os
import tempfile
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

MEMO_FILE_NAME = "memos.yaml"


class MemoStoreError(Exception):
    """メモのファイルを読めない・書けないときに送出する。"""


class MemoNotFoundError(Exception):
    """指定した ID のメモがないときに送出する。"""


@dataclass(frozen=True)
class Memo:
    id: str
    body: str
    created_at: datetime
    updated_at: datetime


def now_local() -> datetime:
    """タイムゾーン付きの現在時刻(PC の地域時刻)。"""
    return datetime.now().astimezone()


def new_id() -> str:
    return str(uuid.uuid4())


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


class MemoStore:
    """YAML ファイルにメモを保存する。

    人がファイルを直接直すこともあるため、メモはメモリに持たず、操作のたびにファイルを読む。
    """

    def __init__(
        self,
        path: Path,
        clock: Callable[[], datetime] = now_local,
        id_factory: Callable[[], str] = new_id,
    ) -> None:
        self.path = path
        self._clock = clock
        self._id_factory = id_factory
        self._lock = threading.Lock()

    def list_memos(self) -> list[Memo]:
        """更新が新しい順に返す。"""
        with self._lock:
            memos = self._load()
        return sorted(memos, key=lambda m: m.updated_at, reverse=True)

    def get(self, memo_id: str) -> Memo:
        with self._lock:
            return self._find(self._load(), memo_id)[1]

    def create(self, body: str) -> Memo:
        with self._lock:
            memos = self._load()
            now = self._clock()
            memo = Memo(id=self._id_factory(), body=body, created_at=now, updated_at=now)
            memos.append(memo)
            self._save(memos)
            return memo

    def update(self, memo_id: str, body: str) -> Memo:
        with self._lock:
            memos = self._load()
            index, memo = self._find(memos, memo_id)
            memos[index] = replace(memo, body=body, updated_at=self._clock())
            self._save(memos)
            return memos[index]

    def delete(self, memo_id: str) -> None:
        with self._lock:
            memos = self._load()
            index, _ = self._find(memos, memo_id)
            del memos[index]
            self._save(memos)

    @staticmethod
    def _find(memos: list[Memo], memo_id: str) -> tuple[int, Memo]:
        for index, memo in enumerate(memos):
            if memo.id == memo_id:
                return index, memo
        raise MemoNotFoundError(memo_id)

    def _load(self) -> list[Memo]:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except OSError as e:
            raise MemoStoreError(f"メモのファイルを読めません: {self.path}: {e}") from e

        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as e:
            raise MemoStoreError(f"メモのファイルを YAML として読めません: {self.path}: {e}") from e

        if data is None:
            return []
        if not isinstance(data, dict) or not isinstance(data.get("memos", []), list):
            raise MemoStoreError(f"メモのファイルの形式が正しくありません: {self.path}")

        try:
            return [_memo_from_dict(item) for item in data.get("memos") or []]
        except (TypeError, ValueError, KeyError) as e:
            raise MemoStoreError(f"メモのファイルに不正な項目があります: {self.path}: {e}") from e

    def _save(self, memos: list[Memo]) -> None:
        data = {"memos": [_memo_to_dict(m) for m in memos]}
        text = yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(self.path, text)
        except OSError as e:
            raise MemoStoreError(f"メモのファイルに書き込めません: {self.path}: {e}") from e


def _atomic_write(path: Path, text: str) -> None:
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


def _memo_to_dict(memo: Memo) -> dict[str, Any]:
    return {
        "id": memo.id,
        "body": memo.body,
        "created_at": memo.created_at,
        "updated_at": memo.updated_at,
    }


def _memo_from_dict(item: Any) -> Memo:
    if not isinstance(item, dict):
        raise TypeError(f"メモが辞書になっていません: {item!r}")
    memo_id = item["id"]
    body = item["body"]
    if not isinstance(memo_id, str) or not isinstance(body, str):
        raise TypeError(f"id と body は文字列にしてください: {item!r}")
    return Memo(
        id=memo_id,
        body=body,
        created_at=_to_datetime(item["created_at"]),
        updated_at=_to_datetime(item["updated_at"]),
    )


def _to_datetime(value: Any) -> datetime:
    """YAML の日時を、タイムゾーン付きの datetime にそろえる。"""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime):
        raise TypeError(f"日時として読めません: {value!r}")
    if value.tzinfo is None:
        # 手で書かれたタイムゾーンなしの日時は PC の地域時刻とみなす
        value = value.astimezone()
    return value
