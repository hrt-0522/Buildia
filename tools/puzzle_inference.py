"""#299 開発専用。検証済みの GGUF を 1 個だけ読み、同時に 1 問だけ処理する。"""

import argparse
import contextlib
import hashlib
import json
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib import import_module
from itertools import count
from pathlib import Path

from pydantic import TypeAdapter

from buildia.puzzle_composer import ICONS, Conditions, Plan, _request, _unique

MODEL = "smollm2-135m"
DIGEST = "ed5fa30c487b282ec156c29062f1222e5c20875a944ac98289dbd242e947f747"
Predict = Callable[[Conditions], str]


def grammar(case: Conditions) -> str:
    """GBNF の各枝は成立する1問全体。リクエストの文字列は文法に埋め込まない。"""
    choices = []
    for left in ICONS:
        for target in ICONS:
            for single in (False, True):
                plan = Plan(
                    version=1,
                    component="chestChoice",
                    left=left,
                    target=target,
                    layout="single" if single else "pair",
                    action="flip" if single else "tap",
                )
                if plan.matches(case):
                    choices.append(json.dumps(plan.model_dump_json()))
    return "root ::= " + " | ".join(choices)


def load(path: Path) -> Predict:
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
            raise ValueError("GGUF SHA-256 mismatch")
    # 開発用の隔離環境だけに入れる。文法に使うのは検証済みの条件だけ。
    llama = import_module("llama_cpp")
    model = llama.Llama(model_path=str(path), n_ctx=1024, n_threads=4, n_threads_batch=4, verbose=False)
    seeds = count(299)

    def predict(case: Conditions) -> str:
        allowed = llama.LlamaGrammar.from_string(grammar(case), verbose=False)
        prompt = (
            "<|im_start|>system\nYou are a JSON assistant. Create a pirate chest puzzle. "
            "Choose a left icon (moon or star). Use the requested target. "
            "Mode flip means layout single, action flip. Mode pair means layout pair, action tap."
            "<|im_end|>\n"
            f"<|im_start|>user\nMode: {case.mode or 'any'}. Target: {case.target or 'any'}.<|im_end|>\n"
            "<|im_start|>assistant\n"
        )
        # 逐次処理で同じ順の試行を再現できるよう、生成ごとに seed を進める。
        result = model(prompt, grammar=allowed, max_tokens=128, temperature=2.5, top_p=1.0, min_p=0.0, seed=next(seeds))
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
