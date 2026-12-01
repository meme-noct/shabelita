"""security モジュールのテスト: Host / Origin の許可リストで外部からの要求を弾けるか確かめる。"""

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route, WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from shaberryta.security import (
    DEFAULT_ALLOWED_HOSTS,
    WS_POLICY_VIOLATION,
    HostOriginGuard,
    host_from_host_header,
    host_from_origin,
)

# WebSocket の接続では TestClient の base_url が使われないため、完全な URL を渡す
WS_URL = "ws://localhost/ws"


async def ok(request):
    return PlainTextResponse("ok")


async def ws_echo(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_text("ok")
    await websocket.close()


def make_client(extra_hosts=()):
    app = Starlette(
        routes=[Route("/", ok, methods=["GET", "POST"]), WebSocketRoute("/ws", ws_echo)]
    )
    guarded = HostOriginGuard(app, allowed_hosts=(*DEFAULT_ALLOWED_HOSTS, *extra_hosts))
    return TestClient(guarded, base_url="http://localhost")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("localhost", "localhost"),
        ("localhost:8000", "localhost"),
        ("LocalHost:8000", "localhost"),
        ("127.0.0.1:8000", "127.0.0.1"),
        ("[::1]:8000", "::1"),
        ("[::1]", "::1"),
        ("", None),
        ("[::1", None),
        ("[::1]x", None),
    ],
)
def test_host_header_parsing(value, expected):
    """ポートの有無や IPv6 表記に関わらず、Host ヘッダーのホスト名を正しく取り出す。"""
    assert host_from_host_header(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("http://localhost:8000", "localhost"),
        ("https://[::1]:8000", "::1"),
        ("null", None),
        ("file://", None),
        ("http://[bad", None),
    ],
)
def test_origin_parsing(value, expected):
    """Origin ヘッダーからホスト名を取り出し、http(s) 以外の出どころは認めない。"""
    assert host_from_origin(value) == expected


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000", "[::1]:8000"])
def test_localhost_is_allowed(host):
    """ホスト自身のブラウザからのアクセスは通る。"""
    response = make_client().get("/", headers={"host": host})
    assert response.status_code == 200


def test_unknown_host_is_rejected():
    """DNS リバインディングで別名から届いたリクエストを弾く。"""
    response = make_client().get("/", headers={"host": "evil.example:8000"})
    assert response.status_code == 400


def test_cross_site_origin_is_rejected():
    """他サイトのページから送られたリクエストを弾く。"""
    response = make_client().post("/", headers={"origin": "http://evil.example"})
    assert response.status_code == 403


def test_null_origin_is_rejected():
    """出どころを隠したリクエスト(Origin: null)を弾く。"""
    response = make_client().post("/", headers={"origin": "null"})
    assert response.status_code == 403


def test_same_origin_is_allowed():
    """自分の画面から送ったリクエストは通る。"""
    response = make_client().post("/", headers={"origin": "http://localhost:8000"})
    assert response.status_code == 200


def test_extra_host_from_config_is_allowed():
    """設定で追加したホスト名からのアクセスは通る。"""
    client = make_client(extra_hosts=("my-pc.local",))
    response = client.get(
        "/", headers={"host": "my-pc.local:8000", "origin": "http://my-pc.local:8000"}
    )
    assert response.status_code == 200


def test_websocket_from_other_site_is_rejected():
    """WebSocket でも他サイトからの接続を弾く。"""
    with (
        pytest.raises(WebSocketDisconnect) as exc_info,
        make_client().websocket_connect(WS_URL, headers={"origin": "http://evil.example"}),
    ):
        pass
    assert exc_info.value.code == WS_POLICY_VIOLATION


def test_websocket_from_localhost_is_allowed():
    """自分の画面からの WebSocket 接続は通る。"""
    with make_client().websocket_connect(WS_URL, headers={"origin": "http://localhost"}) as ws:
        assert ws.receive_text() == "ok"
