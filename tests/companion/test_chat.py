"""companion.chat モジュールのテスト: LLM への送信内容の組み立てと応答の解釈を確かめる。"""

import asyncio
import json
from datetime import UTC, datetime

import httpx2
import pytest

from shaberryta.companion.chat import (
    OPENROUTER_CHAT_URL,
    ChatError,
    Message,
    OpenRouterClient,
    append_instruction,
    build_messages,
    history_messages,
)
from shaberryta.conversations.store import Exchange


def conversation(turns: int) -> list[Message]:
    """過去の往復 turns 回と、最後に今回の発言を並べた履歴を作る。"""
    history = []
    for i in range(turns):
        history += [Message("user", f"発言{i}"), Message("assistant", f"返答{i}")]
    return [*history, Message("user", "今回")]


def sse(*chunks: object) -> bytes:
    """OpenRouter のストリーミング応答の本文を作る。"""
    lines = [": OPENROUTER PROCESSING", ""]
    for chunk in chunks:
        lines += ["data: " + (chunk if isinstance(chunk, str) else json.dumps(chunk)), ""]
    return "\n".join(lines).encode()


def delta(text: str) -> dict:
    return {"choices": [{"delta": {"content": text}}]}


def client_returning(response: httpx2.Response, requests: list | None = None) -> OpenRouterClient:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if requests is not None:
            requests.append(request)
        return response

    return OpenRouterClient("dummy-key", transport=httpx2.MockTransport(handler))


def collect(client: OpenRouterClient, messages: list | None = None) -> list[str]:
    async def main():
        return [text async for text in client.stream_chat("dummy/model", messages or [])]

    return asyncio.run(main())


# --- 送る内容の組み立て ---


def test_history_skips_failed_exchanges():
    """再開するとき、失敗した往復は LLM へ送らない。"""
    at = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
    exchanges = [
        Exchange(at, at, "dummy/model", "一", "返答一"),
        Exchange(at, at, "dummy/model", "失敗", "途中", "失敗"),
        Exchange(at, at, "dummy/model", "二", "返答二"),
    ]
    assert history_messages(exchanges) == [
        Message("user", "一"),
        Message("assistant", "返答一"),
        Message("user", "二"),
        Message("assistant", "返答二"),
    ]


def test_system_prompt_comes_first():
    """キャラクターの口調の指示が、会話より先に LLM へ渡る。"""
    messages = build_messages("口調の指示", conversation(1), max_turns=10)
    assert messages[0] == {"role": "system", "content": "口調の指示"}
    assert messages[-1] == {"role": "user", "content": "今回"}


def test_only_recent_turns_are_sent():
    """設定した往復数より古い会話は LLM へ送らない。"""
    messages = build_messages("指示", conversation(5), max_turns=2)
    assert [m["content"] for m in messages[1:]] == ["発言3", "返答3", "発言4", "返答4", "今回"]


def test_zero_turns_sends_only_current_message():
    """往復数を 0 にすると、今回の発言だけで会話する。"""
    messages = build_messages("指示", conversation(3), max_turns=0)
    assert messages[1:] == [{"role": "user", "content": "今回"}]


def test_trimmed_history_does_not_start_with_reply():
    """切り詰めた結果が、発言のない返答から始まらない。"""
    history = [Message("assistant", "挨拶"), *conversation(1)]
    messages = build_messages("", history, max_turns=1)
    assert messages[0]["role"] == "user"


def test_empty_system_prompt_is_omitted():
    """口調の指示を空にしたら、空のシステムプロンプトは送らない。"""
    messages = build_messages("", conversation(0), max_turns=1)
    assert messages == [{"role": "user", "content": "今回"}]


# --- OpenRouter の呼び出し ---


def test_reply_is_streamed_in_pieces():
    """返答が生成された端から少しずつ届く。"""
    client = client_returning(
        httpx2.Response(200, content=sse(delta("こん"), delta("にちは"), "[DONE]"))
    )
    assert collect(client) == ["こん", "にちは"]


def test_request_carries_key_model_and_stream_flag():
    """API キー・モデル・送る会話をつけて、ストリーミングで頼む。"""
    requests = []
    client = client_returning(httpx2.Response(200, content=sse(delta("はい"))), requests)
    messages = [{"role": "user", "content": "やあ"}]
    collect(client, messages)

    (request,) = requests
    assert str(request.url) == OPENROUTER_CHAT_URL
    assert request.headers["authorization"] == "Bearer dummy-key"
    assert json.loads(request.content) == {
        "model": "dummy/model",
        "messages": messages,
        "stream": True,
    }


def test_repetition_penalty_is_sent_only_when_given():
    """repetition_penalty は指定したときだけ送り、省略時はモデルの既定に任せる。"""
    requests = []
    client = client_returning(httpx2.Response(200, content=sse(delta("はい"))), requests)

    async def main():
        return [t async for t in client.stream_chat("dummy/model", [], repetition_penalty=1.2)]

    asyncio.run(main())
    collect(client)

    with_penalty, without = (json.loads(r.content) for r in requests)
    assert with_penalty["repetition_penalty"] == 1.2
    assert "repetition_penalty" not in without


def test_missing_api_key_is_reported():
    """API キーがなければ通信せず、設定の仕方が分かる理由で失敗する。"""
    with pytest.raises(ChatError, match="OPENROUTER_API_KEY"):
        collect(OpenRouterClient(None))


@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, "API キー"), (402, "クレジット"), (429, "待って"), (503, "混雑中")],
)
def test_http_error_is_reported(status, expected):
    """API の失敗やクレジット切れを、会話欄に出せる理由つきで知らせる。"""
    body = {"error": {"code": status, "message": "混雑中"}}
    client = client_returning(httpx2.Response(status, json=body))
    with pytest.raises(ChatError, match=expected):
        collect(client)


def test_error_during_generation_is_reported():
    """生成の途中で届いたエラーを、返答の続きとして扱わず失敗として知らせる。"""
    error_chunk = {"error": {"message": "provider down"}, "choices": [{"delta": {}}]}
    client = client_returning(httpx2.Response(200, content=sse(delta("途中"), error_chunk)))
    with pytest.raises(ChatError, match="provider down"):
        collect(client)


def test_empty_reply_is_reported():
    """何も返ってこなかったとき、黙って空の返答にしない。"""
    client = client_returning(httpx2.Response(200, content=sse("[DONE]")))
    with pytest.raises(ChatError):
        collect(client)


def test_broken_response_is_reported():
    """読めない応答が届いても、例外で落ちずに理由つきで失敗する。"""
    client = client_returning(httpx2.Response(200, content=sse("{壊れた")))
    with pytest.raises(ChatError):
        collect(client)


def test_network_failure_is_reported():
    """OpenRouter に繋がらないとき、理由つきで失敗する。"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("unreachable", request=request)

    client = OpenRouterClient("dummy-key", transport=httpx2.MockTransport(handler))
    with pytest.raises(ChatError, match="通信できません"):
        collect(client)


@pytest.mark.parametrize(
    ("prompt", "instruction", "expected"),
    [
        ("口調\n", "\n追加\n", "口調\n\n追加"),
        ("", "追加", "追加"),
        ("口調\n", "", "口調\n"),
        ("口調", " \n ", "口調"),
    ],
)
def test_append_instruction(prompt, instruction, expected):
    """追加システムプロンプトは口調の指示の後ろに区切って足し、空欄なら何も変えない。"""
    assert append_instruction(prompt, instruction) == expected
