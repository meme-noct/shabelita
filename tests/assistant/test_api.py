"""assistant.api モジュールのテスト: 立ち絵と会話が画面に配信され、保存と再開ができるか確かめる。"""

import asyncio
import json
from datetime import UTC, datetime

import httpx2
import pytest
from fastapi.testclient import TestClient

from shaberryta.app import create_app
from shaberryta.assistant.api import ChatIn, create_assistant_router
from shaberryta.assistant.chat import OpenRouterClient
from shaberryta.assistant.definition import AssistantDef, AssistantDefRepository
from shaberryta.config import AssistantConfig, ChatConfig, Config, PanelConfig
from shaberryta.conversations.store import ConversationStore, Exchange
from shaberryta.paths import DataPaths
from shaberryta.preferences.store import PreferencesStore


class FakeOpenRouter:
    """OpenRouter の代わりに、決まった応答を返し、届いたリクエストを記録する。"""

    def __init__(self, response: httpx2.Response) -> None:
        self.response = response
        self.requests: list[dict] = []

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        return self.response


def reply(*texts: str) -> httpx2.Response:
    lines = [f"data: {json.dumps({'choices': [{'delta': {'content': t}}]})}\n\n" for t in texts]
    return httpx2.Response(200, content="".join(lines) + "data: [DONE]\n\n")


def make_client(tmp_path, fake: FakeOpenRouter | None = None, api_key="dummy-key") -> TestClient:
    config = Config(
        panel=PanelConfig(plugins=()),
        assistant=AssistantConfig(folder="current"),
        chat=ChatConfig(model="dummy/model", max_turns=1),
    )
    assistant = AssistantDef(
        name="テスト子", prompt="口調の指示", portrait_dir=tmp_path / "portraits"
    )
    transport = httpx2.MockTransport(fake.handler) if fake else None
    openrouter = OpenRouterClient(api_key, transport=transport)
    paths = DataPaths(home=tmp_path / "data", assistant_dirs=(tmp_path / "assistants",))
    app = create_app(config, assistant, paths, openrouter)
    return TestClient(app, base_url="http://localhost")


def add_assistant(tmp_path, folder: str, name: str, prompt: str) -> None:
    directory = tmp_path / "assistants" / folder
    (directory / "portraits").mkdir(parents=True)
    (directory / "assistant.toml").write_text(
        f'name = "{name}"\nprompt = "{prompt}"\n', encoding="utf-8"
    )


def store(tmp_path) -> ConversationStore:
    return ConversationStore(tmp_path / "data" / "chats")


def saved(tmp_path) -> list:
    active, _ = store(tmp_path).list_conversations()
    return active


def past_conversation(tmp_path, folder: str = "current", *turns: tuple[str, str]):
    """過去に保存した会話を用意する。turns は (発言, 返答) の並び。"""
    at = datetime(2026, 1, 1, tzinfo=UTC)
    exchanges = [Exchange(at, at, "dummy/model", u, r) for u, r in turns or [("前", "前の返答")]]
    conversation = store(tmp_path).create(folder, "過去の子", exchanges[0])
    for exchange in exchanges[1:]:
        conversation = store(tmp_path).append(conversation.id, exchange)
    return conversation


def events(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line]


def say(client: TestClient, message: str, conversation_id: str | None = None):
    return client.post("/api/chat", json={"message": message, "conversation_id": conversation_id})


# --- アシスタントと立ち絵 ---


def test_assistant_is_served(tmp_path):
    """画面が新しい会話の相手の名前を表示し、立ち絵を選べる。"""
    assert make_client(tmp_path).get("/api/assistant").json() == {
        "folder": "current",
        "name": "テスト子",
        "available": True,
    }


def test_portrait_is_served(tmp_path):
    """立ち絵フォルダの画像が画面に届く。"""
    (tmp_path / "portraits").mkdir()
    (tmp_path / "portraits" / "neutral.png").write_bytes(b"dummy-image")
    response = make_client(tmp_path).get("/api/assistants/current/portraits/neutral")
    assert response.status_code == 200
    assert response.content == b"dummy-image"
    assert response.headers["content-type"] == "image/png"


def test_replaced_portrait_is_not_cached_blindly(tmp_path):
    """画像を差し替えたら、ブラウザが古い画像を使い続けずに確かめ直す。"""
    (tmp_path / "portraits").mkdir()
    (tmp_path / "portraits" / "neutral.png").write_bytes(b"dummy-image")
    response = make_client(tmp_path).get("/api/assistants/current/portraits/neutral")
    assert response.headers["cache-control"] == "no-cache"


def test_missing_portrait_is_404(tmp_path):
    """画像がなければ「ない」と返し、画面が仮の表示に切り替えられる。"""
    assert make_client(tmp_path).get("/api/assistants/current/portraits/neutral").status_code == 404


def test_portrait_outside_folder_is_not_served(tmp_path):
    """URL を細工しても、立ち絵フォルダの外のファイルは返さない。"""
    (tmp_path / "secret.png").write_bytes(b"secret")
    response = make_client(tmp_path).get("/api/assistants/current/portraits/..%2Fsecret")
    assert response.status_code in (404, 422)


def test_portrait_of_other_assistant_is_served(tmp_path):
    """過去の会話を開いたとき、その相手の立ち絵を表示できる。"""
    add_assistant(tmp_path, "other", "別の子", "別の口調")
    (tmp_path / "assistants" / "other" / "portraits" / "neutral.png").write_bytes(b"other-image")
    response = make_client(tmp_path).get("/api/assistants/other/portraits/neutral")
    assert response.content == b"other-image"


@pytest.mark.parametrize("folder", ["missing", "..", "%2E%2E"])
def test_portrait_of_unknown_assistant_is_404(tmp_path, folder):
    """存在しないフォルダや assistants/ の外を指しても、画像は返さない。"""
    (tmp_path / "portraits").mkdir()
    (tmp_path / "portraits" / "neutral.png").write_bytes(b"dummy-image")
    response = make_client(tmp_path).get(f"/api/assistants/{folder}/portraits/neutral")
    assert response.status_code == 404


# --- 会話 ---


def test_reply_is_streamed(tmp_path):
    """返答の断片が順に届き、最後に終わりの合図と、続きを話すための会話の ID が来る。"""
    client = make_client(tmp_path, FakeOpenRouter(reply("こん", "にちは")))
    response = say(client, "やあ")
    assert response.status_code == 200
    (conversation,) = saved(tmp_path)
    assert events(response) == [
        {"type": "delta", "text": "こん"},
        {"type": "delta", "text": "にちは"},
        {"type": "done", "conversation_id": conversation.id},
    ]


def test_config_is_applied_to_request(tmp_path):
    """続きの会話では、設定したモデルと往復数、アシスタントの口調の指示で LLM を呼ぶ。"""
    fake = FakeOpenRouter(reply("はい"))
    client = make_client(tmp_path, fake)
    past = past_conversation(tmp_path, "current", ("古い", "古い返答"), ("前", "前の返答"))
    say(client, "今回", past.id)

    (request,) = fake.requests
    assert request["model"] == "dummy/model"
    assert request["messages"] == [
        {"role": "system", "content": "口調の指示"},
        {"role": "user", "content": "前"},
        {"role": "assistant", "content": "前の返答"},
        {"role": "user", "content": "今回"},
    ]


def test_saved_instruction_is_appended_to_system_prompt(tmp_path):
    """保存した追加システムプロンプトは次の発言から効き、会話の記録には混ざらない。"""
    fake = FakeOpenRouter(reply("はい"))
    client = make_client(tmp_path, fake)
    say(client, "一回目")
    client.put("/api/preferences", json={"extra_prompt": "追加の指示"})
    say(client, "二回目")

    systems = [request["messages"][0]["content"] for request in fake.requests]
    assert systems == ["口調の指示", "口調の指示\n\n追加の指示"]
    files = (tmp_path / "data" / "chats").glob("*.yaml")
    assert all("追加の指示" not in f.read_text(encoding="utf-8") for f in files)


def test_instruction_applies_to_resumed_conversation(tmp_path):
    """追加システムプロンプトは全員共通で、別の相手との過去の会話を再開しても効く。"""
    add_assistant(tmp_path, "other", "別の子", "別の口調")
    fake = FakeOpenRouter(reply("はい"))
    client = make_client(tmp_path, fake)
    client.put("/api/preferences", json={"extra_prompt": "追加の指示"})
    say(client, "続き", past_conversation(tmp_path, "other").id)

    (request,) = fake.requests
    assert request["messages"][0]["content"] == "別の口調\n\n追加の指示"


def test_broken_preferences_stop_chat_with_reason(tmp_path):
    """追加システムプロンプトを読めないときは、指示を抜いたまま黙って送らず、理由を知らせる。"""
    fake = FakeOpenRouter(reply("はい"))
    client = make_client(tmp_path, fake)
    (tmp_path / "data" / "config").mkdir(parents=True)
    (tmp_path / "data" / "config" / "preferences.yaml").write_text("[", encoding="utf-8")

    response = say(client, "やあ")
    assert response.status_code == 500
    assert "preferences.yaml" in response.json()["detail"]
    assert fake.requests == []


def test_conversation_is_saved_and_continued(tmp_path):
    """返された ID で話し続けると、同じ会話に足されていく。"""
    client = make_client(tmp_path, FakeOpenRouter(reply("こん", "にちは")))
    first = events(say(client, "やあ"))[-1]["conversation_id"]
    second = events(say(client, "元気?", first))[-1]["conversation_id"]

    assert first == second
    (conversation,) = saved(tmp_path)
    assert [(e.user, e.reply) for e in conversation.exchanges] == [
        ("やあ", "こんにちは"),
        ("元気?", "こんにちは"),
    ]
    assert (conversation.assistant, conversation.assistant_name) == ("current", "テスト子")


def test_nothing_is_saved_until_something_is_said(tmp_path):
    """画面を開いただけでは、空の会話が残らない。"""
    client = make_client(tmp_path)
    client.get("/api/assistant")
    client.get("/api/conversations")
    assert not (tmp_path / "data" / "chats").exists()


def test_conversation_resumes_with_its_own_assistant(tmp_path):
    """別の子との会話の続きは、その子の口調で話し、相手は変わらない。"""
    add_assistant(tmp_path, "other", "別の子", "別の口調")
    fake = FakeOpenRouter(reply("はい"))
    past = past_conversation(tmp_path, "other")
    say(make_client(tmp_path, fake), "続き", past.id)

    assert fake.requests[0]["messages"][0] == {"role": "system", "content": "別の口調"}
    assert store(tmp_path).get(past.id).assistant == "other"


@pytest.mark.parametrize("reason", ["missing_assistant", "archived"])
def test_read_only_conversation_cannot_be_continued(tmp_path, reason):
    """相手のフォルダがない会話やアーカイブした会話は、代わりの子で続けず、記録も変えない。"""
    fake = FakeOpenRouter(reply("はい"))
    client = make_client(tmp_path, fake)
    past = past_conversation(tmp_path, "gone" if reason == "missing_assistant" else "current")
    if reason == "archived":
        past = store(tmp_path).set_archived(past.id, True)

    assert say(client, "続き", past.id).status_code == 409
    assert fake.requests == []
    assert store(tmp_path).get(past.id) == past


def test_unknown_conversation_is_not_recreated(tmp_path):
    """削除された会話に送っても、作り直さず「ない」と返す。"""
    fake = FakeOpenRouter(reply("はい"))
    response = say(make_client(tmp_path, fake), "続き", "00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404
    assert fake.requests == []
    assert saved(tmp_path) == []


def test_failure_is_sent_as_error_event(tmp_path):
    """クレジット切れなどの失敗は、会話欄に出せるエラーとして届き、HTTP の失敗にはならない。"""
    fake = FakeOpenRouter(httpx2.Response(402, json={"error": {"message": "no credits"}}))
    response = say(make_client(tmp_path, fake), "やあ")
    assert response.status_code == 200
    (event,) = events(response)
    assert event["type"] == "error"
    assert "クレジット" in event["message"]


def test_failed_conversation_is_saved_but_not_sent_again(tmp_path):
    """失敗した発言は理由と一緒に残るが、次の発言では LLM へ送らず、会話を続けられる。"""
    fake = FakeOpenRouter(httpx2.Response(500))
    client = make_client(tmp_path, fake)
    failed = events(say(client, "やあ"))[-1]
    fake.response = reply("はい")
    assert events(say(client, "もう一度", failed["conversation_id"]))[-1]["type"] == "done"

    assert [m["content"] for m in fake.requests[-1]["messages"][1:]] == ["もう一度"]
    (conversation,) = saved(tmp_path)
    assert [e.error is None for e in conversation.exchanges] == [False, True]


def test_interrupted_conversation_is_saved(tmp_path):
    """返答の途中で画面が閉じられても、届いたところまで残る。"""
    transport = httpx2.MockTransport(FakeOpenRouter(reply("こん", "は")).handler)
    assistant = AssistantDef(name="テスト子", prompt="", portrait_dir=tmp_path)
    router = create_assistant_router(
        AssistantDefRepository((tmp_path,), "current", assistant),
        ChatConfig(),
        OpenRouterClient("dummy-key", transport=transport),
        store(tmp_path),
        PreferencesStore(tmp_path / "data" / "config" / "preferences.yaml"),
    )
    (post_chat,) = (r.endpoint for r in router.routes if r.path == "/api/chat")

    async def read_first_then_close():
        response = await post_chat(ChatIn(message="やあ"))
        await anext(response.body_iterator)
        await response.body_iterator.aclose()

    asyncio.run(read_first_then_close())

    (conversation,) = saved(tmp_path)
    assert conversation.exchanges[0].reply == "こん"
    assert "中断" in conversation.exchanges[0].error


def test_conversation_survives_save_failure(tmp_path, caplog):
    """保存できなくても返答は届き、画面とコンソールに失敗が分かる。"""
    (tmp_path / "data").mkdir()
    # フォルダを作る場所をファイルで塞ぐ
    (tmp_path / "data" / "chats").write_text("", encoding="utf-8")
    response = say(make_client(tmp_path, FakeOpenRouter(reply("はい"))), "やあ")
    done = events(response)[-1]
    assert done["type"] == "done"
    assert "save_error" in done and "conversation_id" not in done
    assert "会話の保存に失敗" in caplog.text


def test_missing_api_key_is_sent_as_error_event(tmp_path):
    """API キーを設定し忘れても、画面が落ちずに会話欄で理由が分かる。"""
    response = say(make_client(tmp_path, api_key=None), "やあ")
    (event,) = events(response)
    assert event["type"] == "error"
    assert "OPENROUTER_API_KEY" in event["message"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"message": ""},
        {"message": "やあ", "conversation_id": "../memos"},
    ],
)
def test_invalid_request_is_rejected(tmp_path, body):
    """空の発言や、保存先の外を指す会話の ID は受け付けない。"""
    fake = FakeOpenRouter(reply("はい"))
    response = make_client(tmp_path, fake).post("/api/chat", json=body)
    assert response.status_code == 422
    assert fake.requests == []
