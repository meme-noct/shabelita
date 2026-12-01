"""app モジュールのテスト: 組み立てたアプリが画面を配信し、許可リストの確認が効くか確かめる。"""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from shaberryta.app import create_app
from shaberryta.config import Config, ServerConfig, StorageConfig


@pytest.fixture
def config(tmp_path):
    # 実際の data フォルダに触れないよう、保存先を一時フォルダにする
    return Config(storage=StorageConfig(data_dir=tmp_path))


def test_index_is_served(config):
    """ブラウザでトップを開くと画面が表示される。"""
    client = TestClient(create_app(config), base_url="http://localhost")
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_guard_is_applied(config):
    """組み立てたアプリにも Host の確認が効いている。"""
    client = TestClient(create_app(config), base_url="http://localhost")
    response = client.get("/", headers={"host": "evil.example"})
    assert response.status_code == 400


def test_allowed_hosts_from_config_are_used(config):
    """設定で追加したホスト名がアプリの許可リストに反映される。"""
    config = replace(config, server=ServerConfig(allowed_hosts=("my-pc.local",)))
    client = TestClient(create_app(config), base_url="http://my-pc.local")
    assert client.get("/").status_code == 200


def test_api_docs_are_disabled(config):
    """外部 CDN を読み込む API ドキュメント画面を公開しない。"""
    client = TestClient(create_app(config), base_url="http://localhost")
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
