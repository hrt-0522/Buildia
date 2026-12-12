"""クラウドのセッションで動く役に渡す指示書と、受け取る結果（M19、基本設計書 9.5、ADR 0060）。

ランナーは指示書（task.json）を枝 ac/task-<実行の ID> に置き、予定タスクを起こす。セッションは変更と
結果（result.json）を枝 claude/<実行の ID> に push する。合否は結果ではなく、ランナーの検査と CI で決める。
"""

import re
from typing import Any, Literal, Self

from pydantic import Field

from application_creator.core.models import AgentResult, Model, RunSpec, Usage

TASK_FILE = ".ac-task/task.json"
RESULT_FILE: Literal[".ac-task/result.json"] = ".ac-task/result.json"
TASK_PREFIX = "ac/task-"
RESULT_PREFIX = "claude/"
SCHEMA_VERSION: Literal[1] = 1

# git の枝の名前に使えて、パスの区切りや特別な並びを含まないもの
_SAFE_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


def _checked(run_id: str) -> str:
    if not _SAFE_ID.fullmatch(run_id) or ".." in run_id or run_id.endswith((".lock", ".")):
        raise ValueError(f"枝の名前にできない実行の ID：{run_id!r}")
    return run_id


def task_branch(run_id: str) -> str:
    """指示書を置く枝。書けるのはランナー（GitHub App）だけ（基本設計書 10.3）。"""
    return TASK_PREFIX + _checked(run_id)


def result_branch(run_id: str) -> str:
    """セッションが変更と結果を push する枝。"""
    return RESULT_PREFIX + _checked(run_id)


class CloudResult(Model):
    """セッションが結果の枝の .ac-task/result.json に書くもの。合否ではない。"""

    run_id: str
    status: Literal["completed", "error", "rate_limited"]
    summary: str = ""
    structured: Any = Field(default=None, description="構造化した出力（指示書に output_schema があるとき、その形）")
    resets_at: float | None = Field(default=None, description="利用枠が戻る時刻（UNIX 秒）。分からなければ None")
    usage: Usage | None = None
    model: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    notes: str = Field(default="", description="役が残すメモ（つまずいたこと）。合否には使わない")

    def to_agent_result(self) -> AgentResult:
        """Docker の道と同じ形にする。ランナーの合否の決め方を 1 つに保つため。"""
        return AgentResult(
            run_id=self.run_id,
            status=self.status,
            summary=self.summary,
            resets_at=self.resets_at,
            usage=self.usage,
            structured=self.structured,
        )


class CloudTask(Model):
    """ランナーが指示書の枝の .ac-task/task.json に置くもの。セッションはこれだけを指示として読む。"""

    schema_version: Literal[1] = SCHEMA_VERSION
    run_id: str
    task_id: str
    role: str
    node: str = ""
    attempt: int = Field(default=1, ge=1)
    prompt: str
    writable: list[str] = Field(description="書いてよい場所。作業ツリーからの相対パスの glob（* はフォルダもまたぐ）")
    protected: list[str] = Field(default_factory=list, description="書いてはいけないフォルダ")
    model: str | None = None
    max_turns: int = Field(default=30, ge=1)
    output_schema: dict[str, Any] | None = None
    aws: bool = False
    traceparent: str | None = Field(default=None, max_length=64)
    base_commit: str = Field(pattern=r"^[0-9a-f]{40}$", description="作業を始めるコミット（結果の差分の基準）")
    result_branch: str
    result_file: Literal[".ac-task/result.json"] = RESULT_FILE
    result_schema: dict[str, Any] = Field(description="result.json の JSON Schema")
    time_limit_min: int = Field(default=60, ge=1, le=120)

    @classmethod
    def from_run_spec(cls, spec: RunSpec, base_commit: str, time_limit_min: int = 60) -> Self:
        if spec.fake_script is not None:
            raise ValueError("作り物の役はクラウドに送らない（手元の DockerExecutor で動かす）")
        return cls(
            run_id=spec.run_id,
            task_id=spec.task_id,
            role=spec.role.name,
            node=spec.node,
            attempt=spec.attempt,
            prompt=spec.prompt,
            writable=spec.role.writable,
            protected=spec.role.protected,
            model=spec.role.model,
            max_turns=spec.role.max_turns,
            output_schema=spec.role.output_schema,
            aws=spec.aws,
            traceparent=spec.traceparent,
            base_commit=base_commit,
            result_branch=result_branch(spec.run_id),
            result_schema=CloudResult.model_json_schema(),
            time_limit_min=time_limit_min,
        )
