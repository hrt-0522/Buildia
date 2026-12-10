"""値を置いて読む小さな HTTP の API。"""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

STORE: dict[str, str] = {}


class Handler(BaseHTTPRequestHandler):
    def send(self, status: int, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path == "/health":
            self.send(200, {"status": "ok"})
            return
        key = self.path.rsplit("/", 1)[-1]
        self.send(200, {"key": key, "value": STORE.get(key)})

    def do_PUT(self) -> None:
        key = self.path.rsplit("/", 1)[-1]
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        STORE[key] = body["value"]
        self.send(200, {"key": key, "value": body["value"]})

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - 親の引数の名前に合わせる
        return


def make_server(port: int) -> HTTPServer:
    return HTTPServer(("127.0.0.1", port), Handler)
