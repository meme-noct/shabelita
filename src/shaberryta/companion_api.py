"""うちの子モードの API: アシスタントの情報、立ち絵、会話。"""

import json
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field, model_validator

from shaberryta.assistant import Assistant
from shaberryta.chat import ChatError, Message, OpenRouterClient, build_messages
from shaberryta.config import ChatConfig
from shaberryta.portrait import EXPRESSION_PATTERN, find_portrait


class AssistantOut(BaseModel):
    name: str


class MessageIn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1)


class ChatIn(BaseModel):
    # 会話履歴は画面側が持ち、毎回まとめて送る。最後が今回の発言
    messages: list[MessageIn] = Field(min_length=1)

    @model_validator(mode="after")
    def last_is_user(self) -> "ChatIn":
        if self.messages[-1].role != "user":
            raise ValueError("最後のメッセージは発言(user)にしてください")
        return self


def create_companion_router(
    assistant: Assistant, chat: ChatConfig, client: OpenRouterClient
) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/assistant")
    def get_assistant() -> AssistantOut:
        return AssistantOut(name=assistant.name)

    @router.get("/portraits/{expression}")
    def get_portrait(
        expression: Annotated[str, PathParam(pattern=EXPRESSION_PATTERN)],
    ) -> FileResponse:
        path = find_portrait(assistant.portrait_dir, expression)
        if path is None:
            raise HTTPException(status_code=404, detail="立ち絵が見つかりません")
        # 画像を差し替えたら次に表示するときに反映されるよう、毎回更新を確かめさせる
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    @router.post("/chat")
    async def post_chat(body: ChatIn) -> StreamingResponse:
        history = [Message(role=m.role, content=m.content) for m in body.messages]
        messages = build_messages(assistant.prompt, history, chat.max_turns)
        return StreamingResponse(
            _events(client.stream_chat(chat.model, messages)),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-cache"},
        )

    return router


async def _events(chunks: AsyncIterator[str]) -> AsyncIterator[str]:
    """返答の断片を 1 行 1 件の JSON にして流す。

    途中で失敗しても HTTP のエラーにはせず、error の行を流して会話欄に表示させる。
    """
    try:
        async for text in chunks:
            yield _line({"type": "delta", "text": text})
    except ChatError as e:
        yield _line({"type": "error", "message": str(e)})
        return
    yield _line({"type": "done"})


def _line(event: dict) -> str:
    return json.dumps(event, ensure_ascii=False) + "\n"
