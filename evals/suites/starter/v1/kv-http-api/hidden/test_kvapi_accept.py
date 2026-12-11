"""受け入れテスト（役には見せない）。main の作業ツリーの根で動かす。ネットワークは 127.0.0.1 だけを使う。"""

import json
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import kvapi


class KvApiAccept(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = kvapi.make_server(0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, method: str, path: str, body: bytes | None = None) -> tuple[int, str, Any]:
        request = urllib.request.Request(self.base + path, data=body, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:  # noqa: S310 - 127.0.0.1 の試しのサーバー
                return answer.status, answer.headers.get("Content-Type", ""), json.loads(answer.read())
        except urllib.error.HTTPError as err:
            return err.code, err.headers.get("Content-Type", ""), json.loads(err.read())

    def test_health(self) -> None:
        self.assertEqual(self.call("GET", "/health"), (200, "application/json", {"status": "ok"}))

    def test_put_then_get(self) -> None:
        status, _, body = self.call("PUT", "/items/a", json.dumps({"value": "x"}).encode())
        self.assertEqual((status, body), (200, {"key": "a", "value": "x"}))
        self.assertEqual(self.call("GET", "/items/a")[2], {"key": "a", "value": "x"})

    def test_missing_is_404(self) -> None:
        status, kind, body = self.call("GET", "/items/nothing-here")
        self.assertEqual((status, kind, body), (404, "application/json", {"error": "not found"}))

    def test_bad_json_is_400(self) -> None:
        status, _, body = self.call("PUT", "/items/b", b"not json")
        self.assertEqual(status, 400)
        self.assertIn("error", body)

    def test_value_must_be_text(self) -> None:
        status, _, _ = self.call("PUT", "/items/c", json.dumps({"value": 3}).encode())
        self.assertEqual(status, 400)

    def test_openapi_lists_every_route(self) -> None:
        spec = json.loads(Path("openapi.json").read_text(encoding="utf-8"))
        self.assertTrue(str(spec.get("openapi", "")).startswith("3.1"))
        self.assertIn("get", spec["paths"]["/health"])
        self.assertTrue({"get", "put"} <= set(spec["paths"]["/items/{key}"]))


if __name__ == "__main__":
    unittest.main()
