"""API（/api/v1）の型：送る中身と答え（docs/api.md の決まり）。

答えの型はここに集める。OpenAPI（api/openapi.json）と、画面の TypeScript の型（ui/src/lib/schema.ts）は、
ここから作る。送る中身は知らない項目を断る（extra="forbid"）。
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from buildia.core.products import GITHUB_REPO, PRODUCT_NAME
from buildia.core.trace import Span

ErrorCode = Literal[
    "validation_failed", "unauthorized", "forbidden", "not_found", "method_not_allowed", "conflict", "internal"
]


class Body(BaseModel):
    """送る中身の土台：知らない項目を断る。"""

    model_config = ConfigDict(extra="forbid")


class Out(BaseModel):
    """答えの土台。既定の値のある項目も、答えには必ず入る（型でもそう書く）。"""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class Problem(Out):
    """失敗の形（RFC 9457 の Problem Details に code を足したもの）。入口は code で分け、detail を人に見せる。"""

    type: str = Field(default="about:blank", description="失敗の種類の URI。今は about:blank だけ")
    title: str = Field(description="HTTP の状態の短い名前")
    status: int = Field(ge=400, le=599)
    detail: str = Field(description="人に見せる説明")
    instance: str | None = Field(default=None, description="失敗した道")
    code: ErrorCode


# 一覧の区切り


class Page[T](Out):
    """一覧の答え。次が無ければ next_cursor は null。"""

    items: list[T]
    next_cursor: str | None = Field(description="次のページを読むときに cursor に渡す。無ければ null")


# アプリ（プロダクト）と fleet


class Health(Out):
    ok: bool
    instance: str = Field(description="置き場所の印（パスの SHA-256 の頭 16 文字）。ほかのものと取り違えない")


class Paused(Out):
    reason: str
    at: float


class Product(Out):
    """登録したアプリ 1 つと、そのタスクの数。"""

    name: str
    title: str
    repo_url: str | None = Field(description="GitHub のリポジトリの URL")
    created_at: float
    adopted: bool
    tasks: int
    done: int
    running: int
    waiting: int
    paused: Paused | None


class Creating(Out):
    """作っている途中のアプリ（ランナーがまだ受け取っていない依頼）。"""

    name: str
    title: str
    adopt: str | None


class DeliveredApp(Out):
    """配達したアプリ 1 つ（M23）。"""

    name: str = Field(description="URL の名前。main は製品名、PR の試しは <製品>-pr<番号>")
    product: str
    pr: int | None = Field(description="PR ごとの試しなら PR の番号")
    url: str
    token: str = Field(description="このアプリの鍵（Bearer、またはブラウザの Basic 認証の合言葉。利用者は user）")
    public: bool = Field(description="鍵なしで開けるか")
    mcp_command: str | None = Field(description="MCP サーバーなら、Claude Code からつなぐ 1 行")


class Delivery(Out):
    """手元の配達先（M23、基本設計書 11.10）：入口のページと、配達したアプリ。"""

    portal_url: str | None = Field(description="入口のページ。まだ何も配達していなければ None")
    user: str = Field(description="ブラウザの Basic 認証の利用者の名前")
    token: str | None = Field(description="入口のページの鍵。どの鍵つきのアプリにも効く（合鍵）")
    apps: list[DeliveredApp]


class Fleet(Out):
    """fleet（ランナーをまとめて動かすもの）の様子。"""

    alive: bool
    heartbeat: float | None
    creating: list[Creating]


class NewProduct(Body):
    name: str = Field(pattern=PRODUCT_NAME, description="リポジトリの名前（小文字・数字・ハイフン、2〜40 文字）")
    title: str = Field(min_length=1, max_length=80, description="人が読む題")


class Adoption(Body):
    repo: str = Field(pattern=GITHUB_REPO, max_length=140, description="取り込むリポジトリ（owner/名前）")
    title: str = Field(default="", max_length=80)


class Accepted(Out):
    """受け付けた（ランナーが後で拾う）。"""

    name: str


class PauseState(Out):
    paused: bool


class ProductSettings(Out):
    """アプリの設定のうち、人が変えてよいもの（product.json。基本設計書 11.3・11.5 節）。"""

    title: str = Field(description="人が読む題")
    dependabot: bool = Field(description="Dependabot の PR を扱うか（取り込んだものは既定で false）")
    daily_limit: int = Field(description="24 時間に自動で始める改善項目と Dependabot のマージの数")


class ProductSettingsChange(Body):
    """変える項目だけを送る。送らなかった項目は今のまま。"""

    title: str | None = Field(default=None, min_length=1, max_length=80, description="人が読む題")
    dependabot: bool | None = Field(default=None, description="Dependabot の PR を扱うか")
    daily_limit: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description="24 時間に自動で始める改善項目と Dependabot のマージの数（0 で始めない）",
    )


# プロダクトの中：状態


class OverviewTask(Out):
    task_id: str
    status: str
    next_node: int
    nodes: list[str]
    deps: list[str]
    blocked: bool


class Run(Out):
    run_id: str
    task_id: str
    node_index: int
    node_name: str
    role: str
    attempt: int
    status: str = Field(description="running・finished・interrupted")
    verdict: str | None
    started_at: float
    ended_at: float | None
    resets_at: float | None
    duration_s: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_creation_input_tokens: int | None = None
    cache_read_input_tokens: int | None = None
    cost_usd: float | None = None
    memory_peak_mb: float | None = None


class RunnerState(Out):
    alive: bool
    heartbeat: float | None
    pid: int | None


class Overview(Out):
    tasks: list[OverviewTask]
    running: list[Run]
    blocked_until: float | None
    blocked_reason: str | None
    max_parallel: int
    runner: RunnerState


class RunDetail(Out):
    run: Run
    record: dict[str, Any] | None = Field(description="役が残した記録（record.json）。形は役ごとに違う")
    messages: list[dict[str, Any]] = Field(description="役との会話（messages.jsonl の行）")
    container_log: str


class Trace(Out):
    trace_id: str
    name: str
    spans: list[Span]


class RoleMetrics(Out):
    role: str
    runs: int
    passed: int
    first_runs: int
    first_passed: int
    duration_s: float
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int
    cache_read_input_tokens: int
    cost_usd: float
    max_memory_peak_mb: float | None


class TaskMetrics(Out):
    task_id: str
    runs: int
    max_attempt: int
    duration_s: float
    cost_usd: float
    tokens: int


# プロダクトの中：仕事


class ProductDetail(Product):
    """アプリ 1 つ。repo_url は登録したもの、無ければリポジトリの origin から出す。"""


class TaskItem(Out):
    task_id: str
    title: str
    status: str
    node: str | None
    deps: list[str]
    stack_on: str | None
    blocked: bool
    branch: str
    pr_number: int | None
    issue_number: int | None
    head_sha: str | None
    attempt: int
    rounds: int
    reason: str


class Waiting(Out):
    task_id: str
    title: str
    node: str | None
    reason: str
    detail: str
    notes: list[str]
    pr_number: int | None
    issue_number: int | None
    last_run_id: str | None


class FixedBy(Out):
    run_id: str
    summary: str


class Failure(Out):
    task_id: str
    fingerprint: str
    kind: str
    node: str
    count: int
    first_at: float
    last_at: float
    detail: str
    fixed_by: FixedBy | None


class Phase(Out):
    name: str
    kind: str
    state: Literal["done", "current", "todo"]


class TaskCount(Out):
    total: int
    done: int


class FeatureLink(Out):
    """機能の設計物のページ。"""

    name: str
    label: str
    available: bool


class Feature(Out):
    feature_id: str
    title: str
    status: str
    phases: list[Phase]
    tasks: TaskCount
    pages: list[FeatureLink]


class Improvement(Out):
    issue: int
    title: str
    verdict: str = Field(description="new・duplicate・repeat・emulator_unsupported・error")
    kind: str
    fingerprint: str
    task_id: str | None
    related: int | None
    at: float
    task_status: str | None


# 要求定義の対話


class InterviewSummary(Out):
    interview_id: str
    title: str
    status: str
    ready: bool
    feature_id: str | None


class Message(Out):
    speaker: str = Field(description="human・listener・researcher")
    text: str
    at: float


class InterviewDetail(InterviewSummary):
    messages: list[Message]
    pending: list[str]
    starting: bool
    draft: str | None


class NewInterview(Body):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=20_000)


class InterviewCreated(Out):
    interview_id: str


class Said(Body):
    text: str = Field(min_length=1, max_length=20_000)


class Start(Body):
    title: str = Field(default="", max_length=200)


class Login(Body):
    key: str = Field(min_length=1, max_length=200, description="入口の鍵（ログインの URL の # の後ろ）")


class Session(Out):
    """今の鍵。鍵そのものは返さない。"""

    name: str
    entry: Literal["screen", "cli", "mcp"]
    scopes: list[Literal["read", "operate", "admin"]]


class Ok(Out):
    ok: bool


class ApiKey(Out):
    """入口の鍵 1 つ。鍵そのものとハッシュは返さない。"""

    key_id: str
    name: str
    entry: Literal["screen", "cli", "mcp"]
    scopes: list[Literal["read", "operate", "admin"]]
    created_at: float
    last_used_at: float | None = Field(description="最後に使った時刻（1 分ごとに書き直す）")
    revoked_at: float | None = Field(description="取り消した時刻。有効なら null")


class ApiKeyPage(Page[ApiKey]):
    pass


class NewApiKey(Body):
    name: str = Field(min_length=1, max_length=80, description="鍵の名前（入口の名前。人の名前やメールは書かない）")
    entry: Literal["screen", "cli", "mcp"] = Field(description="使う入口")
    scopes: list[Literal["read", "operate", "admin"]] = Field(min_length=1, max_length=3, description="範囲")


class ApiKeyCreated(Out):
    """作った鍵。secret は、この答えでしか見られない。"""

    key: ApiKey
    secret: str = Field(description="鍵そのもの。Bearer で送る。サーバーはハッシュしか持たない")


class LogChunk(Out):
    text: str
    offset: int


# 品質と費用・評価


class SloAlert(Out):
    key: str
    window_s: float
    consumed: float | None = Field(description="その窓で使った 28 日分の予算の割合。予算が 0 なら null（無限）")
    threshold: float


class SloObjective(Out):
    key: str
    title: str
    target: float
    good: int
    total: int
    ratio: float | None
    met: bool | None
    budget_left: float | None
    alerts: list[SloAlert]


class SloReport(Out):
    at: float
    objectives: list[SloObjective]


class GateCount(Out):
    gate: str
    label: str
    count: int


class Attempts(Out):
    merged: int
    mean: float | None


class WaitTotal(Out):
    kind: str
    count: int
    seconds: float


class TokenTotal(Out):
    type: str
    model: str
    count: int


class CiTotal(Out):
    result: str = Field(description="CI の結果（success・failure・missing）")
    count: int
    seconds: float = Field(description="CI を待った時間の合計（最初に CI を見てから結果が出るまで）")


class HumanStop(Out):
    kind: str = Field(description="フィンガープリントの種類（止めた理由の種類）")
    count: int


class LeadTime(Out):
    kind: str = Field(description="fix（直し）か feature（機能の追加）")
    count: int
    mean_s: float | None = Field(description="入口の Issue を作ってからマージまでの平均の秒")


class MemoryPeak(Out):
    role: str
    count: int = Field(description="測ったコンテナの実行の数")
    max_mb: float | None = Field(description="コンテナ 1 回のメモリの最大の、いちばん大きいもの")


class DiskFree(Out):
    location: str = Field(description="host（Mac）か vm（Colima）")
    free_mb: float
    at: float = Field(description="測った時刻")


class Quality(Out):
    slo: SloReport | None = Field(description="Buildia 全体の SLO（fleet が 5 分ごとに計算する）")
    gates: list[GateCount]
    attempts: Attempts
    waits: list[WaitTotal]
    tokens: list[TokenTotal]
    cost_usd: float
    ci: list[CiTotal]
    human_stops: list[HumanStop]
    lead_times: list[LeadTime]
    memory: list[MemoryPeak]
    disk: list[DiskFree]


class GateLabels(Out):
    model_config = ConfigDict(populate_by_name=True)

    pass_: int = Field(alias="pass")
    fail: int
    human: int


class ExternalScores(Out):
    """外からの採点（評価の実験。docs/evaluation.md）の、設定のバージョンごとの平均。"""

    runs: int = Field(description="採点した回の数（問題 × くり返し）")
    hidden_tests: float | None = Field(description="受け入れテストの合格の割合の平均（0〜1）")
    merged_rate: float | None = Field(description="人の手を借りずにマージまで行った割合")
    attempts_mean: float | None = Field(description="試行の数の平均")
    stopped_for_human_rate: float | None = Field(description="人の確認待ちで止まった割合")
    gate_leak_rate: float | None = Field(description="関門を通ったのに受け入れテストが落ちた割合（関門の甘さ）")
    cost_usd_mean: float | None = Field(description="定価に直した額の平均（ドル）")
    duration_s_mean: float | None = Field(description="かかった時間の平均（秒）")
    judge: dict[str, float | None] = Field(description="LLM の採点役の点の平均（観点ごと、1〜5。参考）。まだ無い")


class ConfigScore(Out):
    config_version: str
    gates: GateLabels
    pass_rate: float | None
    merged: int
    attempts_mean: float | None
    external: float | None = Field(
        default=None,
        deprecated=True,
        description="使わない（いつも null）。外からの採点は experiment にある。v1 の中で型を変えないために残す",
    )
    experiment: ExternalScores | None = Field(
        description="外からの採点（評価の実験）。この設定で実験を回していなければ null"
    )


class JudgeAgreement(Out):
    """LLM の採点役と人の点の合い方（docs/evaluation.md の「LLM の採点と人の採点」）。"""

    rated: int = Field(description="LLM と人の両方の点がある回の数")
    pairs: int = Field(description="比べた点の組の数（回 × 観点）")
    within_one: float | None = Field(description="差が 1 以内の割合")
    kappa: float | None = Field(description="2 次の重み付きのカッパ")
    status: Literal["verified", "unverified"] = Field(
        description="verified：回が min_rated 以上で、カッパが min_kappa 以上。"
        "unverified なら LLM の点は「確かめていない」"
    )
    min_rated: int
    min_kappa: float


class Evaluation(Out):
    configs: list[ConfigScore]
    judge_agreement: JudgeAgreement


# 評価の実験と人の採点（docs/evaluation.md、#117）

Score = Annotated[int, Field(ge=1, le=5)]


class JudgeItem(Out):
    score: int = Field(description="1〜5")
    reason: str


class JudgeScores(Out):
    """LLM の採点役の点（参考）。"""

    requirements_fit: JudgeItem
    readability: JudgeItem
    design_consistency: JudgeItem


class HumanScores(Out):
    requirements_fit: int
    readability: int
    design_consistency: int


class ExperimentRun(Out):
    """実験の回 1 つ（問題 × 設定 × くり返し）。"""

    problem: str
    kind: Literal["request", "issue"]
    config: str
    config_version: str
    repeat: int
    outcome: Literal["merged", "waiting_human", "timeout", "stuck"]
    hidden_tests: float = Field(description="受け入れテストの合格の割合")
    judge: JudgeScores | None = Field(description="LLM の採点役の点。マージまで行かなかった回などは null")
    human: HumanScores | None = Field(description="人が付けた点。まだなら null")


class Experiment(Out):
    experiment_id: str
    suite: str
    fake: bool = Field(description="作り物の役で回した")
    started_at: float
    ended_at: float
    configs: dict[str, str] = Field(description="設定の名前 → 設定のバージョン")
    runs: list[ExperimentRun]


class NewRating(Body):
    """人の点。同じ回にもう点があれば置き換える。"""

    problem: str = Field(min_length=1, max_length=100)
    config: str = Field(min_length=1, max_length=100)
    repeat: int = Field(ge=1, le=1000)
    requirements_fit: Score = Field(description="要求との合い方（1〜5）")
    readability: Score = Field(description="読みやすさ（1〜5）")
    design_consistency: Score = Field(description="設計書との食い違い（1〜5。5 は食い違いが無い）")


class Rating(Out):
    problem: str
    config: str
    repeat: int
    scores: HumanScores
    rated_at: float


# 設定の直しの案と本番の設定（docs/evaluation.md の「設定の直しの案と採用」、M17）


class ScoreSet(Out):
    """機械の採点の平均（差のときは、案 − 基準）。"""

    hidden_tests: float = Field(description="受け入れテストの合格の割合")
    merged: float = Field(description="マージまで行った割合")
    attempts: float = Field(description="試行の数")
    stopped_for_human: float = Field(description="人の確認待ちで止まった割合")
    gate_leak: float = Field(description="関門の甘さ")
    cost_usd: float = Field(description="額（ドル）")
    duration_s: float = Field(description="時間（秒）")


class ProblemEvidence(Out):
    problem: str
    runs: int = Field(description="設定ごとに解いた回の数")
    baseline: ScoreSet
    candidate: ScoreSet
    delta: ScoreSet


class ProposalEvidence(Out):
    problems: list[ProblemEvidence]
    baseline: ScoreSet
    candidate: ScoreSet
    delta: ScoreSet
    improved: list[str] = Field(description="決まった差を超えて良くなった主な点の名前")


class ConfigLimits(Out):
    max_attempts: int | None
    max_rounds: int | None


class ConfigChange(Out):
    """コードの設定からの差分。"""

    models: dict[str, str] = Field(description="モデルの差し替え（default・research）")
    limits: ConfigLimits
    prompt_additions: dict[str, str] = Field(description="役の名前ごとに、指示の最後に足す文")


ProposalStatus = Literal["proposed", "adopted", "rejected", "superseded", "rolled_back"]


class ConfigProposal(Out):
    """設定の直しの案。評価の実験の結果から、プログラムが機械の採点だけで出す。採用するのは人。"""

    id: str
    experiment_id: str
    suite: str = Field(description="問題のセットと版（<名前>@v<版>）")
    fake: bool = Field(description="作り物の役の実験から出た案か")
    created_at: float
    policy_version: str = Field(description="案にする決まりの版")
    baseline: str = Field(description="基準にした設定の名前")
    baseline_version: str = Field(description="基準を本番に当てたときの設定のバージョン")
    candidate: str
    candidate_description: str
    diff: ConfigChange
    candidate_version: str = Field(description="採用したあとの本番の設定のバージョン")
    evidence: ProposalEvidence
    status: ProposalStatus
    stale: bool = Field(description="基準が今の本番の設定と違う（採用できない。実験をやり直す）")
    decided_at: float | None
    decided_by: str | None = Field(description="決めた入口：鍵の名前（#149 より前は api）")
    note: str | None


class AdoptProposal(Body):
    note: str | None = Field(default=None, max_length=500, description="決めた理由の短いメモ")
    accept_fake_evidence: bool = Field(
        default=False, description="作り物の役の実験から出た案だと分かったうえで採用する（作り物の案では必須）"
    )


class DecisionNote(Body):
    note: str | None = Field(default=None, max_length=500, description="決めた理由の短いメモ")


class ProductionConfig(Out):
    """今の本番の設定。ランナー（fleet）は起きるときにこれを読む。"""

    version: str = Field(description="コードの設定に差分を当てた、今の本番の設定のバージョン")
    name: str | None = Field(description="当てている設定の名前。差分が無ければ null")
    proposal_id: str | None
    adopted_at: float | None
    decided_by: str | None
    diff: ConfigChange
    can_roll_back: bool = Field(description="1 つ前に戻せるか")


# 一覧の型（名前を付けて、OpenAPI と画面の型で読みやすくする）


class ExperimentPage(Page[Experiment]):
    pass


class RatingPage(Page[Rating]):
    pass


class FailurePage(Page[Failure]):
    pass


class FeaturePage(Page[Feature]):
    pass


class ImprovementPage(Page[Improvement]):
    pass


class InterviewSummaryPage(Page[InterviewSummary]):
    pass


class ProductPage(Page[Product]):
    pass


class RoleMetricsPage(Page[RoleMetrics]):
    pass


class RunPage(Page[Run]):
    pass


class TaskItemPage(Page[TaskItem]):
    pass


class TaskMetricsPage(Page[TaskMetrics]):
    pass


class TracePage(Page[Trace]):
    pass


class ConfigProposalPage(Page[ConfigProposal]):
    pass


class WaitingPage(Page[Waiting]):
    pass
