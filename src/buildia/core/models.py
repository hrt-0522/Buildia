"""エージェントの実行 1 回を表すデータ。ランナーとコンテナの中の起動プログラムの間で JSON にして受け渡す。"""

from typing import Any, Literal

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
    output_schema: dict[str, Any] | None = Field(
        default=None, description="構造化した出力の JSON Schema（レビュー役・オーケストレーター）"
    )


class FakeAction(Model):
    """作り物の役が行う 1 つの操作。

    write・bash はふつうの操作。rate_limit は利用枠の上限の返事を、sleep は時間のかかる作業を真似る。
    until_attempt・from_attempt があれば、その回（このノードの何回目の実行か）の範囲でだけ行う
    （再開・利用枠の待ち・直しのあとに、違う振る舞いをさせるため）。
    """

    kind: Literal["write", "bash", "rate_limit", "sleep", "output"]
    path: str | None = None
    content: str = ""
    command: str | None = None
    seconds: float = 0
    resets_in_s: float | None = None
    until_attempt: int | None = None
    from_attempt: int | None = None


class RunSpec(Model):
    """ランナーがコンテナに渡す、実行 1 回の指示（/buildia/input/run.json）。"""

    run_id: str
    task_id: str
    role: RoleSpec
    prompt: str
    node: str = ""
    attempt: int = 1
    aws: bool = Field(default=False, description="AWS を使うタスク。コンテナの中で AWS Emulator を起動する")
    fake_script: list[FakeAction] | None = Field(default=None, description="あれば Claude を呼ばずにこれを行う")
    traceparent: str | None = Field(
        default=None,
        max_length=64,
        description="観測の文脈（W3C Trace Context）。この実行のスパン。役（Claude Code）のトレースがその子になる",
    )


class ActionOutcome(Model):
    ok: bool
    output: str = ""
    error: str | None = None


class Usage(Model):
    """1 回の実行で使ったトークンと、API の定価に直した額（プランでは実際の支払いはない）。"""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    cost_usd: float = 0.0


class AgentResult(Model):
    """コンテナの中の起動プログラムが残す結果（/buildia/output/result.json）。合否ではない。"""

    run_id: str
    status: Literal["completed", "error", "rate_limited"]
    summary: str = ""
    outcomes: list[ActionOutcome] = Field(default_factory=list)
    resets_at: float | None = Field(default=None, description="利用枠が戻る時刻（UNIX 秒）。分からなければ None")
    usage: Usage | None = None
    memory_peak_mb: float | None = Field(default=None, description="コンテナ（cgroup）のメモリの最大")
    structured: Any = Field(default=None, description="構造化した出力（役に output_schema があるとき）")


Verdict = Literal["passed", "out_of_scope", "agent_error", "container_error", "rate_limited"]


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
    resets_at: float | None = None
    usage: Usage | None = None
    memory_peak_mb: float | None = None
    structured: Any = None
    executor: Literal["docker", "cloud"] | None = Field(
        default=None, description="どこで動いたか（クラウドの道だけが書く）"
    )
    session_url: str | None = Field(default=None, description="クラウドのセッションの URL（claude.ai）")
