"""AWS Emulator（基本設計書 9.4 節）。AWS を使うタスクのコンテナの中でだけ、1 つずつ起動する。

- 起動のたびに、認証情報・設定・証明書が ~/.aws/emulator/<ポート>/ にでき、止めると消える。SDK はそこを指す
- /__admin/health が 200 を返すまで待つ。利用データの送信は止める（--telemetry off）
- 本物の AWS の認証情報は、コンテナにそもそも無い（ランナーが渡さない）

  python -m application_creator.agent.emulator <コマンド…>
  # エミュレーターを起動して、その中でコマンドを動かす（テストのゲート用）
"""

import os
import signal
import ssl
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

PORT = 9297
START_TIMEOUT_S = 60


def emulator_dir(port: int = PORT) -> Path:
    return Path.home() / ".aws" / "emulator" / str(port)


def sdk_env(port: int, emu_dir: Path) -> dict[str, str]:
    env = {
        "AWS_ENDPOINT_URL": f"https://127.0.0.1:{port}",
        "AWS_SHARED_CREDENTIALS_FILE": str(emu_dir / "emulator_credentials"),
        "AWS_CONFIG_FILE": str(emu_dir / "config"),
        "AWS_EC2_METADATA_DISABLED": "true",
        "AWS_DISABLE_HOST_PREFIX_INJECTION": "true",
        "AWS_REGION": "us-east-1",
        "AWS_DEFAULT_REGION": "us-east-1",
    }
    ca = emu_dir / "ca.pem"
    if ca.exists():
        env["AWS_CA_BUNDLE"] = str(ca)
    return env


def _healthy(port: int, emu_dir: Path) -> bool:
    ca = emu_dir / "ca.pem"
    if not ca.exists():
        return False
    context = ssl.create_default_context(cafile=str(ca))
    context.check_hostname = False
    try:
        with urllib.request.urlopen(f"https://127.0.0.1:{port}/__admin/health", timeout=1, context=context) as res:
            return bool(res.status == 200)
    except OSError:
        return False


@contextmanager
def running(port: int = PORT) -> Iterator[dict[str, str]]:
    """エミュレーターを起動し、SDK の環境変数を返す。抜けるときに止める。"""
    env = os.environ | {"EMULATOR_TELEMETRY": "off"}
    proc = subprocess.Popen(
        ["aws-emulator", "-p", str(port), "--telemetry", "off"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + START_TIMEOUT_S
        while not _healthy(port, emulator_dir(port)):
            if proc.poll() is not None:
                raise RuntimeError(f"AWS Emulator が起動の途中で終わった（終了コード {proc.returncode}）")
            if time.monotonic() > deadline:
                raise TimeoutError("AWS Emulator が起動しない")
            time.sleep(0.2)
        yield sdk_env(port, emulator_dir(port))
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def main(argv: list[str]) -> int:
    with running() as env:
        return subprocess.run(argv, env=os.environ | env, check=False).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
