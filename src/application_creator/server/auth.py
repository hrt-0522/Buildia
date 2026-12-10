"""鍵と範囲の確かめ（docs/api.md#keys）。

CLI と道具は `Authorization: Bearer <鍵>`、画面は HttpOnly・SameSite=Strict のクッキー（ログインで鍵と替える）。
クッキーで来た書き込みは、Origin が自分の画面と同じかも確かめる（ほかのサイトのページから書かせない）。
"""

from collections.abc import Callable
from urllib.parse import urlsplit

from fastapi import Request

from application_creator.server.keys import Key, KeyStore, Scope
from application_creator.server.problems import ApiError

COOKIE = "ac_key"
COOKIE_MAX_AGE_S = 30 * 24 * 3600
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def key_store(request: Request) -> KeyStore:
    store: KeyStore = request.app.state.keys
    return store


def presented(request: Request) -> tuple[str | None, str]:
    """送られた鍵と、その来かた（bearer か cookie）。"""
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip(), "bearer"
    return request.cookies.get(COOKIE), "cookie"


def check_origin(request: Request) -> None:
    """ブラウザからの書き込みは、Origin が自分の画面（Host）と同じでなければ断る。"""
    origin = request.headers.get("origin")
    if origin is None or urlsplit(origin).netloc != request.headers.get("host"):
        raise ApiError(403, "ほかのサイトからは書けない")


def authorize(scope: Scope) -> Callable[[Request], Key]:
    """その範囲（read・operate・admin）の鍵を求める確かめを作る。書き換える操作は、記録の印も付ける。"""

    def check(request: Request) -> Key:
        if request.method not in SAFE_METHODS:
            request.state.audit = True  # 断ったものも記録する
        secret, via = presented(request)
        key = key_store(request).verify(secret)
        if key is None or key.revoked_at is not None:
            raise ApiError(401, "鍵が無いか、違うか、取り消されている", headers={"WWW-Authenticate": "Bearer"})
        request.state.key = key
        if not key.allows(scope):
            raise ApiError(403, f"この鍵には {scope} の範囲が無い")
        if via == "cookie" and request.method not in SAFE_METHODS:
            check_origin(request)
        return key

    check.__name__ = f"authorize_{scope}"
    return check
