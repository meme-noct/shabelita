"""memos.api モジュールのテスト: メモの並べ替え・アーカイブ・削除などの API を確かめる。"""

import pytest
from fastapi.testclient import TestClient

from shaberryta.app import create_app
from shaberryta.assistant.definition import AssistantDef
from shaberryta.config import Config, PanelConfig
from shaberryta.paths import DataPaths


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path / "data"


def make_app(data_dir):
    # プラグインは読み込まず、実際の plugins フォルダに左右されないようにする
    config = Config(panel=PanelConfig(plugins=()))
    assistant = AssistantDef(name="テスト子", prompt="", portrait_dir=data_dir / "portraits")
    return create_app(config, assistant, DataPaths(home=data_dir, assistant_dirs=()))


@pytest.fixture
def client(data_dir):
    return TestClient(make_app(data_dir), base_url="http://localhost")


def test_memo_lifecycle(client):
    """メモを作成・一覧・取得・編集・削除する一連の操作ができる。"""
    created = client.post("/api/memos", json={"body": "会議の準備"})
    assert created.status_code == 201
    memo = created.json()
    assert memo["body"] == "会議の準備"

    assert client.get("/api/memos").json() == [memo]
    assert client.get(f"/api/memos/{memo['id']}").json() == memo

    updated = client.put(f"/api/memos/{memo['id']}", json={"body": "会議の準備(済)"})
    assert updated.status_code == 200
    assert updated.json()["body"] == "会議の準備(済)"
    assert updated.json()["created_at"] == memo["created_at"]

    archived = client.patch(f"/api/memos/{memo['id']}", json={"archived": True})
    assert archived.json()["archived"] is True
    assert client.delete(f"/api/memos/{memo['id']}").status_code == 204
    assert client.get("/api/memos").json() == []
    assert client.get("/api/memos", params={"archived": True}).json() == []


def test_archive_and_restore(client):
    """アーカイブしたメモは通常の一覧から外れ、元に戻すと通常の一覧に戻る。"""
    memo = client.post("/api/memos", json={"body": "しまうメモ"}).json()
    client.patch(f"/api/memos/{memo['id']}", json={"archived": True})
    assert client.get("/api/memos").json() == []
    assert [m["id"] for m in client.get("/api/memos", params={"archived": True}).json()] == [
        memo["id"]
    ]
    client.patch(f"/api/memos/{memo['id']}", json={"archived": False})
    assert [m["id"] for m in client.get("/api/memos").json()] == [memo["id"]]


def test_delete_requires_archive(client):
    """アーカイブしていないメモの削除は断り、メモは残る。"""
    memo = client.post("/api/memos", json={"body": "消せないメモ"}).json()
    response = client.delete(f"/api/memos/{memo['id']}")
    assert response.status_code == 409
    assert "アーカイブ" in response.json()["detail"]
    assert len(client.get("/api/memos").json()) == 1


def test_reorder(client):
    """並べ替えの結果が一覧に反映される。"""
    a = client.post("/api/memos", json={"body": "a"}).json()
    b = client.post("/api/memos", json={"body": "b"}).json()
    assert [m["id"] for m in client.get("/api/memos").json()] == [b["id"], a["id"]]
    response = client.post("/api/memos/order", json={"ids": [a["id"], b["id"]]})
    assert response.status_code == 204
    assert [m["id"] for m in client.get("/api/memos").json()] == [a["id"], b["id"]]


def test_reorder_rejects_bad_ids(client):
    """存在しない ID は 404、重複は 422 で断り、順序を変えない。"""
    a = client.post("/api/memos", json={"body": "a"}).json()
    assert client.post("/api/memos/order", json={"ids": ["no-such-id"]}).status_code == 404
    assert client.post("/api/memos/order", json={"ids": [a["id"], a["id"]]}).status_code == 422


def test_memos_survive_app_restart(client, data_dir):
    """作ったメモは、アプリを作り直しても API から読める。"""
    memo = client.post("/api/memos", json={"body": "残るメモ"}).json()
    restarted = TestClient(make_app(data_dir), base_url="http://localhost")
    assert restarted.get("/api/memos").json() == [memo]


@pytest.mark.parametrize("payload", [{"body": ""}, {}, {"body": 1}])
def test_invalid_body_is_rejected(client, payload):
    """本文のないメモや形の違う入力は保存しない。"""
    assert client.post("/api/memos", json=payload).status_code == 422
    assert client.get("/api/memos").json() == []


@pytest.mark.parametrize(
    ("method", "kwargs"),
    [
        ("get", {}),
        ("put", {"json": {"body": "本文"}}),
        ("patch", {"json": {"archived": True}}),
        ("delete", {}),
    ],
)
def test_unknown_memo_is_404(client, method, kwargs):
    """存在しないメモを操作すると「見つからない」と返す。"""
    response = getattr(client, method)("/api/memos/no-such-id", **kwargs)
    assert response.status_code == 404


def test_broken_file_is_reported(client, data_dir):
    """メモのファイルが壊れていると、画面に原因が伝わるエラーを返す。"""
    data_dir.mkdir()
    (data_dir / "memos.yaml").write_text("memos: [\n", encoding="utf-8")
    response = client.get("/api/memos")
    assert response.status_code == 500
    assert "YAML" in response.json()["detail"]
