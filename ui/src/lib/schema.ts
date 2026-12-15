// API の型（tools/build_openapi.py が api/openapi.json から作る。手で直さない）

/** API の道（/api/v1 の後ろ）。画面は、この道だけを呼ぶ（api/openapi.json に無い道は型の検査で落ちる）。 */
export type RootRoute = `/products/${string}/overview` | `/products/${string}/runs` | `/products/${string}/runs/${string}` | `/products/${string}/traces` | `/products/${string}/metrics/roles` | `/products/${string}/metrics/tasks` | `/products/${string}` | `/products/${string}/settings` | `/products/${string}/tasks` | `/products/${string}/waiting` | `/products/${string}/failures` | `/products/${string}/features` | `/products/${string}/improvements` | `/products/${string}/interviews` | `/products/${string}/interviews/${string}` | `/products/${string}/interviews/${string}/messages` | `/products/${string}/interviews/${string}/start` | `/products/${string}/log` | `/products/${string}/events` | `/products/${string}/quality` | `/products/${string}/evaluation` | "/experiments" | `/experiments/${string}/ratings` | "/proposals" | `/proposals/${string}` | `/proposals/${string}/adopt` | `/proposals/${string}/reject` | "/config" | "/config/rollback" | "/health" | "/delivery" | "/fleet" | "/products" | "/adoptions" | `/products/${string}/pause` | `/products/${string}/resume` | "/session" | "/keys" | `/keys/${string}`;

/** アプリの中の API の道（/api/v1/products/{product} の後ろ）。 */
export type ProductRoute = "/overview" | "/runs" | `/runs/${string}` | "/traces" | "/metrics/roles" | "/metrics/tasks" | "" | "/settings" | "/tasks" | "/waiting" | "/failures" | "/features" | "/improvements" | "/interviews" | `/interviews/${string}` | `/interviews/${string}/messages` | `/interviews/${string}/start` | "/log" | "/events" | "/quality" | "/evaluation" | "/pause" | "/resume";

/** 受け付けた（ランナーが後で拾う）。 */
export type Accepted = { name: string; };

export type AdoptProposal = { note?: string | null; accept_fake_evidence?: boolean; };

export type Adoption = { repo: string; title?: string; };

/** 入口の鍵 1 つ。鍵そのものとハッシュは返さない。 */
export type ApiKey = { key_id: string; name: string; entry: "screen" | "cli" | "mcp"; scopes: ("read" | "operate" | "admin")[]; created_at: number; last_used_at: number | null; revoked_at: number | null; };

/** 作った鍵。secret は、この答えでしか見られない。 */
export type ApiKeyCreated = { key: ApiKey; secret: string; };

export type ApiKeyPage = { items: ApiKey[]; next_cursor: string | null; };

export type Attempts = { merged: number; mean: number | null; };

export type CiTotal = { result: string; count: number; seconds: number; };

/** コードの設定からの差分。 */
export type ConfigChange = { models: Record<string, string>; limits: ConfigLimits; prompt_additions: Record<string, string>; };

export type ConfigLimits = { max_attempts: number | null; max_rounds: number | null; };

/** 設定の直しの案。評価の実験の結果から、プログラムが機械の採点だけで出す。採用するのは人。 */
export type ConfigProposal = { id: string; experiment_id: string; suite: string; fake: boolean; created_at: number; policy_version: string; baseline: string; baseline_version: string; candidate: string; candidate_description: string; diff: ConfigChange; candidate_version: string; evidence: ProposalEvidence; status: "proposed" | "adopted" | "rejected" | "superseded" | "rolled_back"; stale: boolean; decided_at: number | null; decided_by: string | null; note: string | null; };

export type ConfigProposalPage = { items: ConfigProposal[]; next_cursor: string | null; };

export type ConfigScore = { config_version: string; gates: GateLabels; pass_rate: number | null; merged: number; attempts_mean: number | null; external: number | null; experiment: ExternalScores | null; };

/** 作っている途中のアプリ（ランナーがまだ受け取っていない依頼）。 */
export type Creating = { name: string; title: string; adopt: string | null; };

export type DecisionNote = { note?: string | null; };

/** 配達したアプリ 1 つ（M23）。 */
export type DeliveredApp = { name: string; product: string; pr: number | null; url: string; token: string; public: boolean; mcp_command: string | null; };

/** 手元の配達先（M23、基本設計書 11.10）：入口のページと、配達したアプリ。 */
export type Delivery = { portal_url: string | null; user: string; token: string | null; apps: DeliveredApp[]; };

export type DiskFree = { location: string; free_mb: number; at: number; };

export type Evaluation = { configs: ConfigScore[]; judge_agreement: JudgeAgreement; };

export type Experiment = { experiment_id: string; suite: string; fake: boolean; started_at: number; ended_at: number; configs: Record<string, string>; runs: ExperimentRun[]; };

export type ExperimentPage = { items: Experiment[]; next_cursor: string | null; };

/** 実験の回 1 つ（問題 × 設定 × くり返し）。 */
export type ExperimentRun = { problem: string; kind: "request" | "issue"; config: string; config_version: string; repeat: number; outcome: "merged" | "waiting_human" | "timeout" | "stuck"; hidden_tests: number; judge: JudgeScores | null; human: HumanScores | null; };

/** 外からの採点（評価の実験。docs/evaluation.md）の、設定のバージョンごとの平均。 */
export type ExternalScores = { runs: number; hidden_tests: number | null; merged_rate: number | null; attempts_mean: number | null; stopped_for_human_rate: number | null; gate_leak_rate: number | null; cost_usd_mean: number | null; duration_s_mean: number | null; judge: Record<string, number | null>; };

export type Failure = { task_id: string; fingerprint: string; kind: string; node: string; count: number; first_at: number; last_at: number; detail: string; fixed_by: FixedBy | null; };

export type FailurePage = { items: Failure[]; next_cursor: string | null; };

export type Feature = { feature_id: string; title: string; status: string; phases: Phase[]; tasks: TaskCount; pages: FeatureLink[]; };

/** 機能の設計物のページ。 */
export type FeatureLink = { name: string; label: string; available: boolean; };

export type FeaturePage = { items: Feature[]; next_cursor: string | null; };

export type FixedBy = { run_id: string; summary: string; };

/** fleet（ランナーをまとめて動かすもの）の様子。 */
export type Fleet = { alive: boolean; heartbeat: number | null; creating: Creating[]; };

export type GateCount = { gate: string; label: string; count: number; };

export type GateLabels = { pass: number; fail: number; human: number; };

export type Health = { ok: boolean; instance: string; };

export type HumanScores = { requirements_fit: number; readability: number; design_consistency: number; };

export type HumanStop = { kind: string; count: number; };

export type Improvement = { issue: number; title: string; verdict: string; kind: string; fingerprint: string; task_id: string | null; related: number | null; at: number; task_status: string | null; };

export type ImprovementPage = { items: Improvement[]; next_cursor: string | null; };

export type InterviewCreated = { interview_id: string; };

export type InterviewDetail = { interview_id: string; title: string; status: string; ready: boolean; feature_id: string | null; messages: Message[]; pending: string[]; starting: boolean; draft: string | null; };

export type InterviewSummary = { interview_id: string; title: string; status: string; ready: boolean; feature_id: string | null; };

export type InterviewSummaryPage = { items: InterviewSummary[]; next_cursor: string | null; };

/** LLM の採点役と人の点の合い方（docs/evaluation.md の「LLM の採点と人の採点」）。 */
export type JudgeAgreement = { rated: number; pairs: number; within_one: number | null; kappa: number | null; status: "verified" | "unverified"; min_rated: number; min_kappa: number; };

export type JudgeItem = { score: number; reason: string; };

/** LLM の採点役の点（参考）。 */
export type JudgeScores = { requirements_fit: JudgeItem; readability: JudgeItem; design_consistency: JudgeItem; };

export type LeadTime = { kind: string; count: number; mean_s: number | null; };

export type LogChunk = { text: string; offset: number; };

export type Login = { key: string; };

export type MemoryPeak = { role: string; count: number; max_mb: number | null; };

export type Message = { speaker: string; text: string; at: number; };

export type NewApiKey = { name: string; entry: "screen" | "cli" | "mcp"; scopes: ("read" | "operate" | "admin")[]; };

export type NewInterview = { title: string; text: string; };

export type NewProduct = { name: string; title: string; };

/** 人の点。同じ回にもう点があれば置き換える。 */
export type NewRating = { problem: string; config: string; repeat: number; requirements_fit: number; readability: number; design_consistency: number; };

export type Ok = { ok: boolean; };

export type Overview = { tasks: OverviewTask[]; running: Run[]; blocked_until: number | null; blocked_reason: string | null; max_parallel: number; runner: RunnerState; };

export type OverviewTask = { task_id: string; status: string; next_node: number; nodes: string[]; deps: string[]; blocked: boolean; };

export type PauseState = { paused: boolean; };

export type Paused = { reason: string; at: number; };

export type Phase = { name: string; kind: string; state: "done" | "current" | "todo"; };

/** 失敗の形（RFC 9457 の Problem Details に code を足したもの）。入口は code で分け、detail を人に見せる。 */
export type Problem = { type?: string; title: string; status: number; detail: string; instance?: string | null; code: "validation_failed" | "unauthorized" | "forbidden" | "not_found" | "method_not_allowed" | "conflict" | "internal"; };

export type ProblemEvidence = { problem: string; runs: number; baseline: ScoreSet; candidate: ScoreSet; delta: ScoreSet; };

/** 登録したアプリ 1 つと、そのタスクの数。 */
export type Product = { name: string; title: string; repo_url: string | null; created_at: number; adopted: boolean; tasks: number; done: number; running: number; waiting: number; paused: Paused | null; };

/** アプリ 1 つ。repo_url は登録したもの、無ければリポジトリの origin から出す。 */
export type ProductDetail = { name: string; title: string; repo_url: string | null; created_at: number; adopted: boolean; tasks: number; done: number; running: number; waiting: number; paused: Paused | null; };

export type ProductPage = { items: Product[]; next_cursor: string | null; };

/** アプリの設定のうち、人が変えてよいもの（product.json。基本設計書 11.3・11.5 節）。 */
export type ProductSettings = { title: string; dependabot: boolean; daily_limit: number; };

/** 変える項目だけを送る。送らなかった項目は今のまま。 */
export type ProductSettingsChange = { title?: string | null; dependabot?: boolean | null; daily_limit?: number | null; };

/** 今の本番の設定。ランナー（fleet）は起きるときにこれを読む。 */
export type ProductionConfig = { version: string; name: string | null; proposal_id: string | null; adopted_at: number | null; decided_by: string | null; diff: ConfigChange; can_roll_back: boolean; };

export type ProposalEvidence = { problems: ProblemEvidence[]; baseline: ScoreSet; candidate: ScoreSet; delta: ScoreSet; improved: string[]; };

export type Quality = { slo: SloReport | null; gates: GateCount[]; attempts: Attempts; waits: WaitTotal[]; tokens: TokenTotal[]; cost_usd: number; ci: CiTotal[]; human_stops: HumanStop[]; lead_times: LeadTime[]; memory: MemoryPeak[]; disk: DiskFree[]; };

export type Rating = { problem: string; config: string; repeat: number; scores: HumanScores; rated_at: number; };

export type RatingPage = { items: Rating[]; next_cursor: string | null; };

export type RoleMetrics = { role: string; runs: number; passed: number; first_runs: number; first_passed: number; duration_s: number; input_tokens: number; output_tokens: number; cache_creation_input_tokens: number; cache_read_input_tokens: number; cost_usd: number; max_memory_peak_mb: number | null; };

export type RoleMetricsPage = { items: RoleMetrics[]; next_cursor: string | null; };

export type Run = { run_id: string; task_id: string; node_index: number; node_name: string; role: string; attempt: number; status: string; verdict: string | null; started_at: number; ended_at: number | null; resets_at: number | null; duration_s: number | null; input_tokens: number | null; output_tokens: number | null; cache_creation_input_tokens: number | null; cache_read_input_tokens: number | null; cost_usd: number | null; memory_peak_mb: number | null; };

export type RunDetail = { run: Run; record: Record<string, unknown> | null; messages: Record<string, unknown>[]; container_log: string; };

export type RunPage = { items: Run[]; next_cursor: string | null; };

export type RunnerState = { alive: boolean; heartbeat: number | null; pid: number | null; };

export type Said = { text: string; };

/** 機械の採点の平均（差のときは、案 − 基準）。 */
export type ScoreSet = { hidden_tests: number; merged: number; attempts: number; stopped_for_human: number; gate_leak: number; cost_usd: number; duration_s: number; };

/** 今の鍵。鍵そのものは返さない。 */
export type Session = { name: string; entry: "screen" | "cli" | "mcp"; scopes: ("read" | "operate" | "admin")[]; };

export type SloAlert = { key: string; window_s: number; consumed: number | null; threshold: number; };

export type SloObjective = { key: string; title: string; target: number; good: number; total: number; ratio: number | null; met: boolean | null; budget_left: number | null; alerts: SloAlert[]; };

export type SloReport = { at: number; objectives: SloObjective[]; };

export type Span = { trace_id: string; span_id: string; parent_span_id: string | null; name: string; start_ns: number; end_ns?: number | null; status?: "unset" | "ok" | "error"; attributes?: Record<string, string | number | boolean>; links?: SpanLink[]; };

/** ほかのトレースのスパンへのリンク（仕事の単位のトレースと、機能のトレースを両方向につなぐ。#136）。 */
export type SpanLink = { trace_id: string; span_id: string; };

export type Start = { title?: string; };

export type TaskCount = { total: number; done: number; };

export type TaskItem = { task_id: string; title: string; status: string; node: string | null; deps: string[]; stack_on: string | null; blocked: boolean; branch: string; pr_number: number | null; issue_number: number | null; head_sha: string | null; attempt: number; rounds: number; reason: string; };

export type TaskItemPage = { items: TaskItem[]; next_cursor: string | null; };

export type TaskMetrics = { task_id: string; runs: number; max_attempt: number; duration_s: number; cost_usd: number; tokens: number; };

export type TaskMetricsPage = { items: TaskMetrics[]; next_cursor: string | null; };

export type TokenTotal = { type: string; model: string; count: number; };

export type Trace = { trace_id: string; name: string; spans: Span[]; };

export type TracePage = { items: Trace[]; next_cursor: string | null; };

export type WaitTotal = { kind: string; count: number; seconds: number; };

export type Waiting = { task_id: string; title: string; node: string | null; reason: string; detail: string; notes: string[]; pr_number: number | null; issue_number: number | null; last_run_id: string | null; };

export type WaitingPage = { items: Waiting[]; next_cursor: string | null; };
