"""Mac の受け口の見張り（launchd で常駐する）。

人に Mac でコマンドを打ってもらう代わりに、Buildia の写しの runs/jobs/ に置かれた依頼（JSON）を動かす。
動かせるのは決まった種類だけ（何でも動かせる形にはしない）。引数はシェルを通さない。
- try：tools/try_*.py を `uv run python` で動かす（Colima・キーチェーン・本物の役を使う確かめ）
- update：Buildia を main の最新にする（git pull --ff-only と uv sync）。終わったら見張りを起こし直す

動いている依頼は、runs/jobs/stop/<依頼の ID> を置くと止められる（試しが回り続けて利用枠を使い続けないように）。

依頼 1 つずつ、順に動かす。結果は runs/<依頼の ID>.log（出力）と runs/jobs/done/<依頼の ID>.json（終わり方）に残す。
見張りが生きていることは runs/jobs/status.json に書く。

手が空いているときは、作り直せるキャッシュを定期的に片付ける（housekeeping.py）。依頼があればそちらが先。
"""

import json
import os
import re
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from buildia.jobs.housekeeping import Housekeeper

JOB_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
TRY_SCRIPT = r"^try_[a-z0-9_]+\.py$"
RECORDS = {"status.json", "housekeeping.json"}  # runs/jobs/ にある見張り自身の記録。依頼ではない


class TryJob(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["try"]
    script: str = Field(pattern=TRY_SCRIPT)
    args: list[str] = Field(default_factory=list)


class UpdateJob(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["update"]


class Job(BaseModel):
    job: TryJob | UpdateJob = Field(discriminator="kind")


def parse_job(data: object) -> TryJob | UpdateJob:
    try:
        return Job.model_validate({"job": data}).job
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'][1:])) or 'kind'}：{e['msg']}" for e in exc.errors())
        raise ValueError(problems) from exc


class Watcher:
    def __init__(
        self,
        root: Path,
        uv: str = "uv",
        restart: Callable[[], None] | None = None,
        env: dict[str, str] | None = None,
        housekeeper: Housekeeper | None = None,
    ) -> None:
        self.root = root
        self.jobs = root / "runs" / "jobs"
        self.uv = uv
        self.restart = restart or (lambda: os._exit(0))  # launchd（KeepAlive）が新しいコードで起こし直す
        self.env = os.environ | (env or {})
        self.heartbeat_s = 10.0  # 依頼を動かしている間も、この間隔で生きている印を書く
        self.housekeeper = housekeeper

    def _status(self, running: str | None) -> None:
        self.jobs.mkdir(parents=True, exist_ok=True)
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True, text=True, check=False)
        status = {"at": time.time(), "pid": os.getpid(), "running": running, "commit": head.stdout.strip() or None}
        # 書きかけを読まれないように、別の名前に書いてから置き換える（試しが status.json を読むことがある）
        tmp = self.jobs / "status.json.tmp"
        tmp.write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.jobs / "status.json")

    def _finish(self, job_id: str, result: dict[str, object]) -> None:
        out = self.jobs / "done"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{job_id}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    def _stop_requested(self, job_id: str) -> bool:
        stop = self.jobs / "stop" / job_id
        if not stop.exists():
            return False
        stop.unlink()
        return True

    def _run(self, job_id: str, commands: list[list[str]], log: Path) -> int | None:
        """動かした終了コード。止める印で止めたら None。"""
        code = 0
        with log.open("ab") as out:
            for command in commands:
                process = subprocess.Popen(command, cwd=self.root, env=self.env, stdout=out, stderr=out)
                while True:
                    try:
                        code = process.wait(timeout=self.heartbeat_s)
                        break
                    except subprocess.TimeoutExpired:
                        self._status(job_id)  # 長い依頼の間も、生きている印を書く
                        if self._stop_requested(job_id):
                            process.terminate()
                            try:
                                process.wait(timeout=30)
                            except subprocess.TimeoutExpired:
                                process.kill()
                                process.wait()
                            out.write("\n== 止める印があったので止めた\n".encode())
                            return None
                if code != 0:
                    break
        return code

    def run_once(self) -> str | None:
        """依頼を 1 つ動かす。動かした依頼の ID を返す（無ければ None）。"""
        self._status(None)
        pending = sorted(self.jobs.glob("*.json"), key=lambda p: p.stat().st_mtime) if self.jobs.is_dir() else []
        pending = [p for p in pending if p.name not in RECORDS]
        if not pending:
            return None
        path = pending[0]
        job_id = path.stem
        started = time.time()
        running = self.jobs / "running"
        running.mkdir(exist_ok=True)
        taken = running / path.name
        path.replace(taken)
        try:
            if not JOB_ID.match(job_id):
                raise ValueError(f"依頼の ID（ファイルの名前）に使えない文字がある：{job_id}")
            job = parse_job(json.loads(taken.read_text(encoding="utf-8")))
            if isinstance(job, TryJob) and not (self.root / "tools" / job.script).is_file():
                raise ValueError(f"tools/{job.script} が無い")
        except ValueError as exc:  # JSON の誤りも ValueError
            taken.unlink()
            self._finish(job_id, {"status": "rejected", "reason": str(exc), "started": started})
            return job_id
        self._status(job_id)
        log = self.root / "runs" / f"{job_id}.log"
        if isinstance(job, TryJob):
            code = self._run(job_id, [[self.uv, "run", "python", f"tools/{job.script}", *job.args]], log)
        else:
            code = self._run(job_id, [["git", "pull", "--ff-only", "origin", "main"], [self.uv, "sync"]], log)
        taken.unlink()
        self._finish(
            job_id,
            {
                "status": "finished" if code is not None else "stopped",
                "exit_code": code,
                "started": started,
                "ended": time.time(),
                "log": f"runs/{log.name}",
            },
        )
        self._status(None)
        if isinstance(job, UpdateJob) and code == 0:
            self.restart()
        return job_id

    def step(self) -> str | None:
        """依頼を 1 つ動かす。無ければ、時が来ていれば片付ける（"housekeeping"）。どちらも無ければ None。"""
        job_id = self.run_once()
        if job_id is not None:
            return job_id
        if self.housekeeper is not None and self.housekeeper.due():
            self._status("housekeeping")
            self.housekeeper.run()
            self._status(None)
            return "housekeeping"
        return None

    def watch(self, interval_s: float = 2.0) -> None:
        while True:
            if self.step() is None:
                time.sleep(interval_s)
