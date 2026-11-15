"""スパイク 2：AWS Emulator が、Apple シリコン（arm64）の Colima のコンテナで動くかを確かめる。

確かめること
  A. コンテナの中で、ふつうのユーザーで起動でき、/__admin/health が 200 を返すまでの時間
  B. boto3 から S3・DynamoDB・SQS を、そのまま使えるか（基本設計書 9.4 の環境変数の渡し方）
  C. 未実装の操作が HTTP 501 を返すか、その返り方（フィンガープリントで見分けるため）
  D. 何もしていないときと、資源を作ったあとのエミュレーターのメモリ
  E. SIGTERM で止めたとき、きれいに終わり、作ったファイルを消すか

結果は標準出力と /out/result.json に出す。
"""

from __future__ import annotations

import json
import os
import platform
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import boto3
import botocore
import requests
from botocore.exceptions import ClientError

PORT = int(os.environ.get("EMULATOR_PORT", "9297"))
HOME = Path(os.environ.get("HOME", "/home/agent"))
EMU_DIR = HOME / ".aws" / "emulator" / str(PORT)
OUT = Path(os.environ.get("SPIKE_OUT", "/out"))


def rss_mb(pid: int) -> dict[str, float | None]:
    status = Path(f"/proc/{pid}/status")
    result: dict[str, float | None] = {"rss_mb": None, "peak_rss_mb": None}
    if not status.exists():
        return result
    for line in status.read_text().splitlines():
        if line.startswith("VmRSS:"):
            result["rss_mb"] = round(int(line.split()[1]) / 1024, 1)
        elif line.startswith("VmHWM:"):
            result["peak_rss_mb"] = round(int(line.split()[1]) / 1024, 1)
    return result


def cgroup_peak_mb() -> float | None:
    p = Path("/sys/fs/cgroup/memory.peak")
    if p.exists():
        try:
            return round(int(p.read_text().strip()) / 1024 / 1024, 1)
        except ValueError:
            return None
    return None


def find_ca_bundle() -> str | None:
    for pattern in ("*.pem", "*.crt"):
        for f in sorted(EMU_DIR.glob(pattern)):
            if "key" not in f.name.lower():
                return str(f)
    return None


def sdk_env() -> dict[str, str]:
    env = {
        "AWS_ENDPOINT_URL": f"https://127.0.0.1:{PORT}",
        "AWS_SHARED_CREDENTIALS_FILE": str(EMU_DIR / "emulator_credentials"),
        "AWS_CONFIG_FILE": str(EMU_DIR / "config"),
        "AWS_EC2_METADATA_DISABLED": "true",
        "AWS_DISABLE_HOST_PREFIX_INJECTION": "true",
        "AWS_REGION": "us-east-1",
        "AWS_DEFAULT_REGION": "us-east-1",
    }
    ca = find_ca_bundle()
    if ca:
        env["AWS_CA_BUNDLE"] = ca
    return env


def try_call(label: str, fn) -> dict[str, Any]:
    started = time.monotonic()
    try:
        value = fn()
        return {"call": label, "ok": True, "ms": round((time.monotonic() - started) * 1000), "value": value}
    except ClientError as exc:
        meta = exc.response.get("ResponseMetadata", {})
        err = exc.response.get("Error", {})
        return {
            "call": label,
            "ok": False,
            "http_status": meta.get("HTTPStatusCode"),
            "code": err.get("Code"),
            "message": (err.get("Message") or "")[:200],
        }
    except Exception as exc:  # noqa: BLE001 - スパイクなので、何が起きても記録する
        return {"call": label, "ok": False, "exception": f"{type(exc).__name__}: {str(exc)[:200]}"}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "arch": platform.machine(),
        "python": sys.version.split()[0],
        "boto3": boto3.__version__,
        "botocore": botocore.__version__,
        "user": os.getuid(),
    }
    summary["emulator_version"] = subprocess.run(
        ["aws-emulator", "-v"], capture_output=True, text=True, check=False
    ).stdout.strip().splitlines()

    log_path = OUT / "emulator.log"
    log = log_path.open("w")
    started = time.monotonic()
    proc = subprocess.Popen(
        ["aws-emulator", "-p", str(PORT), "--telemetry", "off"],
        stdout=log,
        stderr=subprocess.STDOUT,
        env={**os.environ, "EMULATOR_TELEMETRY": "off"},
    )

    healthy = False
    health_error = None
    for _ in range(600):
        if proc.poll() is not None:
            health_error = f"emulator exited early with {proc.returncode}"
            break
        try:
            r = requests.get(f"https://127.0.0.1:{PORT}/__admin/health", verify=False, timeout=1)
            if r.status_code == 200:
                healthy = True
                break
        except requests.RequestException as exc:
            health_error = type(exc).__name__
        time.sleep(0.1)
    summary["A_startup"] = {
        "healthy": healthy,
        "seconds_to_healthy": round(time.monotonic() - started, 2),
        "last_error": None if healthy else health_error,
        "files_in_emulator_dir": sorted(p.name for p in EMU_DIR.glob("*")) if EMU_DIR.exists() else [],
    }
    summary["D_memory_idle"] = rss_mb(proc.pid)

    calls: list[dict[str, Any]] = []
    if healthy:
        # 本物の AWS の認証情報が環境にあると、エミュレーターの認証情報より優先されて署名が合わない。
        # サンドボックスに本物の認証情報を持ち込まないためにも、必ず消す
        removed = [k for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE") if os.environ.pop(k, None) is not None]
        summary["removed_env"] = removed
        os.environ.update(sdk_env())
        summary["sdk_env_keys"] = sorted(sdk_env().keys())
        session = boto3.session.Session()
        s3 = session.client("s3")
        ddb = session.client("dynamodb")
        sqs = session.client("sqs")

        calls.append(try_call("sts.get_caller_identity", lambda: session.client("sts").get_caller_identity()["Arn"]))
        calls.append(try_call("s3.create_bucket", lambda: s3.create_bucket(Bucket="baton-spike")["ResponseMetadata"]["HTTPStatusCode"]))
        calls.append(try_call("s3.put_object", lambda: s3.put_object(Bucket="baton-spike", Key="hello.txt", Body=b"baton")["ETag"]))
        calls.append(try_call("s3.get_object", lambda: s3.get_object(Bucket="baton-spike", Key="hello.txt")["Body"].read().decode()))
        calls.append(
            try_call(
                "dynamodb.create_table",
                lambda: ddb.create_table(
                    TableName="baton-spike",
                    KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
                    AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
                    BillingMode="PAY_PER_REQUEST",
                )["TableDescription"]["TableStatus"],
            )
        )
        # 本物の AWS と同じく、作った直後のテーブルは CREATING。使う前に ACTIVE を待つ
        calls.append(try_call("dynamodb.wait_table_exists", lambda: ddb.get_waiter("table_exists").wait(TableName="baton-spike", WaiterConfig={"Delay": 1, "MaxAttempts": 30}) or "ACTIVE"))
        calls.append(try_call("dynamodb.put_item", lambda: ddb.put_item(TableName="baton-spike", Item={"id": {"S": "1"}, "msg": {"S": "baton"}})["ResponseMetadata"]["HTTPStatusCode"]))
        calls.append(try_call("dynamodb.get_item", lambda: ddb.get_item(TableName="baton-spike", Key={"id": {"S": "1"}})["Item"]["msg"]["S"]))
        calls.append(try_call("sqs.create_queue", lambda: sqs.create_queue(QueueName="baton-spike")["QueueUrl"]))

        # 未実装の操作の返り方を見る。どれが未実装かは版で変わるので、珍しめの操作をいくつか試す
        probes = [
            ("groundstation.list_satellites", lambda: session.client("groundstation").list_satellites()),
            ("braket.search_devices", lambda: session.client("braket").search_devices(filters=[])),
            # 1.0.385 で 501 を返すと分かっている操作（版が上がると実装されて 200 になりうる）
            ("appflow.list_connector_entities", lambda: session.client("appflow").list_connector_entities()),
            ("s3.select_object_content", lambda: s3.select_object_content(
                Bucket="baton-spike", Key="hello.txt", Expression="select * from s3object",
                ExpressionType="SQL", InputSerialization={"CSV": {}}, OutputSerialization={"CSV": {}},
            )),
        ]
        summary["C_unimplemented_probes"] = [try_call(label, fn) for label, fn in probes]
        summary["D_memory_after_calls"] = rss_mb(proc.pid)
    summary["B_calls"] = calls

    proc.send_signal(signal.SIGTERM)
    try:
        code = proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        code = "killed after 15s"
    log.close()
    summary["E_shutdown"] = {
        "exit_code": code,
        "emulator_dir_removed": not any(EMU_DIR.glob("*")) if EMU_DIR.exists() else True,
    }
    summary["container_memory_peak_mb"] = cgroup_peak_mb()
    summary["emulator_log_tail"] = log_path.read_text(errors="replace").splitlines()[-8:]

    b_ok = healthy and all(c.get("ok") for c in calls)
    summary["checks"] = {
        "A_starts_and_healthy": healthy,
        "B_basic_calls_ok": b_ok,
        "C_saw_501": any(p.get("http_status") == 501 for p in summary.get("C_unimplemented_probes", [])),
        "E_clean_shutdown": code == 0,
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2, default=str)
    (OUT / "result.json").write_text(text)
    print(text)
    return 0 if healthy and b_ok else 1


if __name__ == "__main__":
    import urllib3

    urllib3.disable_warnings()
    sys.exit(main())
