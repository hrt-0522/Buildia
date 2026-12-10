"""値を置いて読む小さな HTTP の API。値はメモリに持つ。"""

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

PREFIX = "/items/"


class Handler(BaseHTTPRequestHandler):
    store: dict[str, str] = {}
    lock = threading.Lock()

    def send(self, status: int, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path == "/health":
            self.send(200, {"status": "ok"})
        elif self.path.startswith(PREFIX):
            key = self.path[len(PREFIX) :]
            with self.lock:
                value = self.store.get(key)
            if value is None:
                self.send(404, {"error": "not found"})
            else:
                self.send(200, {"key": key, "value": value})
        else:
            self.send(404, {"error": "not found"})

    def do_PUT(self) -> None:
        if not self.path.startswith(PREFIX):
            self.send(404, {"error": "not found"})
            return
        key = self.path[len(PREFIX) :]
        raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        try:
            body = json.loads(raw)
        except ValueError:
            self.send(400, {"error": "本文が JSON ではない"})
            return
        value = body.get("value") if isinstance(body, dict) else None
        if not isinstance(value, str):
            self.send(400, {"error": "value は文字列にする"})
            return
        with self.lock:
            self.store[key] = value
        self.send(200, {"key": key, "value": value})

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - 親の引数の名前に合わせる
        return


def make_server(port: int) -> HTTPServer:
    return HTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    make_server(parser.parse_args().port).serve_forever()
