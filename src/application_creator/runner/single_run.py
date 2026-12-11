"""エージェントの実行 1 回：1 つの役の 1 つのタスクを、1 つのコンテナで動かし、合否を決める。

書いてよい場所は 3 重に守る（基本設計書 6 節）。
  1. OS の側：守るフォルダと .git を、作業ツリーの上に読み取り専用で重ねてマウントする
  2. 道具の側：コンテナの中の起動プログラム（application_creator.agent.claude）が行う
  3. 差分の側：終わったあと、変わったファイルが書いてよい場所に入っているかを確かめる。外があれば変更を捨てる
"""

import json
import tempfile
import time
from pathlib import Path
from typing import Protocol

from application_creator.adapters import git
from application_creator.adapters.containers import ContainerOutcome, ContainerSpec, DockerContainers, Mount
from application_creator.core import egress, layout
from application_creator.core.env import container_env, forbidden_keys
from application_creator.core.models import AgentResult, RunRecord, RunSpec, Verdict
from application_creator.core.scope import ALWAYS_PROTECTED, out_of_scope

DEFAULT_TIMEOUT_S = 30 * 60


class Containers(Protocol):
    def run(self, spec: ContainerSpec, timeout_s: float) -> ContainerOutcome: ...


def _mounts(spec: RunSpec, worktree: Path, input_dir: Path, run_dir: Path) -> list[Mount]:
    mounts = [Mount(worktree, layout.WORK, read_only=False)]
    for rel in (*ALWAYS_PROTECTED, *spec.role.protected):
        source = worktree / rel
        if not source.exists():
            # 無いフォルダは作ってから読み取り専用で重ねる（エージェントに作らせない）
            source.mkdir(parents=True)
        mounts.append(Mount(source, f"{layout.WORK}/{rel}", read_only=True))
    mounts.append(Mount(input_dir, layout.INPUT, read_only=True))
    mounts.append(Mount(run_dir, layout.OUTPUT, read_only=False))
    return mounts


def _read_result(run_dir: Path) -> AgentResult | None:
    path = run_dir / layout.RESULT_FILE
    if not path.exists():
        return None
    try:
        return AgentResult.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def _verdict(outcome: ContainerOutcome, result: AgentResult | None, bad: list[str]) -> Verdict:
    if outcome.timed_out or result is None:
        return "container_error"
    if result.status == "rate_limited":
        return "rate_limited"
    if bad:
        return "out_of_scope"
    if result.status != "completed":
        return "agent_error"
    return "passed"


def finalize(spec: RunSpec, worktree: Path, run_dir: Path, outcome: ContainerOutcome, started: float) -> RunRecord:
    """エージェントが終わったあとの、決まった手順：記録を残し、差分を検査し、合否を決める。合格でなければ変更を捨てる。"""
    (run_dir / "run.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")
    (run_dir / "container.log").write_text(outcome.logs, encoding="utf-8")
    result = _read_result(run_dir)
    changed = git.changed_files(worktree)
    bad = out_of_scope(changed, spec.role.writable, spec.role.protected)
    verdict = _verdict(outcome, result, bad)
    if verdict != "passed":
        # 実行は途中から再開しない。変更を捨てて、やり直すときは最初から（基本設計書 8.3 節）
        git.discard_changes(worktree)

    record = RunRecord(
        run_id=spec.run_id,
        task_id=spec.task_id,
        role=spec.role.name,
        verdict=verdict,
        exit_code=outcome.exit_code,
        changed_files=changed,
        out_of_scope=bad,
        outcomes=result.outcomes if result else [],
        summary=result.summary if result else "",
        duration_s=round(time.monotonic() - started, 2),
        resets_at=result.resets_at if result else None,
        usage=result.usage if result else None,
        memory_peak_mb=result.memory_peak_mb if result else None,
        structured=result.structured if result else None,
    )
    (run_dir / "record.json").write_text(
        json.dumps(record.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return record


def run_check(
    run_id: str, command: str, worktree: Path, run_dir: Path, *, image: str, aws: bool = False, writable: bool = False
) -> tuple[int, str]:
    """作業ツリーをマウントしてコマンドを動かす。ネットワークは使わない。

    ふつうは読み取り専用（テストのゲート）。writable なら書ける（書式を整えるコマンド。役ではなくランナーが動かす）。

    aws なら、AWS Emulator を起動してから動かす。
    """
    shell = ["bash", "-c", command]
    run_dir.mkdir(parents=True, exist_ok=True)
    outcome = DockerContainers().run(
        ContainerSpec(
            image=image,
            mounts=[Mount(worktree, layout.WORK, read_only=not writable)],
            env=container_env(run_id, None),
            network=False,
            labels={"application_creator.run_id": run_id},
            entrypoint=["python", "-m", "application_creator.agent.emulator", *shell] if aws else shell,
        ),
        DEFAULT_TIMEOUT_S,
    )
    (run_dir / "check.log").write_text(outcome.logs, encoding="utf-8")
    code = -1 if outcome.timed_out or outcome.exit_code is None else outcome.exit_code
    return code, outcome.logs


def run_once(  # noqa: PLR0913 - 差し替えられる部品と観測の設定を受け取るため
    spec: RunSpec,
    worktree: Path,
    run_dir: Path,
    *,
    image: str,
    claude_token: str | None = None,
    containers: Containers | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    telemetry_env: dict[str, str] | None = None,
    egress_network: str | None = None,
) -> RunRecord:
    """役を 1 回動かす。

    本物の役は、外へ直接出られないネットワーク（egress_network）にだけ入れ、外へはプロキシを通す（#145）。
    Web を読む道具を持つ役（調査役）だけ、プロキシの Web の口を使う。egress_network が無ければ本物の役は動かさない。
    """
    started = time.monotonic()
    run_dir.mkdir(parents=True, exist_ok=True)
    run_dir.chmod(0o777)  # コンテナのふつうのユーザーが結果を書けるように

    env = container_env(spec.run_id, claude_token)
    real = spec.fake_script is None  # 作り物の役はネットワークを使わないので、観測の設定も渡さない
    if real and egress_network is None:
        raise RuntimeError("本物の役は、通信を絞るネットワークの中でだけ動かす（egress_network が無い）")
    if real:
        env |= egress.proxy_env(web=egress.needs_web(spec.role.tools))
    if real and telemetry_env:
        env |= telemetry_env
    if leaked := forbidden_keys(env):
        raise RuntimeError(f"コンテナに渡してはいけない環境変数がある：{leaked}")

    # 入力は実行の記録の隣に置く。Colima がコンテナに見せるのはホームの下だけで、macOS の一時フォルダは見えないため
    with tempfile.TemporaryDirectory(prefix=f".{spec.run_id}-input-", dir=run_dir.parent) as tmp:
        input_dir = Path(tmp)
        (input_dir / layout.RUN_FILE).write_text(spec.model_dump_json(), encoding="utf-8")
        input_dir.chmod(0o755)
        outcome = (containers or DockerContainers()).run(
            ContainerSpec(
                image=image,
                mounts=_mounts(spec, worktree, input_dir, run_dir),
                env=env,
                network=real,  # 作り物の役はネットワークを使わない
                network_name=egress_network if real else None,
                labels={"application_creator.run_id": spec.run_id, "application_creator.task_id": spec.task_id},
            ),
            timeout_s,
        )
    return finalize(spec, worktree, run_dir, outcome, started)
