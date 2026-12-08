"""app モジュールのテスト: Web画面配信とアクセス許可リスト機能のチェック """

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shaberryta.app import STATIC_DIR, create_app
from shaberryta.assistant.definition import AssistantDef
from shaberryta.config import Config, PanelConfig, ServerConfig
from shaberryta.paths import DataPaths


@pytest.fixture
def config():
    # 既定では追加プラグインのフォルダを読まないので、実際のファイルには触れない
    return Config()


@pytest.fixture
def paths(tmp_path):
    # 実際のデータフォルダに触れないよう、一時フォルダを使う
    return DataPaths(home=tmp_path / "data", assistant_dirs=(tmp_path / "assistants",))


@pytest.fixture
def assistant(tmp_path):
    return AssistantDef(name="テスト子", prompt="", portrait_dir=tmp_path / "portraits")


def test_index_is_served(config, assistant, paths):
    """ブラウザでトップを開くと画面が表示される。"""
    client = TestClient(create_app(config, assistant, paths), base_url="http://localhost")
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_guard_is_applied(config, assistant, paths):
    """組み立てたアプリにも Host の確認が効いている。"""
    client = TestClient(create_app(config, assistant, paths), base_url="http://localhost")
    response = client.get("/", headers={"host": "evil.example"})
    assert response.status_code == 400


def test_allowed_hosts_from_config_are_used(config, assistant, paths):
    """設定で追加したホスト名がアプリの許可リストに反映される。"""
    config = replace(config, server=ServerConfig(allowed_hosts=("my-pc.local",)))
    client = TestClient(create_app(config, assistant, paths), base_url="http://my-pc.local")
    assert client.get("/").status_code == 200


def test_api_docs_are_disabled(config, assistant, paths):
    """外部 CDN を読み込む API ドキュメント画面を公開しない。"""
    client = TestClient(create_app(config, assistant, paths), base_url="http://localhost")
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        "/favicon.svg",
        "/style.css",
        "/app.js",
        "/api.js",
        "/memos.js",
        "/panel.js",
        "/assistant.js",
        "/history.js",
        "/ui.js",
        "/vendor/preact.js",
        "/vendor/preact-hooks.js",
        "/vendor/htm.js",
    ],
)
def test_screen_assets_are_served(config, assistant, paths, path):
    """画面に必要なファイルが配信される。"""
    client = TestClient(create_app(config, assistant, paths), base_url="http://localhost")
    assert client.get(path).status_code == 200


def test_import_map_points_to_bundled_files(config, assistant, paths):
    """import map で名前を付けたライブラリが、同梱したファイルとして配信される。"""
    client = TestClient(create_app(config, assistant, paths), base_url="http://localhost")
    page = client.get("/").text
    found = re.search(r'<script type="importmap">(.*?)</script>', page, re.DOTALL)
    assert found
    imports = json.loads(found.group(1))["imports"]
    assert imports
    for url in imports.values():
        assert client.get(url).status_code == 200, url


def test_index_reveals_nothing_in_normal_mode(config, assistant, paths):
    """通常モードで最初に届く HTML には、ソースを覗いても分かる手がかりを入れない。"""
    client = TestClient(create_app(config, assistant, paths), base_url="http://localhost")
    html = client.get("/").text
    for word in ("うちの子", "立ち絵", "会話"):
        assert word not in html


def test_screen_does_not_load_external_resources():
    """画面は外部のサイトからファイルを読み込まず、ネットワークなしでも表示できる。"""
    # SVG の名前空間の宣言は通信しないので除く
    external = re.compile(r"https?://(?!www\.w3\.org/)")
    # 同梱ライブラリのライセンスや説明など、画面が読み込まないファイルは対象外
    loaded = {".html", ".js", ".css", ".svg"}
    for path in STATIC_DIR.rglob("*"):
        if path.is_file() and path.suffix in loaded:
            assert not external.search(path.read_text(encoding="utf-8")), path.name


def test_screen_does_not_open_dialogs():
    """ダイアログを開いている間はモードを切り替えられず、うちの子を即座に隠せなくなるため使わない。"""
    dialog = re.compile(r"\b(alert|confirm|prompt)\s*\(")
    for path in STATIC_DIR.glob("*.js"):
        assert not dialog.search(path.read_text(encoding="utf-8")), path.name


def test_builtin_pc_status_is_enabled_by_default(config, assistant, paths):
    """設定を書かなくても、情報パネルに PC の状態が表示される。"""
    client = TestClient(create_app(config, assistant, paths), base_url="http://localhost")
    assert [p["name"] for p in client.get("/api/panel").json()] == ["pc_status"]


def test_relative_plugin_dir_is_under_data_folder(config, assistant, paths):
    """相対パスで指定した追加プラグインのフォルダは、起動したフォルダではなくデータフォルダから探す。"""
    plugin_dir = paths.home / "my-plugins"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "hello.py").write_text(
        'TITLE = "自作"\n\ndef collect(ctx):\n    return []\n', encoding="utf-8"
    )
    config = replace(
        config, panel=PanelConfig(plugins=("hello",), plugin_dir=Path("my-plugins"))
    )
    client = TestClient(create_app(config, assistant, paths), base_url="http://localhost")
    assert [p["title"] for p in client.get("/api/panel").json()] == ["自作"]
