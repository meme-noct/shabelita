"""うちの子モードの API: アシスタントの情報、立ち絵、会話。"""

import json
import logging
from collections.abc import AsyncIterator, Callable
from typing import Annotated

from fastapi import APIRouter, HTTPException
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from shaberryta.assistant.chat import (
    ChatError,
    Message,
    OpenRouterClient,
    append_instruction,
    build_messages,
    history_messages,
)
from shaberryta.assistant.definition import AssistantDef, AssistantDefRepository
from shaberryta.assistant.portrait import EXPRESSION_PATTERN, find_portrait
from shaberryta.config import ChatConfig
from shaberryta.conversations.api import AssistantOut, conversation_errors
from shaberryta.conversations.store import (
    ID_PATTERN,
    Conversation,
    ConversationNotFoundError,
    ConversationStore,
    ConversationStoreError,
    Exchange,
)
from shaberryta.preferences.store import PreferencesStore
from shaberryta.storage import now_local

logger = logging.getLogger(__name__)

# 画面の再読み込みなどで、返答を受け取り切る前に打ち切られたときの記録
INTERRUPTED_MESSAGE = "返答の途中で中断されました"


class ChatIn(BaseModel):
    # 続きを話す会話。省くと新しい会話を始める(会話履歴はサーバーが保存したものを使う)
    conversation_id: str | None = Field(default=None, pattern=ID_PATTERN)
    message: str = Field(min_length=1)


def create_assistant_router(
    assistants: AssistantDefRepository,
    chat: ChatConfig,
    client: OpenRouterClient,
    conversations: ConversationStore,
    preferences: PreferencesStore,
) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/assistant")
    def get_assistant() -> AssistantOut:
        """新しい会話の相手。"""
        return AssistantOut(
            folder=assistants.default_folder, name=assistants.default.name, available=True
        )

    @router.get("/assistants/{folder}/portraits/{expression}")
    def get_portrait(
        folder: str,
        expression: Annotated[str, PathParam(pattern=EXPRESSION_PATTERN)],
    ) -> FileResponse:
        assistant = assistants.get(folder)
        path = find_portrait(assistant.portrait_dir, expression) if assistant else None
        if path is None:
            raise HTTPException(status_code=404, detail="立ち絵が見つかりません")
        # 画像を差し替えたら次に表示するときに反映されるよう、毎回更新を確かめさせる
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    def resolve_partner(
        conversation_id: str | None,
    ) -> tuple[Conversation | None, str, AssistantDef]:
        """続きを話す会話(新しい会話なら None)と、話す相手のフォルダ名とアシスタントを決める。"""
        if conversation_id is None:
            return None, assistants.default_folder, assistants.default
        with conversation_errors():
            conversation = conversations.get(conversation_id)
        if conversation.archived:
            raise HTTPException(status_code=409, detail="アーカイブした会話は続けられません")
        folder = conversation.assistant
        assistant = assistants.get(folder)
        if assistant is None:
            raise HTTPException(
                status_code=409,
                detail=f"この会話のアシスタント(assistants/{folder})を読み込めません",
            )
        return conversation, folder, assistant

    @router.post("/chat")
    async def post_chat(body: ChatIn) -> StreamingResponse:
        conversation, folder, assistant = resolve_partner(body.conversation_id)
        history = history_messages(conversation.exchanges) if conversation else []
        history.append(Message(role="user", content=body.message))
        system_prompt = append_instruction(assistant.prompt, preferences.load().extra_prompt)
        messages = build_messages(system_prompt, history, chat.max_turns)
        asked_at = now_local()

        def record(reply: str, error: str | None) -> dict:
            """往復を保存し、画面へ知らせる内容(会話の ID か、保存の失敗)を返す。"""
            exchange = Exchange(
                asked_at=asked_at,
                replied_at=now_local(),
                model=chat.model,
                user=body.message,
                reply=reply,
                error=error,
            )
            try:
                if conversation is None:
                    saved = conversations.create(folder, assistant.name, exchange)
                else:
                    saved = conversations.append(conversation.id, exchange)
            except ConversationNotFoundError:
                # 返答中に削除された会話は、作り直さない
                return {"save_error": "会話が削除されたため、保存しませんでした"}
            except ConversationStoreError as e:
                # 保存に失敗しても会話は続けられるようにする
                logger.exception("会話の保存に失敗しました")
                return {"save_error": str(e)}
            return {"conversation_id": saved.id}

        return StreamingResponse(
            _events(
                client.stream_chat(
                    chat.model, messages, repetition_penalty=chat.repetition_penalty
                ),
                record,
            ),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-cache"},
        )

    return router


async def _events(
    chunks: AsyncIterator[str], record: Callable[[str, str | None], dict]
) -> AsyncIterator[str]:
    """返答の断片を 1 行 1 件の JSON にして流し、終わったら record に返答と失敗の理由を渡す。

    途中で失敗しても HTTP のエラーにはせず、error の行を流して会話欄に表示させる。
    """
    parts: list[str] = []
    error: str | None = INTERRUPTED_MESSAGE
    try:
        try:
            async for text in chunks:
                parts.append(text)
                yield _line({"type": "delta", "text": text})
            error = None
        except ChatError as e:
            error = str(e)
    finally:
        # 打ち切られた後は await できないので、同期のまま書き込む
        saved = record("".join(parts), error)

    if error is None:
        yield _line({"type": "done", **saved})
    else:
        yield _line({"type": "error", "message": error, **saved})


def _line(event: dict) -> str:
    return json.dumps(event, ensure_ascii=False) + "\n"
