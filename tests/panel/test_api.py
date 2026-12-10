"""panel.api モジュールのテスト: 画面が情報パネルのプラグイン一覧と結果を受け取れるか確かめる。"""

import textwrap

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from shabelita.panel.api import create_panel_router
from shabelita.panel.core import Panel, load_plugins

PLUGINS = {
    "hello": """
        from shabelita.panel import Item

        TITLE = "あいさつ"
        DEFAULT_INTERVAL = 30

        def collect(ctx):
            return [Item("挨拶", "こんにちは")]
    """,
    "broken": """
        def collect(ctx):
            raise RuntimeError("取得に失敗しました")
    """,
}


@pytest.fixture
def client(tmp_path):
    plugin_dir = tmp_path / "plugins"
    plugin_dir.mkdir()
    for name, source in PLUGINS.items():
        (plugin_dir / f"{name}.py").write_text(textwrap.dedent(source), encoding="utf-8")
    plugins = load_plugins(("hello", "broken", "missing"), plugin_dir, {})
    app = FastAPI()
    app.include_router(create_panel_router(Panel(plugins, data_dir=tmp_path / "data")))
    return TestClient(app)


def test_plugin_list_follows_load_order(client):
    """読み込んだプラグインが、指定した順に表示名と更新間隔つきで並ぶ。"""
    plugins = client.get("/api/panel").json()
    assert [p["name"] for p in plugins] == ["hello", "broken", "missing"]
    assert plugins[0] == {"name": "hello", "title": "あいさつ", "interval": 30}


def test_plugin_result_has_items(client):
    """プラグインの項目が画面に届く。"""
    result = client.get("/api/panel/hello").json()
    assert result["items"] == [{"label": "挨拶", "value": "こんにちは"}]
    assert result["error"] is None
    assert result["updated_at"]


@pytest.mark.parametrize("name", ["broken", "missing"])
def test_plugin_failure_is_data_not_http_error(client, name):
    """失敗したプラグインも正常な応答として返し、画面がその欄にエラーを表示できる。"""
    response = client.get(f"/api/panel/{name}")
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["error"]


def test_unknown_plugin_is_404(client):
    """有効にしていないプラグインは「見つからない」と返す。"""
    assert client.get("/api/panel/nothing").status_code == 404
