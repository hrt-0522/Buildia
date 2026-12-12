"""API を呼ぶ：つなぎ先・鍵・失敗の形（Problem Details）・一覧のページ送り。

docs/api.md の決まりは、ここに 1 つだけ書く。
"""

import json
import os
import subprocess
import sys
from collections.abc import Iterator, Mapping
from typing import Any

import httpx2 as httpx

from buildia.client.spec import Operation, operations

DEFAULT_URL = "http://127.0.0.1:8765"
URL_ENV = "BUILDIA_URL"
KEY_ENV = "BUILDIA_KEY"
OLD_URL_ENV = "APPLICATION_CREATOR_URL"  # 名前を変える前（Application Creator のころ）。新しい名前が無ければ読む
OLD_KEY_ENV = "APPLICATION_CREATOR_KEY"
KEYCHAIN_SERVICE = "buildia"
OLD_KEYCHAIN_SERVICE = "application-creator"
MAX_PAGES = 100


class ApiError(Exception):
    """API が断った（4xx・5xx）か、つながらなかった。problem は Problem Details（code・detail）。"""

    def __init__(self, status: int, problem: dict[str, Any]) -> None:
        self.status = status
        self.problem = problem
        super().__init__(f"{status} {problem.get('code', 'internal')}: {problem.get('detail', '')}")

    @property
    def code(self) -> str:
        return str(self.problem.get("code", "internal"))


def key_from_keychain(entry: str) -> str | None:
    """macOS のキーチェーンにしまった鍵（サービス buildia、アカウントは入口の名前）。無ければ None。

    新しい名前の項目が無ければ、前の名前（application-creator）の項目を読む。
    """
    if sys.platform != "darwin":
        return None
    for service in (KEYCHAIN_SERVICE, OLD_KEYCHAIN_SERVICE):
        try:
            done = subprocess.run(
                ["security", "find-generic-password", "-s", service, "-a", entry, "-w"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout.strip()
    return None


class Client:
    """API の客。http を渡せば、それを使う（テストではサーバーの TestClient を渡す）。"""

    def __init__(self, base_url: str = DEFAULT_URL, key: str | None = None, http: httpx.Client | None = None) -> None:
        self.http = http if http is not None else httpx.Client(base_url=base_url, timeout=60.0)
        self.http.headers["Accept"] = "application/json"
        if key:
            self.http.headers["Authorization"] = f"Bearer {key}"
        self.operations = operations()

    @classmethod
    def from_env(cls, entry: str, environ: Mapping[str, str] | None = None) -> "Client":
        """つなぎ先は BUILDIA_URL、鍵は BUILDIA_KEY か、キーチェーン。"""
        env = os.environ if environ is None else environ
        key = env.get(KEY_ENV) or env.get(OLD_KEY_ENV) or key_from_keychain(entry)
        return cls(env.get(URL_ENV) or env.get(OLD_URL_ENV) or DEFAULT_URL, key)

    def operation(self, operation_id: str) -> Operation:
        try:
            return self.operations[operation_id]
        except KeyError:
            raise ApiError(400, {"code": "validation_failed", "detail": f"{operation_id} という操作は無い"}) from None

    def _request(self, op: Operation, args: Mapping[str, Any], body: Any) -> httpx.Response:
        try:
            url = op.url(dict(args))
        except KeyError as exc:
            raise ApiError(400, {"code": "validation_failed", "detail": f"{exc.args[0]} が要る"}) from None
        query = {p.name: _query_value(args[p.name]) for p in op.query_params if args.get(p.name) is not None}
        try:
            return self.http.request(op.method.upper(), url, params=query, json=body if op.body is not None else None)
        except httpx.HTTPError as exc:
            raise ApiError(503, {"code": "internal", "detail": f"サーバーにつながらない：{exc}"}) from exc

    def call(self, operation_id: str, args: Mapping[str, Any] | None = None, body: Any = None) -> Any:
        """操作を 1 回呼び、答え（JSON）を返す。断られたら ApiError。"""
        op = self.operation(operation_id)
        if op.body is not None and body is None:
            body = {}
        res = self._request(op, args or {}, body)
        return _answer(res)

    def call_all(self, operation_id: str, args: Mapping[str, Any] | None = None) -> list[Any]:
        """一覧を最後のページまで読む。"""
        args = dict(args or {})
        args.setdefault("limit", 200)
        items: list[Any] = []
        for _ in range(MAX_PAGES):
            page = self.call(operation_id, args)
            items.extend(page["items"])
            if page.get("next_cursor") is None:
                return items
            args["cursor"] = page["next_cursor"]
        return items

    def stream(self, operation_id: str, args: Mapping[str, Any] | None = None) -> Iterator[str]:
        """知らせの流れ（text/event-stream）の行を、届いたものから返す。"""
        op = self.operation(operation_id)
        try:
            url = op.url(dict(args or {}))
        except KeyError as exc:
            raise ApiError(400, {"code": "validation_failed", "detail": f"{exc.args[0]} が要る"}) from None
        try:
            with self.http.stream(op.method.upper(), url, timeout=None) as res:
                if res.status_code >= 400:
                    res.read()
                    _answer(res)
                yield from (line for line in res.iter_lines() if line)
        except httpx.HTTPError as exc:
            raise ApiError(503, {"code": "internal", "detail": f"サーバーにつながらない：{exc}"}) from exc


def _query_value(value: Any) -> Any:
    if isinstance(value, bool):
        return "true" if value else "false"
    return value


def _answer(res: httpx.Response) -> Any:
    if res.status_code < 400:
        return res.json() if res.content else None
    try:
        problem = res.json()
        if not isinstance(problem, dict):
            raise ValueError
    except (json.JSONDecodeError, ValueError):
        problem = {"code": "internal", "detail": res.text[:500] or res.reason_phrase}
    raise ApiError(res.status_code, problem)
