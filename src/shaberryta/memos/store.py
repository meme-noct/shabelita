"""メモの保存。

メモは YAML ファイル1つにまとめて保存する。人が直接開いて読んだり直したりできるよう、
複数行の本文はブロック形式で書く。
一覧の順序はファイル内の並びそのもの(先頭が一番上)。新しいメモ・アーカイブしたメモ・元に戻したメモは先頭に入る。
書き込みは一時ファイルに書いてから置き換え、途中で落ちてもファイルが壊れないようにする。
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from shaberryta.storage import StoreError, new_id, now_local, to_datetime, write_yaml

MEMO_FILE_NAME = "memos.yaml"


class MemoStoreError(StoreError):
    """メモのファイルを読めない・書けないときに送出する。"""


class MemoNotFoundError(Exception):
    """指定した ID のメモがないときに送出する。"""


class MemoNotArchivedError(Exception):
    """アーカイブしていないメモを削除しようとしたときに送出する。"""


@dataclass(frozen=True)
class Memo:
    id: str
    body: str
    created_at: datetime
    updated_at: datetime
    archived: bool = False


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

    def list_memos(self, *, archived: bool = False) -> list[Memo]:
        """アーカイブの有無で絞り、保存された順序で返す。"""
        with self._lock:
            memos = self._load()
        return [m for m in memos if m.archived == archived]

    def get(self, memo_id: str) -> Memo:
        with self._lock:
            return self._find(self._load(), memo_id)[1]

    def create(self, body: str) -> Memo:
        with self._lock:
            memos = self._load()
            now = self._clock()
            memo = Memo(id=self._id_factory(), body=body, created_at=now, updated_at=now)
            memos.insert(0, memo)
            self._save(memos)
            return memo

    def update(self, memo_id: str, body: str) -> Memo:
        with self._lock:
            memos = self._load()
            index, memo = self._find(memos, memo_id)
            memos[index] = replace(memo, body=body, updated_at=self._clock())
            self._save(memos)
            return memos[index]

    def set_archived(self, memo_id: str, archived: bool) -> Memo:
        """アーカイブの有無を変え、移した先の一覧の先頭に置く。すでにその状態なら何もしない。"""
        with self._lock:
            memos = self._load()
            index, memo = self._find(memos, memo_id)
            if memo.archived == archived:
                return memo
            memo = replace(memo, archived=archived)
            del memos[index]
            memos.insert(0, memo)
            self._save(memos)
            return memo

    def reorder(self, memo_ids: list[str]) -> None:
        """指定したメモを、渡した順に並べ替える。

        指定したメモが今いる位置に、渡した順で入れ直す。
        指定しなかったメモ(別のタブで増えたものなど)は動かさない。
        """
        with self._lock:
            memos = self._load()
            if len(set(memo_ids)) != len(memo_ids):
                raise ValueError("同じメモを2回指定しています")
            picked = [self._find(memos, memo_id) for memo_id in memo_ids]
            for slot, (_, memo) in zip(sorted(i for i, _ in picked), picked, strict=True):
                memos[slot] = memo
            self._save(memos)

    def delete(self, memo_id: str) -> None:
        """アーカイブしたメモを削除する。"""
        with self._lock:
            memos = self._load()
            index, memo = self._find(memos, memo_id)
            if not memo.archived:
                raise MemoNotArchivedError(memo_id)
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
        try:
            write_yaml(self.path, {"memos": [_memo_to_dict(m) for m in memos]})
        except (OSError, UnicodeError) as e:
            raise MemoStoreError(f"メモのファイルに書き込めません: {self.path}: {e}") from e


def _memo_to_dict(memo: Memo) -> dict[str, Any]:
    return {
        "id": memo.id,
        "body": memo.body,
        "created_at": memo.created_at,
        "updated_at": memo.updated_at,
        # 手で読み書きしやすいよう、アーカイブしたメモだけに書く
        **({"archived": True} if memo.archived else {}),
    }


def _memo_from_dict(item: Any) -> Memo:
    if not isinstance(item, dict):
        raise TypeError(f"メモが辞書になっていません: {item!r}")
    memo_id = item["id"]
    body = item["body"]
    if not isinstance(memo_id, str) or not isinstance(body, str):
        raise TypeError(f"id と body は文字列にしてください: {item!r}")
    archived = item.get("archived", False)
    if not isinstance(archived, bool):
        raise TypeError(f"archived は true か false にしてください: {item!r}")
    return Memo(
        id=memo_id,
        body=body,
        archived=archived,
        created_at=to_datetime(item["created_at"]),
        updated_at=to_datetime(item["updated_at"]),
    )
