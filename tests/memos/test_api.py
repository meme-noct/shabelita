"""memos.api モジュールのテスト: メモの API が作成・一覧・編集・削除に正しく応えるか確かめる。"""

import pytest
from fastapi.testclient import TestClient

from shaberryta.app import create_app
from shaberryta.companion.assistant import Assistant
from shaberryta.config import Config, PanelConfig, StorageConfig


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path / "data"


def make_app(data_dir):
    # プラグインは読み込まず、実際の plugins フォルダに左右されないようにする
    config = Config(storage=StorageConfig(data_dir=data_dir), panel=PanelConfig(plugins=()))
    assistant = Assistant(name="テスト子", prompt="", portrait_dir=data_dir / "portraits")
    return create_app(config, assistant)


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

    assert client.delete(f"/api/memos/{memo['id']}").status_code == 204
    assert client.get("/api/memos").json() == []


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
    [("get", {}), ("put", {"json": {"body": "本文"}}), ("delete", {})],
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
