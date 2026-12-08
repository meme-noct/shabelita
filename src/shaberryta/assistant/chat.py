"""会話: LLM に送るメッセージの組み立てと、OpenRouter のストリーミング呼び出し。"""

import json
from collections.abc import AsyncIterator, Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

import httpx2

from shaberryta.conversations.store import Exchange

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"

# 返答が生成されるまで待つことがあるため、読み取りは長めに待つ
TIMEOUT = httpx2.Timeout(10.0, read=120.0)


class ChatError(Exception):
    """会話欄にそのまま表示できる理由つきの失敗。"""


@dataclass(frozen=True)
class Message:
    role: Literal["user", "assistant"]
    content: str


def history_messages(exchanges: Iterable[Exchange]) -> list[Message]:
    """記録した往復から、LLM へ送れる過去の会話を作る。失敗した往復は含めない。"""
    messages = []
    for e in exchanges:
        if e.error is None:
            messages += [Message("user", e.user), Message("assistant", e.reply)]
    return messages


def append_instruction(system_prompt: str, instruction: str) -> str:
    """システムプロンプトの末尾に、空行を挟んで指示を付け足す。指示が空白だけなら変えない。"""
    instruction = instruction.strip()
    if not instruction:
        return system_prompt
    return "\n\n".join(p for p in (system_prompt.rstrip(), instruction) if p)


def build_messages(
    system_prompt: str, history: Sequence[Message], max_turns: int
) -> list[dict[str, str]]:
    """LLM に送るメッセージを作る。

    history の最後は今回の発言(user)。それに加えて直前の max_turns 往復だけを残す。
    """
    recent = list(history[-(max_turns * 2 + 1) :])
    # 切り出した先頭が返答だと、対応する発言のない返答から始まってしまうので落とす
    while len(recent) > 1 and recent[0].role != "user":
        recent.pop(0)

    messages = [{"role": m.role, "content": m.content} for m in recent]
    if system_prompt:
        messages.insert(0, {"role": "system", "content": system_prompt})
    return messages


class OpenRouterClient:
    """OpenRouter の Chat Completions API をストリーミングで呼ぶ。"""

    def __init__(
        self,
        api_key: str | None,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = api_key
        # テストでは通信の代わりにモックの transport を渡す
        self.transport = transport

    async def stream_chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        *,
        repetition_penalty: float | None = None,
    ) -> AsyncIterator[str]:
        """返答の断片を生成された順に返す。失敗したら ChatError を送出する。

        repetition_penalty が None のときは、リクエストに含めずモデルの既定に任せる。
        """
        if not self.api_key:
            raise ChatError(
                "OpenRouter の API キーが設定されていません(.env の OPENROUTER_API_KEY)"
            )

        payload: dict = {"model": model, "messages": messages, "stream": True}
        if repetition_penalty is not None:
            payload["repetition_penalty"] = repetition_penalty

        received = False
        try:
            async with (
                httpx2.AsyncClient(transport=self.transport, timeout=TIMEOUT) as client,
                client.stream(
                    "POST",
                    OPENROUTER_CHAT_URL,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=payload,
                ) as response,
            ):
                if response.status_code != 200:
                    await response.aread()
                    raise ChatError(_status_error_message(response))
                async for line in response.aiter_lines():
                    chunk = _parse_sse_line(line)
                    if chunk is None:
                        continue
                    if chunk is _DONE:
                        break
                    text = _delta_text(chunk)
                    if text:
                        received = True
                        yield text
        except httpx2.TimeoutException as e:
            raise ChatError("OpenRouter からの応答が時間内に返りませんでした") from e
        except httpx2.HTTPError as e:
            raise ChatError(f"OpenRouter と通信できませんでした({type(e).__name__})") from e

        if not received:
            raise ChatError("返答が空でした")


_DONE = object()


def _parse_sse_line(line: str) -> dict | object | None:
    """SSE の 1 行を読む。データ行でなければ None、終わりの合図なら _DONE を返す。"""
    # 空行は区切り、":" で始まる行は接続維持のためのコメント
    if not line.startswith("data:"):
        return None
    data = line[len("data:") :].strip()
    if data == "[DONE]":
        return _DONE
    try:
        chunk = json.loads(data)
    except json.JSONDecodeError as e:
        raise ChatError("OpenRouter の応答を読み取れませんでした") from e
    if not isinstance(chunk, dict):
        raise ChatError("OpenRouter の応答を読み取れませんでした")
    return chunk


def _delta_text(chunk: dict) -> str:
    # 生成の途中で失敗すると、ステータス 200 のまま error を含む断片が届く
    error = chunk.get("error")
    if error:
        raise ChatError(f"返答の生成中にエラーが起きました: {_error_detail(error)}")
    try:
        content = chunk["choices"][0]["delta"].get("content")
    except (KeyError, IndexError, TypeError, AttributeError):
        return ""
    return content if isinstance(content, str) else ""


def _status_error_message(response: httpx2.Response) -> str:
    status = response.status_code
    if status == 401:
        return "OpenRouter の API キーが正しくありません"
    if status == 402:
        return "OpenRouter のクレジットが足りません"
    if status == 429:
        return "OpenRouter へのリクエストが多すぎます。少し待ってから送ってください"
    try:
        detail = _error_detail(response.json().get("error"))
    except (ValueError, AttributeError):
        detail = ""
    message = f"OpenRouter がエラーを返しました({status})"
    return f"{message}: {detail}" if detail else message


def _error_detail(error: object) -> str:
    if isinstance(error, dict):
        return str(error.get("message") or "")
    return str(error or "")
