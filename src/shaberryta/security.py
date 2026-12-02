"""Host / Origin ヘッダーの許可リストによる確認と、ブラウザ向けのセキュリティヘッダー。

認証を持たないため、DNS リバインディングや他サイトからのリクエストをここで弾く。
書き込み系のリクエストは、ブラウザが付ける Sec-Fetch-Site でも他サイト発を弾く。
応答には、別サイトへの埋め込み(クリックジャッキング)や型の推測を防ぐヘッダーを付ける。
"""

from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

DEFAULT_ALLOWED_HOSTS = ("localhost", "127.0.0.1", "::1")

# 他サイトから届く書き込みを防ぐため、これらのメソッドでは同一オリジン以外を弾く
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Sec-Fetch-Site が same-origin(自サイト)と none(アドレスバーなどの直接操作)なら許可する
ALLOWED_FETCH_SITES = frozenset({"same-origin", "none"})

SECURITY_HEADERS = (
    (b"x-frame-options", b"DENY"),
    (b"content-security-policy", b"frame-ancestors 'none'"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
)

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

        fetch_site = headers.get("sec-fetch-site")
        is_write = scope["type"] == "http" and scope["method"] not in SAFE_METHODS
        if is_write and fetch_site is not None and fetch_site not in ALLOWED_FETCH_SITES:
            await self._reject(scope, receive, send, 403, "Cross-site request not allowed")
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), *SECURITY_HEADERS]}
            await send(message)

        await self.app(scope, receive, send_with_headers)

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send, status: int, msg: str) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": WS_POLICY_VIOLATION})
            return
        await PlainTextResponse(msg, status_code=status, headers=dict(_header_items()))(
            scope, receive, send
        )


def _header_items() -> list[tuple[str, str]]:
    return [(k.decode(), v.decode()) for k, v in SECURITY_HEADERS]
