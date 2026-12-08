"""conversations.api モジュールのテスト: 過去のチャットログを読み返し、整理できるか確かめる。"""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from shaberryta.app import create_app
from shaberryta.assistant.definition import AssistantDef
from shaberryta.config import AssistantConfig, Config, PanelConfig
from shaberryta.conversations.store import ConversationStore, Exchange
from shaberryta.paths import DataPaths

UNKNOWN_ID = "00000000-0000-0000-0000-000000000000"


@pytest.fixture
def client(tmp_path):
    config = Config(
        panel=PanelConfig(plugins=()),
        assistant=AssistantConfig(folder="current"),
    )
    assistant = AssistantDef(name="テスト子", prompt="", portrait_dir=tmp_path / "portraits")
    paths = DataPaths(home=tmp_path / "data", assistant_dirs=(tmp_path / "assistants",))
    app = create_app(config, assistant, paths)
    return TestClient(app, base_url="http://localhost")


@pytest.fixture
def store(tmp_path):
    return ConversationStore(tmp_path / "data" / "chats")


def create(store, folder="current", name="テスト子", user="やあ"):
    at = datetime(2026, 1, 1, tzinfo=UTC)
    return store.create(folder, name, Exchange(at, at, "dummy/model", user, "返答"))


def listed(client, **params) -> list[dict]:
    return client.get("/api/conversations", params=params).json()["conversations"]


def test_list_shows_who_was_talked_with(client, store):
    """一覧で誰との会話かが分かり、相手がもういない会話は区別できる。"""
    create(store)
    create(store, folder="gone", name="昔の子")
    assistants = {c["assistant"]["name"]: c["assistant"]["available"] for c in listed(client)}
    assert assistants == {"テスト子": True, "昔の子": False}


def test_conversation_can_be_read(client, store):
    """過去の会話を開くと、発言と返答を読み返せる。"""
    conversation = create(store)
    data = client.get(f"/api/conversations/{conversation.id}").json()
    assert data["title"] == "やあ"
    assert data["exchanges"] == [{"user": "やあ", "reply": "返答", "error": None}]


def test_list_can_be_searched(client, store):
    """検索語で一覧を絞れる。"""
    create(store, user="京都の話")
    create(store, user="大阪の話")
    assert [c["title"] for c in listed(client, q="京都")] == ["京都の話"]


def test_title_can_be_changed(client, store):
    """タイトルを変えられ、アーカイブの状態は変わらない。"""
    conversation = create(store)
    response = client.patch(f"/api/conversations/{conversation.id}", json={"title": "新しい名前"})
    assert (response.json()["title"], response.json()["archived"]) == ("新しい名前", False)


def test_archive_then_delete(client, store):
    """アーカイブしてから削除する、の順でだけ会話を消せる。"""
    conversation = create(store)
    url = f"/api/conversations/{conversation.id}"
    assert client.delete(url).status_code == 409

    client.patch(url, json={"archived": True})
    assert listed(client) == []
    assert [c["id"] for c in listed(client, archived=True)] == [conversation.id]
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
def test_unknown_conversation_is_404(client, method):
    """ない会話を操作したら「ない」と分かる。"""
    kwargs = {"json": {"archived": True}} if method == "patch" else {}
    response = getattr(client, method)(f"/api/conversations/{UNKNOWN_ID}", **kwargs)
    assert response.status_code == 404


def test_broken_file_is_reported(client, store):
    """読めない会話は黙って消さず画面に知らせ、開こうとすると理由が分かる。"""
    store.directory.mkdir(parents=True)
    (store.directory / f"{UNKNOWN_ID}.yaml").write_text("[", encoding="utf-8")
    assert client.get("/api/conversations").json()["broken_files"] == [f"{UNKNOWN_ID}.yaml"]
    response = client.get(f"/api/conversations/{UNKNOWN_ID}")
    assert response.status_code == 500
    assert "読めません" in response.json()["detail"]
