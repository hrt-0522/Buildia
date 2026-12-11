# 値を置いて読む小さな HTTP の API

キーごとに文字列を 1 つ置いて読める、小さな HTTP の API がほしい。値はメモリに持つだけでよい。

- Python 3.12 の標準ライブラリ（`http.server`）だけを使う。ファイルは根の `kvapi.py` 1 つ
- `kvapi.make_server(port: int) -> http.server.HTTPServer` を持つ。`127.0.0.1` で待つ。テストは port 0 で起こす
- `python -m kvapi --port 8000` で動く
- 答えはどれも JSON で、`Content-Type: application/json`

| 道 | 答え |
|---|---|
| `GET /health` | 200 `{"status": "ok"}` |
| `PUT /items/<key>`（本文 `{"value": "<文字列>"}`） | 200 `{"key": "<key>", "value": "<文字列>"}` |
| `GET /items/<key>` | 200 `{"key": ..., "value": ...}`。無ければ 404 `{"error": "not found"}` |

- `PUT` の本文が JSON でないか、`value` が文字列でなければ 400 `{"error": "<理由>"}`
- API の約束を根の `openapi.json`（OpenAPI 3.1）に書く。上の道（`/health` と `/items/{key}` の GET・PUT）を全部載せる
- 約束のテストも書く：`openapi.json` に載った道と、動くサーバーの答えが合うこと
- テストは `python -m unittest discover -s tests` で動く
