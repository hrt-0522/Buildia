"""エージェントの実行 1 回を表すデータ。ランナーとコンテナの中の起動プログラムの間で JSON にして受け渡す。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RoleSpec(Model):
    """役 1 つ。基本設計書 6 節の表の 1 行にあたる。"""

    name: str
    writable: list[str] = Field(description="書いてよい場所。作業ツリーからの相対パスの glob（* はフォルダもまたぐ）")
    protected: list[str] = Field(
        default_factory=list, description="読み取り専用で重ねてマウントするフォルダ（作業ツリーからの相対パス）"
    )
    tools: list[str] = Field(default_factory=list, description="使える道具（Agent SDK の tools）")
    model: str | None = Field(default=None, description="版を固定したモデルの名前。作り物の役では使わない")
    max_turns: int = 30


class FakeAction(Model):
    """作り物の役が行う 1 つの操作。"""

    kind: Literal["write", "bash"]
    path: str | None = None
    content: str = ""
    command: str | None = None


class RunSpec(Model):
    """ランナーがコンテナに渡す、実行 1 回の指示（/baton/input/run.json）。"""

    run_id: str
    task_id: str
    role: RoleSpec
    prompt: str
    fake_script: list[FakeAction] | None = Field(default=None, description="あれば Claude を呼ばずにこれを行う")


class ActionOutcome(Model):
    ok: bool
    output: str = ""
    error: str | None = None


class AgentResult(Model):
    """コンテナの中の起動プログラムが残す結果（/baton/output/result.json）。合否ではない。"""

    run_id: str
    status: Literal["completed", "error"]
    summary: str = ""
    outcomes: list[ActionOutcome] = Field(default_factory=list)


Verdict = Literal["passed", "out_of_scope", "agent_error", "container_error"]


class RunRecord(Model):
    """ランナーが決める実行 1 回の結果（runs/<run_id>/record.json）。合否はここで、プログラムが決める。"""

    run_id: str
    task_id: str
    role: str
    verdict: Verdict
    exit_code: int | None
    changed_files: list[str]
    out_of_scope: list[str]
    outcomes: list[ActionOutcome]
    summary: str = ""
    duration_s: float
