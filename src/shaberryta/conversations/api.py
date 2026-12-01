"""会話の API: 一覧、検索、読み返し、タイトル変更、アーカイブ、削除。"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException
from fastapi import Path as PathParam
from pydantic import BaseModel, Field

from shaberryta.conversations.store import (
    ID_PATTERN,
    Conversation,
    ConversationNotArchivedError,
    ConversationNotFoundError,
    ConversationStore,
)

ConversationId = Annotated[str, PathParam(pattern=ID_PATTERN)]


class AssistantOut(BaseModel):
    folder: str
    name: str
    # フォルダを読み込めて、会話を続けられるか
    available: bool


class SummaryOut(BaseModel):
    id: str
    title: str
    assistant: AssistantOut
    updated_at: datetime
    archived: bool


class ConversationListOut(BaseModel):
    conversations: list[SummaryOut]
    # 読めなかったファイルの名前(黙って一覧から消えないように知らせる)
    broken_files: list[str]


class ExchangeOut(BaseModel):
    user: str
    reply: str
    error: str | None


class ConversationOut(SummaryOut):
    exchanges: list[ExchangeOut]


class ConversationPatch(BaseModel):
    # 指定した項目だけを変える。空のタイトルは自動のタイトルに戻す
    title: str | None = Field(default=None, max_length=200)
    archived: bool | None = None


@contextmanager
def conversation_errors() -> Iterator[None]:
    """会話の操作の失敗を HTTP のエラーにする。"""
    try:
        yield
    except ConversationNotFoundError as e:
        raise HTTPException(status_code=404, detail="会話が見つかりません") from e
    except ConversationNotArchivedError as e:
        raise HTTPException(status_code=409, detail="削除する前にアーカイブしてください") from e


def create_conversation_router(
    store: ConversationStore, is_available: Callable[[str], bool]
) -> APIRouter:
    """is_available は、相手のフォルダ名を受け取り、その相手と会話を続けられるかを返す。"""
    router = APIRouter(prefix="/api/conversations")

    def summary(conversation: Conversation) -> dict:
        return {
            "id": conversation.id,
            "title": conversation.display_title,
            "assistant": AssistantOut(
                folder=conversation.assistant,
                name=conversation.assistant_name,
                available=is_available(conversation.assistant),
            ),
            "updated_at": conversation.updated_at,
            "archived": conversation.archived,
        }

    @router.get("")
    def list_conversations(archived: bool = False, q: str = "") -> ConversationListOut:
        conversations, broken = store.list_conversations(archived=archived, query=q)
        return ConversationListOut(
            conversations=[SummaryOut(**summary(c)) for c in conversations], broken_files=broken
        )

    @router.get("/{conversation_id}")
    def get_conversation(conversation_id: ConversationId) -> ConversationOut:
        with conversation_errors():
            conversation = store.get(conversation_id)
        exchanges = [
            ExchangeOut(user=e.user, reply=e.reply, error=e.error) for e in conversation.exchanges
        ]
        return ConversationOut(**summary(conversation), exchanges=exchanges)

    @router.patch("/{conversation_id}")
    def patch_conversation(conversation_id: ConversationId, body: ConversationPatch) -> SummaryOut:
        with conversation_errors():
            conversation = store.get(conversation_id)
            if body.title is not None:
                conversation = store.rename(conversation_id, body.title)
            if body.archived is not None:
                conversation = store.set_archived(conversation_id, body.archived)
        return SummaryOut(**summary(conversation))

    @router.delete("/{conversation_id}", status_code=204)
    def delete_conversation(conversation_id: ConversationId) -> None:
        with conversation_errors():
            store.delete(conversation_id)

    return router
