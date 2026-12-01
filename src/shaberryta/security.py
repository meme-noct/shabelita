"""Host / Origin ヘッダーの許可リストによる確認。

認証を持たないため、DNS リバインディングや他サイトからのリクエストをここで弾く。
"""

from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

DEFAULT_ALLOWED_HOSTS = ("localhost", "127.0.0.1", "::1")

# WebSocket で方針違反を表すクローズコード
WS_POLICY_VIOLATION = 1008


def host_from_host_header(value: str) -> str | None:
    """Host ヘッダーの値からポートを除いたホスト名を取り出す。"""
    value = value.strip().lower()
    if not value:
        return None
    if value.startswith("["):
        # IPv6 リテラル: [::1]:8000
        end = value.find("]")
        if end == -1:
            return None
        rest = value[end + 1 :]
        if rest and not rest.startswith(":"):
            return None
        return value[1:end]
    host, _, _port = value.partition(":")
    return host or None


def host_from_origin(value: str) -> str | None:
    """Origin ヘッダーの値からホスト名を取り出す。http(s) 以外は None。"""
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    return parts.hostname


class HostOriginGuard:
    """Host と Origin が許可リストにないリクエストを拒否する ASGI ミドルウェア。

    Origin ヘッダーがないリクエスト(アドレスバーからの直接アクセスなど)は Host だけを確認する。
    """

    def __init__(self, app: ASGIApp, allowed_hosts: Iterable[str]) -> None:
        self.app = app
        self.allowed_hosts = frozenset(h.lower() for h in allowed_hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}

        host = host_from_host_header(headers.get("host", ""))
        if host not in self.allowed_hosts:
            await self._reject(scope, receive, send, 400, "Invalid host header")
            return

        origin = headers.get("origin")
        if origin is not None and host_from_origin(origin) not in self.allowed_hosts:
            await self._reject(scope, receive, send, 403, "Origin not allowed")
            return

        await self.app(scope, receive, send)

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send, status: int, msg: str) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": WS_POLICY_VIOLATION})
            return
        await PlainTextResponse(msg, status_code=status)(scope, receive, send)
