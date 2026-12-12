"""観測の約束 1〜3（docs/observability.md の「約束」、#113）。

OpenTelemetry に依存しない型と名前だけを置く（core はほかに依存しない）。送るのは adapters/telemetry.py。
約束を変えたら tests/contracts/test_telemetry.py が落ちる。名前の一覧を変えたら SCHEMA_VERSION を上げ、
NAME_DIGESTS にその版の指紋を足す（古い版の行は消さない）。
"""

import hashlib
import json
import re
from collections.abc import Sequence
from typing import Any, Literal, Protocol

from pydantic import Field, model_validator

from buildia.core.models import Model
from buildia.core.trace import Span

SCHEMA_VERSION = "1.3.0"
SCHEMA_URL = f"https://github.com/hrt-0522/Application-Creator/blob/main/docs/observability.md/{SCHEMA_VERSION}"

# 約束 1：バージョンの印
PRODUCT = "app_creator.product"
FEATURE_ID = "app_creator.feature.id"
TASK_ID = "app_creator.task.id"
ATTEMPT = "app_creator.attempt"
PRODUCT_GIT_SHA = "app_creator.product.git_sha"
CONFIG_VERSION = "app_creator.config.version"
SERVICE_VERSION = "service.version"
SERVICE_NAME = "service.name"

# 約束 2：記録の形（規約にあるものはそのまま）
AGENT_NAME = "gen_ai.agent.name"
REQUEST_MODEL = "gen_ai.request.model"
ERROR_TYPE = "error.type"
NODE = "app_creator.node"
PLAN_ID = "app_creator.plan.id"
WAIT_KIND = "app_creator.wait.kind"

# 約束 3：評価の記録（gen_ai.evaluation.result）
EVALUATION_EVENT = "gen_ai.evaluation.result"
EVALUATION_NAME = "gen_ai.evaluation.name"
EVALUATION_SCORE = "gen_ai.evaluation.score.value"
EVALUATION_LABEL = "gen_ai.evaluation.score.label"
EVALUATION_EXPLANATION = "gen_ai.evaluation.explanation"
EVALUATOR_KIND = "app_creator.evaluator.kind"
EVALUATOR_VERSION = "app_creator.evaluator.version"

# メトリクス（docs/observability.md の「メトリクス」。M11 と #143）
GATE_VERDICTS = "app_creator.gate.verdicts"
ATTEMPTS_TO_MERGE = "app_creator.task.attempts_to_merge"
WAIT_DURATION = "app_creator.wait.duration"
CI_DURATION = "app_creator.ci.duration"
STOPPED_FOR_HUMAN = "app_creator.task.stopped_for_human"
ISSUE_LEAD_TIME = "app_creator.issue.lead_time"
CONTAINER_MEMORY_MAX = "app_creator.container.memory.max"
DISK_FREE = "app_creator.disk.free"
# メトリクスの属性（値の種類が少ないものだけ）
EXECUTOR = "app_creator.executor"  # docker・cloud（M19）
CLOUD_SESSION_URL = "app_creator.cloud.session_url"
CI_RESULT = "app_creator.ci.result"  # success・failure・missing
FINGERPRINT_KIND = "app_creator.fingerprint.kind"  # test・lint・ci など（core/fingerprint.py）
ISSUE_KIND = "app_creator.issue.kind"  # fix・feature
DISK_LOCATION = "app_creator.disk.location"  # host（Mac）・vm（Colima）

# SLO の出来事（docs/slo.md、M12）。OTLP のログ（event_name 付き）で送り、adapters/analysis.py が読む
FLEET_HEARTBEAT = "app_creator.fleet.heartbeat"
FLEET_STOPPED = "app_creator.fleet.stopped"
FLEET_SLEPT = "app_creator.fleet.slept"
SLEPT_FROM = "app_creator.fleet.slept_from"
RUNNER_RECOVERED = "app_creator.runner.recovered"
RECOVERY_DURATION = "app_creator.recovery.duration"
INTAKE_TRIAGED = "app_creator.intake.triaged"
INTAKE_DURATION = "app_creator.intake.duration"
ISSUE_NUMBER = "app_creator.issue.number"
TASK_MERGED = "app_creator.task.merged"
MERGE_CI_GREEN = "app_creator.merge.ci_green"
SERVICE_STARTED = "app_creator.service.started"
SERVICE_COMMIT_TIME = "app_creator.service.commit_time"
# API の操作の記録（docs/api.md#audit。1.3.0）
API_AUDIT = "app_creator.api.audit"
API_OPERATION = "app_creator.api.operation"
API_KEY_NAME = "app_creator.api.key.name"
API_ENTRY = "app_creator.api.entry"
API_STATUS = "app_creator.api.status"
API_ERROR_CODE = "app_creator.api.error_code"

NAMES: tuple[str, ...] = (
    PRODUCT,
    FEATURE_ID,
    TASK_ID,
    ATTEMPT,
    PRODUCT_GIT_SHA,
    CONFIG_VERSION,
    SERVICE_VERSION,
    SERVICE_NAME,
    AGENT_NAME,
    REQUEST_MODEL,
    ERROR_TYPE,
    NODE,
    PLAN_ID,
    WAIT_KIND,
    EVALUATION_EVENT,
    EVALUATION_NAME,
    EVALUATION_SCORE,
    EVALUATION_LABEL,
    EVALUATION_EXPLANATION,
    EVALUATOR_KIND,
    EVALUATOR_VERSION,
    GATE_VERDICTS,
    ATTEMPTS_TO_MERGE,
    WAIT_DURATION,
    CI_DURATION,
    STOPPED_FOR_HUMAN,
    ISSUE_LEAD_TIME,
    CONTAINER_MEMORY_MAX,
    DISK_FREE,
    CI_RESULT,
    FINGERPRINT_KIND,
    ISSUE_KIND,
    DISK_LOCATION,
    FLEET_HEARTBEAT,
    FLEET_STOPPED,
    FLEET_SLEPT,
    SLEPT_FROM,
    RUNNER_RECOVERED,
    RECOVERY_DURATION,
    INTAKE_TRIAGED,
    INTAKE_DURATION,
    ISSUE_NUMBER,
    TASK_MERGED,
    MERGE_CI_GREEN,
    SERVICE_STARTED,
    SERVICE_COMMIT_TIME,
    API_AUDIT,
    API_OPERATION,
    API_KEY_NAME,
    API_ENTRY,
    API_STATUS,
    API_ERROR_CODE,
)

# 版ごとの、名前の一覧の指紋（並べた名前を改行でつないだものの SHA-256 の頭 12 桁）
NAME_DIGESTS: dict[str, str] = {
    "1.0.0": "001030b583ed",
    "1.1.0": "6a25ca17c2e5",
    "1.2.0": "f47a8bd7e867",
    "1.3.0": "d14bee3c5e38",
}

Attributes = dict[str, str | int | float | bool]


def _without_none(pairs: dict[str, Any]) -> Attributes:
    return {k: v for k, v in pairs.items() if v is not None}


class VersionStamp(Model):
    """約束 1：記録が「何の、どのバージョンについてか」。service.version はリソースの属性で付ける。"""

    product: str = Field(min_length=1)
    feature_id: str | None = None
    task_id: str | None = None
    attempt: int | None = Field(default=None, ge=1)
    product_git_sha: str | None = None
    config_version: str | None = None

    def attributes(self) -> Attributes:
        return _without_none(
            {
                PRODUCT: self.product,
                FEATURE_ID: self.feature_id,
                TASK_ID: self.task_id,
                ATTEMPT: self.attempt,
                PRODUCT_GIT_SHA: self.product_git_sha,
                CONFIG_VERSION: self.config_version,
            }
        )


def config_version(config: dict[str, Any]) -> tuple[str, str]:
    """設定のバージョン：決まった順に並べた JSON の SHA-256 の頭 12 桁と、その JSON（版ごとに一度だけ残す）。"""
    text = json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:12], text


GATE_LABELS = ("pass", "fail", "human")


class EvaluationResult(Model):
    """約束 3：関門の判定と外からの採点を同じ形で。採点したスパンの中で出来事として出す。"""

    name: str = Field(min_length=1, description="関門か採点の名前（ci・diff_scope・tests_fail_first など）")
    label: str | None = None
    score: float | None = None
    explanation: str | None = None
    evaluator_kind: Literal["gate", "external"]
    evaluator_version: str = Field(min_length=1)
    stamp: VersionStamp

    @model_validator(mode="after")
    def _gate_labels(self) -> "EvaluationResult":
        if self.evaluator_kind == "gate" and self.label not in GATE_LABELS:
            raise ValueError(f"関門のラベルは {' / '.join(GATE_LABELS)} のどれか")
        return self

    def attributes(self) -> Attributes:
        return (
            _without_none(
                {
                    EVALUATION_NAME: self.name,
                    EVALUATION_SCORE: self.score,
                    EVALUATION_LABEL: self.label,
                    EVALUATION_EXPLANATION: self.explanation,
                    EVALUATOR_KIND: self.evaluator_kind,
                    EVALUATOR_VERSION: self.evaluator_version,
                }
            )
            | self.stamp.attributes()
        )


# 文脈の引き継ぎ（W3C Trace Context）。依頼のファイルに書くため、OpenTelemetry なしで扱う
_TRACEPARENT = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}$")


def format_traceparent(trace_id: str, span_id: str) -> str:
    return f"00-{trace_id}-{span_id}-01"


def parse_traceparent(header: str) -> tuple[str, str] | None:
    """(trace_id, span_id)。形が違うか、ID がすべて 0 なら None（引き継がない）。"""
    match = _TRACEPARENT.match(header.strip())
    if not match or set(match.group(1)) == {"0"} or set(match.group(2)) == {"0"}:
        return None
    return match.group(1), match.group(2)


class TelemetrySink(Protocol):
    """観測に送る口（約束 2）。ランナーはこれだけを知る。OpenTelemetry で送るのは adapters/telemetry.py。"""

    def span(self, span: Span, stamp: VersionStamp, evaluations: Sequence[EvaluationResult] = ()) -> None:
        """終わったスパン 1 つ（SQLite と同じ ID）。evaluations は、そのスパンの中で出す評価の記録（約束 3）。"""

    def wait(self, kind: str, seconds: float, stamp: VersionStamp) -> None:
        """利用枠・メモリ・ディスクで待った時間。"""

    def merged_after(self, attempts: int, stamp: VersionStamp) -> None:
        """タスクがマージまでに使った試行の数。"""

    def event(self, name: str, attributes: Attributes, stamp: VersionStamp | None = None) -> None:
        """SLO の出来事 1 つ（名前は FLEET_HEARTBEAT など）。OTLP のログとして送る。"""

    def ci_waited(self, seconds: float, result: str, stamp: VersionStamp) -> None:
        """CI を待った時間（最初に CI を見てから、結果が出るまで）。result は success・failure・missing。"""

    def stopped_for_human(self, kind: str, stamp: VersionStamp) -> None:
        """タスクが人の確認待ちで止まった。kind はフィンガープリントの種類（止めた理由の種類）。"""

    def issue_lead_time(self, seconds: float, kind: str, stamp: VersionStamp) -> None:
        """入口の Issue を作ってから、直しがマージされる（fix）か、機能のタスクがすべてマージされる（feature）まで。"""

    def container_memory(self, peak_mb: float, role: str, stamp: VersionStamp) -> None:
        """役のコンテナ 1 回のメモリの最大（エージェントがコンテナの cgroup から読んだもの）。"""

    def disk_free(self, location: str, free_mb: float, stamp: VersionStamp) -> None:
        """ディスクの空き。location は host（Mac）か vm（Colima）。"""


class _NullTelemetry:
    """送り先が無いときの口。何もしない。"""

    def span(self, span: Span, stamp: VersionStamp, evaluations: Sequence[EvaluationResult] = ()) -> None:
        return None

    def wait(self, kind: str, seconds: float, stamp: VersionStamp) -> None:
        return None

    def merged_after(self, attempts: int, stamp: VersionStamp) -> None:
        return None

    def event(self, name: str, attributes: Attributes, stamp: VersionStamp | None = None) -> None:
        return None

    def ci_waited(self, seconds: float, result: str, stamp: VersionStamp) -> None:
        return None

    def stopped_for_human(self, kind: str, stamp: VersionStamp) -> None:
        return None

    def issue_lead_time(self, seconds: float, kind: str, stamp: VersionStamp) -> None:
        return None

    def container_memory(self, peak_mb: float, role: str, stamp: VersionStamp) -> None:
        return None

    def disk_free(self, location: str, free_mb: float, stamp: VersionStamp) -> None:
        return None


NULL_TELEMETRY: TelemetrySink = _NullTelemetry()


def agent_env(endpoint: str) -> dict[str, str]:
    """役のコンテナの Claude Code に渡す観測の設定。

    送り先だけを渡し、認証情報と中身（プロンプト・道具の入出力）は渡さない。

    トレースは beta（CLAUDE_CODE_ENHANCED_TELEMETRY_BETA）。親のスパンは RunSpec.traceparent から TRACEPARENT にする。
    """
    return {
        "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
        "CLAUDE_CODE_ENHANCED_TELEMETRY_BETA": "1",
        "OTEL_TRACES_EXPORTER": "otlp",
        "OTEL_METRICS_EXPORTER": "otlp",
        "OTEL_LOGS_EXPORTER": "otlp",
        "OTEL_EXPORTER_OTLP_PROTOCOL": "http/protobuf",
        "OTEL_EXPORTER_OTLP_ENDPOINT": endpoint,
        "OTEL_SERVICE_NAME": "buildia-agent",
        "OTEL_METRIC_EXPORT_INTERVAL": "10000",
        "OTEL_LOGS_EXPORT_INTERVAL": "5000",
        "OTEL_TRACES_EXPORT_INTERVAL": "5000",
    }
