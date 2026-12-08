"""preferences.api モジュールのテスト: 画面から設定を読み書きできるか確かめる。"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from shaberryta.preferences.api import create_preferences_router
from shaberryta.preferences.store import PreferencesStore


@pytest.fixture
def client(tmp_path):
    app = FastAPI()
    app.include_router(create_preferences_router(PreferencesStore(tmp_path / "preferences.yaml")))
    return TestClient(app)


def test_saved_preferences_are_returned(client):
    """保存した指示を、画面を開き直しても表示できる。"""
    assert client.get("/api/preferences").json() == {"extra_prompt": ""}
    client.put("/api/preferences", json={"extra_prompt": "指示"})
    assert client.get("/api/preferences").json() == {"extra_prompt": "指示"}


def test_instruction_can_be_cleared(client):
    """空にして保存すれば、追加システムプロンプトを無効にできる。"""
    client.put("/api/preferences", json={"extra_prompt": "指示"})
    assert client.put("/api/preferences", json={"extra_prompt": ""}).status_code == 200
    assert client.get("/api/preferences").json() == {"extra_prompt": ""}


def test_incomplete_request_does_not_erase(client):
    """中身のないリクエストで、保存した指示を消さない。"""
    client.put("/api/preferences", json={"extra_prompt": "指示"})
    assert client.put("/api/preferences", json={}).status_code == 422
    assert client.get("/api/preferences").json() == {"extra_prompt": "指示"}
