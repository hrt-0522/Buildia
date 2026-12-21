"""#291 専用。検証済みの GGUF を 1 個だけ読み、同時に 1 問だけ処理する。"""

import argparse
import contextlib
import hashlib
import json
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib import import_module
from pathlib import Path

from pydantic import TypeAdapter

from buildia.puzzle_composer import Conditions, Plan, _request, _unique

MODEL = "smollm2-135m"
DIGEST = "ed5fa30c487b282ec156c29062f1222e5c20875a944ac98289dbd242e947f747"
Predict = Callable[[Conditions], str]


def load(path: Path) -> Predict:
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
            raise ValueError("GGUF SHA-256 mismatch")
    # 開発用の隔離環境だけに入れる。文法は要求本文から組み立てない。
    llama = import_module("llama_cpp")
    model = llama.Llama(model_path=str(path), n_ctx=1024, n_threads=4, n_threads_batch=4, verbose=False)
    schema = Plan.model_json_schema()
    # 先に希望の印を選ばせる。左右の配置に引きずられないようにする。
    order = ["target", "left", "layout", "action", "component", "version"]
    schema["properties"] = {key: schema["properties"][key] for key in order}
    grammar = llama.LlamaGrammar.from_json_schema(json.dumps(schema), verbose=False)

    def predict(case: Conditions) -> str:
        prompt = (
            "<|im_start|>system\nYou are a JSON assistant. Create a pirate chest puzzle. "
            "Choose a left icon (moon or star). Use the requested target. "
            "Mode flip means layout single, action flip. Mode pair means layout pair, action tap."
            "<|im_end|>\n"
            f"<|im_start|>user\nMode: {case.mode or 'any'}. Target: {case.target or 'any'}.<|im_end|>\n"
            "<|im_start|>assistant\n"
        )
        result = model(prompt, grammar=grammar, max_tokens=128, temperature=0, seed=291)
        choice = result["choices"][0]
        if choice["finish_reason"] != "stop":
            raise ValueError("incomplete")
        return str(choice["text"])

    return predict


def parse(body: bytes) -> Conditions:
    payload = json.loads(body, object_pairs_hook=_unique)
    fields = json.loads(payload["messages"][1]["content"], object_pairs_hook=_unique)
    case = TypeAdapter(Conditions).validate_python(
        dict(target=fields["target"], mode=fields["mode"], quick=fields["quick"], five_minutes=fields["minutes"] == 5)
    )
    if payload != _request(MODEL, case):
        raise ValueError("unexpected request")
    return case


def server(predict: Predict, port: int) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        timeout = 2

        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_POST(self) -> None:
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if (
                    self.path != "/v1/chat/completions"
                    or self.headers.get_content_type() != "application/json"
                    or "Transfer-Encoding" in self.headers
                    or not 0 < size <= 16384
                ):
                    raise ValueError
                case = parse(self.rfile.read(size))
            except (ValueError, TypeError, IndexError, KeyError, RecursionError, OSError):
                self.send_error(400)
                return
            try:
                message = {"role": "assistant", "content": predict(case)}
                response = json.dumps({"choices": [{"finish_reason": "stop", "message": message}]}).encode()
            except Exception:
                self.send_error(503)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    return HTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gguf", type=Path)
    args = parser.parse_args()
    with server(load(args.gguf), 8792) as http:
        print("ready: 127.0.0.1:8792", flush=True)
        with contextlib.suppress(KeyboardInterrupt):
            http.serve_forever()
