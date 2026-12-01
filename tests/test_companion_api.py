"""companion_api モジュールのテスト: うちの子モードの画面に名前・立ち絵・会話が届くか確かめる。"""

import json

import httpx2
import pytest
from fastapi.testclient import TestClient

from shaberryta.app import create_app
from shaberryta.assistant import Assistant
from shaberryta.chat import OpenRouterClient
from shaberryta.config import ChatConfig, Config, PanelConfig, StorageConfig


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
        storage=StorageConfig(data_dir=tmp_path / "data"),
        panel=PanelConfig(plugins=()),
        chat=ChatConfig(model="dummy/model", max_turns=1),
    )
    assistant = Assistant(name="テスト子", prompt="口調の指示", portrait_dir=tmp_path / "portraits")
    transport = httpx2.MockTransport(fake.handler) if fake else None
    openrouter = OpenRouterClient(api_key, transport=transport)
    return TestClient(create_app(config, assistant, openrouter), base_url="http://localhost")


def events(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line]


def say(client: TestClient, *messages: tuple[str, str]):
    body = {"messages": [{"role": r, "content": c} for r, c in messages]}
    return client.post("/api/chat", json=body)


# --- アシスタントと立ち絵 ---


def test_assistant_name_is_served(tmp_path):
    """画面がアシスタントの名前を表示できる。"""
    assert make_client(tmp_path).get("/api/assistant").json() == {"name": "テスト子"}


def test_portrait_is_served(tmp_path):
    """立ち絵フォルダの画像が画面に届く。"""
    (tmp_path / "portraits").mkdir()
    (tmp_path / "portraits" / "neutral.png").write_bytes(b"dummy-image")
    response = make_client(tmp_path).get("/api/portraits/neutral")
    assert response.status_code == 200
    assert response.content == b"dummy-image"
    assert response.headers["content-type"] == "image/png"


def test_replaced_portrait_is_not_cached_blindly(tmp_path):
    """画像を差し替えたら、ブラウザが古い画像を使い続けずに確かめ直す。"""
    (tmp_path / "portraits").mkdir()
    (tmp_path / "portraits" / "neutral.png").write_bytes(b"dummy-image")
    response = make_client(tmp_path).get("/api/portraits/neutral")
    assert response.headers["cache-control"] == "no-cache"


def test_missing_portrait_is_404(tmp_path):
    """画像がなければ「ない」と返し、画面が仮の表示に切り替えられる。"""
    assert make_client(tmp_path).get("/api/portraits/neutral").status_code == 404


def test_portrait_outside_folder_is_not_served(tmp_path):
    """URL を細工しても、立ち絵フォルダの外のファイルは返さない。"""
    (tmp_path / "secret.png").write_bytes(b"secret")
    response = make_client(tmp_path).get("/api/portraits/..%2Fsecret")
    assert response.status_code in (404, 422)


# --- 会話 ---


def test_reply_is_streamed(tmp_path):
    """返答の断片が順に届き、最後に終わりの合図が来る。"""
    client = make_client(tmp_path, FakeOpenRouter(reply("こん", "にちは")))
    response = say(client, ("user", "やあ"))
    assert response.status_code == 200
    assert events(response) == [
        {"type": "delta", "text": "こん"},
        {"type": "delta", "text": "にちは"},
        {"type": "done"},
    ]


def test_settings_are_applied_to_request(tmp_path):
    """設定したモデルと往復数、アシスタントの口調の指示で LLM を呼ぶ。"""
    fake = FakeOpenRouter(reply("はい"))
    client = make_client(tmp_path, fake)
    say(
        client,
        ("user", "古い"),
        ("assistant", "古い返答"),
        ("user", "前"),
        ("assistant", "前の返答"),
        ("user", "今回"),
    )

    (request,) = fake.requests
    assert request["model"] == "dummy/model"
    assert request["messages"] == [
        {"role": "system", "content": "口調の指示"},
        {"role": "user", "content": "前"},
        {"role": "assistant", "content": "前の返答"},
        {"role": "user", "content": "今回"},
    ]


def test_failure_is_sent_as_error_event(tmp_path):
    """クレジット切れなどの失敗は、会話欄に出せるエラーとして届き、HTTP の失敗にはならない。"""
    fake = FakeOpenRouter(httpx2.Response(402, json={"error": {"message": "no credits"}}))
    response = say(make_client(tmp_path, fake), ("user", "やあ"))
    assert response.status_code == 200
    (event,) = events(response)
    assert event["type"] == "error"
    assert "クレジット" in event["message"]


def test_conversation_continues_after_failure(tmp_path):
    """一度失敗しても、次の発言で会話を続けられる。"""
    fake = FakeOpenRouter(httpx2.Response(500))
    client = make_client(tmp_path, fake)
    assert events(say(client, ("user", "やあ")))[-1]["type"] == "error"
    fake.response = reply("はい")
    assert events(say(client, ("user", "もう一度")))[-1]["type"] == "done"


def test_missing_api_key_is_sent_as_error_event(tmp_path):
    """API キーを設定し忘れても、画面が落ちずに会話欄で理由が分かる。"""
    response = say(make_client(tmp_path, api_key=None), ("user", "やあ"))
    (event,) = events(response)
    assert event["type"] == "error"
    assert "OPENROUTER_API_KEY" in event["message"]


@pytest.mark.parametrize(
    "messages",
    [
        [],
        [{"role": "user", "content": ""}],
        [{"role": "system", "content": "指示を上書き"}],
        [{"role": "user", "content": "やあ"}, {"role": "assistant", "content": "返答"}],
    ],
)
def test_invalid_conversation_is_rejected(tmp_path, messages):
    """空の発言や、画面からのシステムプロンプトの差し込みなど、不正な会話は受け付けない。"""
    fake = FakeOpenRouter(reply("はい"))
    response = make_client(tmp_path, fake).post("/api/chat", json={"messages": messages})
    assert response.status_code == 422
    assert fake.requests == []
