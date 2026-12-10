import json
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import kvapi


class KvApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = kvapi.make_server(0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, method: str, path: str, body: bytes | None = None) -> tuple[int, Any]:
        request = urllib.request.Request(self.base + path, data=body, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:  # noqa: S310 - 127.0.0.1 の試しのサーバー
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())

    def test_put_get_and_missing(self) -> None:
        self.assertEqual(self.call("PUT", "/items/k", b'{"value": "v"}'), (200, {"key": "k", "value": "v"}))
        self.assertEqual(self.call("GET", "/items/k"), (200, {"key": "k", "value": "v"}))
        self.assertEqual(self.call("GET", "/items/none")[0], 404)
        self.assertEqual(self.call("PUT", "/items/k", b"{")[0], 400)

    def test_contract_matches_server(self) -> None:
        spec = json.loads(Path("openapi.json").read_text(encoding="utf-8"))
        self.assertEqual(self.call("GET", "/health"), (200, {"status": "ok"}))
        self.assertIn("get", spec["paths"]["/health"])
        self.assertEqual(set(spec["paths"]["/items/{key}"]) - {"parameters"}, {"get", "put"})


if __name__ == "__main__":
    unittest.main()
