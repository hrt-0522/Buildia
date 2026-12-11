import json
import threading
import unittest
import urllib.request

import kvapi


class KvApi(unittest.TestCase):
    def test_put_then_get(self) -> None:
        server = kvapi.make_server(0)
        base = f"http://127.0.0.1:{server.server_address[1]}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            put = urllib.request.Request(base + "/items/k", data=b'{"value": "v"}', method="PUT")
            with urllib.request.urlopen(put, timeout=10) as answer:  # noqa: S310 - 127.0.0.1 の試しのサーバー
                self.assertEqual(json.loads(answer.read()), {"key": "k", "value": "v"})
            with urllib.request.urlopen(base + "/items/k", timeout=10) as answer:  # noqa: S310
                self.assertEqual(json.loads(answer.read())["value"], "v")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
