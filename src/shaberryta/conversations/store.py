"""会話の保存。

1つの会話を1つの YAML ファイル(<ID>.yaml)にする。ファイル名が会話の ID になる。
書き込みは一時ファイルに書いてから置き換え、読めないファイルは上書きしない。
"""

import re
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from shaberryta.companion.chat import Message
from shaberryta.storage import atomic_write, dump_yaml, to_datetime

CONVERSATION_DIR_NAME = "chats"
# ID はファイル名になるので、保存先の外を指せない形(UUID)に限る
ID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
_ID_RE = re.compile(ID_PATTERN)
# タイトルを付けていない会話で、最初の発言から使う文字数
AUTO_TITLE_LENGTH = 30


class ConversationStoreError(Exception):
    """会話のファイルを読めない・書けないときに送出する。"""


class ConversationNotFoundError(Exception):
    """指定した ID の会話がないときに送出する。"""


class ConversationNotArchivedError(Exception):
    """アーカイブしていない会話を削除しようとしたときに送出する。"""


@dataclass(frozen=True)
class Exchange:
    """1往復の記録。"""

    asked_at: datetime
    replied_at: datetime
    model: str
    user: str
    # 失敗や中断のときは、そこまでに届いた分(何も届かなければ空)
    reply: str
    # 成功なら None
    error: str | None = None


@dataclass(frozen=True)
class Conversation:
    id: str
    # 利用者が付けたタイトル。None なら最初の発言から作る
    title: str | None
    # 会話の相手の、assistants/ 以下のフォルダ名
    assistant: str
    # 会話を始めたときの名前。フォルダがなくなっても誰との会話か分かるように残す
    assistant_name: str
    created_at: datetime
    updated_at: datetime
    archived: bool
    exchanges: tuple[Exchange, ...]

    @property
    def display_title(self) -> str:
        if self.title:
            return self.title
        first = " ".join(self.exchanges[0].user.split()) if self.exchanges else ""
        if len(first) > AUTO_TITLE_LENGTH:
            return first[:AUTO_TITLE_LENGTH] + "…"
        return first or "(無題)"

    def history(self) -> list[Message]:
        """LLM へ送れる過去の会話。失敗した往復は含めない。"""
        messages = []
        for e in self.exchanges:
            if e.error is None:
                messages += [Message("user", e.user), Message("assistant", e.reply)]
        return messages

    def matches(self, query: str) -> bool:
        """空白で区切った語がすべて、タイトル・相手の名前・本文のどこかにあるか。"""
        texts = [self.display_title, self.assistant_name]
        for e in self.exchanges:
            texts += [e.user, e.reply]
        haystack = "\n".join(texts).casefold()
        return all(word in haystack for word in query.casefold().split())


def new_id() -> str:
    return str(uuid.uuid4())


class ConversationStore:
    """フォルダに会話を保存する。

    人がファイルを直接直すこともあるため、会話はメモリに持たず、操作のたびにファイルを読む。
    """

    def __init__(self, directory: Path, id_factory: Callable[[], str] = new_id) -> None:
        self.directory = directory
        self._id_factory = id_factory
        self._lock = threading.Lock()

    def list_conversations(
        self, *, archived: bool = False, query: str = ""
    ) -> tuple[list[Conversation], list[str]]:
        """更新が新しい順の会話と、読めなかったファイルの名前を返す。"""
        conversations = []
        broken = []
        with self._lock:
            for path in sorted(self.directory.glob("*.yaml")):
                if not _ID_RE.fullmatch(path.stem):
                    continue
                try:
                    conversation = self._load(path.stem)
                except ConversationStoreError:
                    # 1件が壊れていても、他の会話は使えるようにする
                    broken.append(path.name)
                    continue
                if conversation.archived == archived and conversation.matches(query):
                    conversations.append(conversation)
        conversations.sort(key=lambda c: c.updated_at, reverse=True)
        return conversations, broken

    def get(self, conversation_id: str) -> Conversation:
        with self._lock:
            return self._load(conversation_id)

    def create(self, assistant: str, assistant_name: str, exchange: Exchange) -> Conversation:
        """最初の往復と一緒に作る(何も話していない会話は残さない)。"""
        with self._lock:
            conversation = Conversation(
                id=self._id_factory(),
                title=None,
                assistant=assistant,
                assistant_name=assistant_name,
                created_at=exchange.asked_at,
                updated_at=exchange.replied_at,
                archived=False,
                exchanges=(exchange,),
            )
            self._save(conversation)
            return conversation

    def append(self, conversation_id: str, exchange: Exchange) -> Conversation:
        with self._lock:
            conversation = self._load(conversation_id)
            conversation = replace(
                conversation,
                updated_at=exchange.replied_at,
                exchanges=(*conversation.exchanges, exchange),
            )
            self._save(conversation)
            return conversation

    def rename(self, conversation_id: str, title: str) -> Conversation:
        """空のタイトルを指定すると、最初の発言から作るタイトルに戻る。"""
        with self._lock:
            conversation = replace(self._load(conversation_id), title=title.strip() or None)
            self._save(conversation)
            return conversation

    def set_archived(self, conversation_id: str, archived: bool) -> Conversation:
        with self._lock:
            conversation = replace(self._load(conversation_id), archived=archived)
            self._save(conversation)
            return conversation

    def delete(self, conversation_id: str) -> None:
        """アーカイブした会話を削除する。"""
        with self._lock:
            if not self._load(conversation_id).archived:
                raise ConversationNotArchivedError(conversation_id)
            path = self._path(conversation_id)
            try:
                path.unlink()
            except OSError as e:
                raise ConversationStoreError(f"会話のファイルを削除できません: {path}: {e}") from e

    def _path(self, conversation_id: str) -> Path:
        if not _ID_RE.fullmatch(conversation_id):
            raise ConversationNotFoundError(conversation_id)
        return self.directory / f"{conversation_id}.yaml"

    def _load(self, conversation_id: str) -> Conversation:
        path = self._path(conversation_id)
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            return _conversation_from_dict(conversation_id, data)
        except FileNotFoundError as e:
            raise ConversationNotFoundError(conversation_id) from e
        except (OSError, yaml.YAMLError, TypeError, ValueError, KeyError) as e:
            raise ConversationStoreError(f"会話のファイルを読めません: {path}: {e}") from e

    def _save(self, conversation: Conversation) -> None:
        path = self._path(conversation.id)
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            atomic_write(path, dump_yaml(_conversation_to_dict(conversation)))
        except (OSError, UnicodeError) as e:
            raise ConversationStoreError(f"会話のファイルに書き込めません: {path}: {e}") from e


def _conversation_to_dict(conversation: Conversation) -> dict[str, Any]:
    return {
        "title": conversation.title,
        "assistant": conversation.assistant,
        "assistant_name": conversation.assistant_name,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
        "archived": conversation.archived,
        "exchanges": [_exchange_to_dict(e) for e in conversation.exchanges],
    }


def _exchange_to_dict(exchange: Exchange) -> dict[str, Any]:
    data = {
        "asked_at": exchange.asked_at,
        "replied_at": exchange.replied_at,
        "model": exchange.model,
        "user": exchange.user,
        "reply": exchange.reply,
    }
    if exchange.error is not None:
        data["error"] = exchange.error
    return data


def _conversation_from_dict(conversation_id: str, data: Any) -> Conversation:
    if not isinstance(data, dict) or not isinstance(data["exchanges"], list):
        raise TypeError("会話の形式が正しくありません")
    title = data.get("title")
    archived = data.get("archived", False)
    if not isinstance(archived, bool):
        raise TypeError("archived は true か false にしてください")
    return Conversation(
        id=conversation_id,
        title=None if title is None else _text(title),
        assistant=_text(data["assistant"]),
        assistant_name=_text(data["assistant_name"]),
        created_at=to_datetime(data["created_at"]),
        updated_at=to_datetime(data["updated_at"]),
        archived=archived,
        exchanges=tuple(_exchange_from_dict(item) for item in data["exchanges"]),
    )


def _exchange_from_dict(item: Any) -> Exchange:
    if not isinstance(item, dict):
        raise TypeError(f"往復が辞書になっていません: {item!r}")
    error = item.get("error")
    return Exchange(
        asked_at=to_datetime(item["asked_at"]),
        replied_at=to_datetime(item["replied_at"]),
        model=_text(item["model"]),
        user=_text(item["user"]),
        reply=_text(item["reply"]),
        error=None if error is None else _text(error),
    )


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError(f"文字列にしてください: {value!r}")
    return value
