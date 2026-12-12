"""今の状態（SQLite、WAL）。ノードの切れ目ごとに書き、ランナーが止まっても続きから動けるようにする。

書くのはランナーのメインのスレッドだけ（エージェントを動かすスレッドは書かない）。
"""

import json
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from types import TracebackType
from typing import Any

from application_creator.core.flow import Progress
from application_creator.core.improvement import KnownItem
from application_creator.core.models import RunRecord
from application_creator.core.plan import Plan, TaskSpec
from application_creator.core.schedule import TaskState
from application_creator.core.telemetry import parse_traceparent
from application_creator.core.trace import Span, SpanLink, new_span_id, new_trace_id

SCHEMA = """
CREATE TABLE IF NOT EXISTS plans (
  plan_id TEXT PRIMARY KEY, spec TEXT NOT NULL, trace_id TEXT NOT NULL, span_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
  task_id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, position INTEGER NOT NULL, deps TEXT NOT NULL,
  spec TEXT NOT NULL, status TEXT NOT NULL, next_node INTEGER NOT NULL, span_id TEXT NOT NULL,
  progress TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, node_index INTEGER NOT NULL, node_name TEXT NOT NULL,
  role TEXT NOT NULL, attempt INTEGER NOT NULL, status TEXT NOT NULL, verdict TEXT,
  started_at REAL NOT NULL, ended_at REAL, resets_at REAL, duration_s REAL,
  input_tokens INTEGER, output_tokens INTEGER, cache_creation_input_tokens INTEGER,
  cache_read_input_tokens INTEGER, cost_usd REAL, memory_peak_mb REAL
);
CREATE TABLE IF NOT EXISTS spans (
  span_id TEXT PRIMARY KEY, trace_id TEXT NOT NULL, parent_span_id TEXT, name TEXT NOT NULL,
  start_ns INTEGER NOT NULL, end_ns INTEGER, status TEXT NOT NULL, attributes TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS interviews (
  interview_id TEXT PRIMARY KEY, title TEXT NOT NULL, ready INTEGER NOT NULL DEFAULT 0,
  feature_id TEXT, research_count INTEGER NOT NULL DEFAULT 0, questions TEXT NOT NULL DEFAULT '[]',
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS interview_messages (
  interview_id TEXT NOT NULL, speaker TEXT NOT NULL, text TEXT NOT NULL, at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS failures (
  task_id TEXT NOT NULL, node TEXT NOT NULL, kind TEXT NOT NULL, fingerprint TEXT NOT NULL,
  detail TEXT NOT NULL, at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS improvements (
  issue INTEGER PRIMARY KEY, title TEXT NOT NULL, verdict TEXT NOT NULL, kind TEXT NOT NULL,
  fingerprint TEXT NOT NULL, task_id TEXT, related INTEGER, at REAL NOT NULL
);
"""


def _trace_of(plan: Plan) -> str:
    """計画のトレース。traceparent があれば、そのトレースの続きにする（サーバーの操作とつなぐ）。"""
    parsed = parse_traceparent(plan.traceparent) if plan.traceparent else None
    return parsed[0] if parsed else new_trace_id()


IMPROVEMENT_COLUMNS = "issue, title, verdict, kind, fingerprint, task_id, related, at"
RUN_COLUMNS = (
    "run_id, task_id, node_index, node_name, role, attempt, status, verdict, started_at, ended_at, resets_at, "
    "duration_s, input_tokens, output_tokens, cache_creation_input_tokens, cache_read_input_tokens, cost_usd, "
    "memory_peak_mb"
)


@dataclass(frozen=True)
class RunRow:
    run_id: str
    task_id: str
    node_index: int
    node_name: str
    role: str
    attempt: int
    status: str  # running・finished・interrupted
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


@dataclass(frozen=True)
class FailureRow:
    task_id: str
    node: str
    kind: str
    fingerprint: str
    detail: str
    at: float


@dataclass(frozen=True)
class InterviewRow:
    interview_id: str
    title: str
    ready: bool
    feature_id: str | None
    research_count: int
    questions: list[str]
    created_at: float


@dataclass(frozen=True)
class ImprovementRow:
    issue: int  # 入口の Issue
    title: str
    verdict: str  # new・duplicate・repeat・emulator_unsupported・error
    kind: str  # フィンガープリントの種類
    fingerprint: str
    task_id: str | None  # 改善項目のタスク（new のときだけ）
    related: int | None  # つながる前の Issue（duplicate・repeat）
    at: float


@dataclass(frozen=True)
class MessageRow:
    speaker: str  # human・listener・researcher
    text: str
    at: float


def add_links(db: "sqlite3.Connection | _LockedDb", columns: set[str]) -> None:
    """リンク（#136）より前に作った状態に、列を足す。ほかの接続が同時に足していても落ちない。"""
    if "links" in columns:
        return
    try:
        db.execute("ALTER TABLE spans ADD COLUMN links TEXT NOT NULL DEFAULT '[]'")
    except sqlite3.OperationalError as exc:
        if "duplicate column" not in str(exc):
            raise


class _Rows:
    """読み終えた行。カーソルの代わり（fetchone・fetchall・for で読める）。"""

    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def fetchone(self) -> Any:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[Any]:
        return self._rows

    def __iter__(self) -> Any:
        return iter(self._rows)


class _LockedDb:
    """1 つの接続を、いくつものスレッドから順に使う（サーバーは 1 つの StateStore を同時に読む）。

    文はロックの中で最後まで読み切る。with の間（書き込みのまとまり）はロックを持ち続ける。
    """

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db
        self._lock = threading.RLock()

    def execute(self, sql: str, params: Any = ()) -> _Rows:
        with self._lock:
            return _Rows(self._db.execute(sql, params).fetchall())

    def executescript(self, sql: str) -> None:
        with self._lock:
            self._db.executescript(sql)

    def __enter__(self) -> "_LockedDb":
        self._lock.acquire()
        try:
            self._db.__enter__()
        except BaseException:
            self._lock.release()
            raise
        return self

    def __exit__(self, kind: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None:
        try:
            self._db.__exit__(kind, exc, tb)
        finally:
            self._lock.release()


class StateStore:
    def __init__(self, path: Path) -> None:
        # 読み出すタスクに当てる変換（本番の設定の差分。ランナーが置く）。状態に書いた中身は変えない
        self.spec_transform: Callable[[TaskSpec], TaskSpec] | None = None
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = _LockedDb(sqlite3.connect(path, isolation_level=None, check_same_thread=False))
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA busy_timeout=5000")
        self._db.executescript(SCHEMA)
        add_links(self._db, {r[1] for r in self._db.execute("PRAGMA table_info(spans)")})

    # 計画とタスク

    def load_plan(self, plan: Plan) -> bool:
        """計画を入れる。もう入っていれば何もしない（進み具合を消さない）。新しく入れたら True。"""
        if self._db.execute("SELECT 1 FROM plans WHERE plan_id=?", (plan.plan_id,)).fetchone():
            return False
        with self._db:
            self._db.execute("BEGIN")
            self._db.execute(
                "INSERT INTO plans VALUES (?, ?, ?, ?)",
                (plan.plan_id, plan.model_dump_json(), _trace_of(plan), new_span_id()),
            )
            for position, task in enumerate(plan.tasks):
                self._db.execute(
                    "INSERT INTO tasks VALUES (?, ?, ?, ?, ?, 'pending', 0, ?, '{}')",
                    (
                        task.task_id,
                        plan.plan_id,
                        position,
                        json.dumps(task.deps),
                        task.model_dump_json(),
                        new_span_id(),
                    ),
                )
        return True

    def add_tasks(self, plan_id: str, tasks: list[TaskSpec]) -> bool:
        """計画にタスクを足す（オーケストレーターの計画を展開したもの）。並びは渡した順で、今あるものの後ろ。

        もう入っているタスクは足さない（ランナーが途中で止まって、展開をやり直したとき）。足したら True。
        依存先は、今あるタスクか、一緒に足すタスクにする。plans の spec は最初に入れたときのまま。
        """
        known = {r[0] for r in self._db.execute("SELECT task_id FROM tasks")}
        new = [t for t in tasks if t.task_id not in known]
        if not new:
            return False
        ids = known | {t.task_id for t in new}
        for t in new:
            if missing := [d for d in t.deps if d not in ids]:
                raise ValueError(f"{t.task_id} の依存先が無い：{missing}")
        with self._db:
            self._db.execute("BEGIN")
            row = self._db.execute("SELECT COALESCE(MAX(position), -1) FROM tasks WHERE plan_id=?", (plan_id,))
            start = int(row.fetchone()[0]) + 1
            for offset, task in enumerate(new, start=start):
                self._db.execute(
                    "INSERT INTO tasks VALUES (?, ?, ?, ?, ?, 'pending', 0, ?, '{}')",
                    (task.task_id, plan_id, offset, json.dumps(task.deps), task.model_dump_json(), new_span_id()),
                )
        return True

    def plan_of(self, task_id: str) -> str:
        row = self._db.execute("SELECT plan_id FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        return str(row[0])

    def tasks(self) -> list[TaskState]:
        rows = self._db.execute(
            "SELECT task_id, deps, status, next_node, spec, progress FROM tasks ORDER BY plan_id, position"
        )
        out = []
        for r in rows:
            spec = json.loads(r[4])
            pushed = json.loads(r[5]).get("head_sha") is not None
            out.append(
                TaskState(
                    r[0],
                    tuple(json.loads(r[1])),
                    r[2],
                    r[3],
                    spec.get("stack_on"),
                    pushed,
                    tuple(spec.get("exclusive", [])),
                )
            )
        return out

    def task_spec(self, task_id: str) -> TaskSpec:
        row = self._db.execute("SELECT spec FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        spec = TaskSpec.model_validate_json(row[0])
        return self.spec_transform(spec) if self.spec_transform is not None else spec

    def task_state(self, task_id: str) -> TaskState:
        return next(t for t in self.tasks() if t.task_id == task_id)

    def set_task_status(self, task_id: str, status: str) -> None:
        self._db.execute("UPDATE tasks SET status=? WHERE task_id=?", (status, task_id))

    def progress(self, task_id: str) -> Progress:
        row = self._db.execute("SELECT progress FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        return Progress(**json.loads(row[0]))

    def set_progress(self, task_id: str, progress: Progress) -> None:
        self._db.execute(
            "UPDATE tasks SET progress=? WHERE task_id=?", (json.dumps(asdict(progress), ensure_ascii=False), task_id)
        )

    def go_to(self, task_id: str, node_index: int, status: str = "pending") -> None:
        self._db.execute("UPDATE tasks SET next_node=?, status=? WHERE task_id=?", (node_index, status, task_id))

    def advance(self, task_id: str) -> bool:
        """次のノードへ進める。最後のノードを終えたら done にして True を返す。"""
        spec = self.task_spec(task_id)
        next_node = self.task_state(task_id).next_node + 1
        done = next_node >= len(spec.nodes)
        self._db.execute(
            "UPDATE tasks SET next_node=?, status=? WHERE task_id=?",
            (next_node, "done" if done else "pending", task_id),
        )
        return done

    def plan_trace(self, task_id: str) -> tuple[str, str, str]:
        """(trace_id, 計画のスパン, タスクのスパン)"""
        row = self._db.execute(
            "SELECT p.trace_id, p.span_id, t.span_id FROM tasks t JOIN plans p USING (plan_id) WHERE t.task_id=?",
            (task_id,),
        ).fetchone()
        return row[0], row[1], row[2]

    def plan_parent(self, plan_id: str) -> str | None:
        """計画のスパンの親（計画に traceparent があれば、そのスパン。観測の文脈の引き継ぎ）。"""
        row = self._db.execute("SELECT spec FROM plans WHERE plan_id=?", (plan_id,)).fetchone()
        header = json.loads(row[0]).get("traceparent") if row else None
        parsed = parse_traceparent(header) if header else None
        return parsed[1] if parsed else None

    def plans(self) -> list[tuple[str, str, str]]:
        """(plan_id, trace_id, span_id)"""
        return [tuple(r) for r in self._db.execute("SELECT plan_id, trace_id, span_id FROM plans")]

    # 実行

    def start_run(self, task_id: str, node_index: int, node_name: str) -> str:
        attempt = (
            1
            + self._db.execute(
                "SELECT COUNT(*) FROM runs WHERE task_id=? AND node_index=?", (task_id, node_index)
            ).fetchone()[0]
        )
        run_id = f"{task_id}-{node_name}" + (f"-{attempt}" if attempt > 1 else "")
        role = self.task_spec(task_id).role_name(node_index)
        with self._db:
            self._db.execute("BEGIN")
            self._db.execute(
                "INSERT INTO runs (run_id, task_id, node_index, node_name, role, attempt, status, started_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'running', ?)",
                (run_id, task_id, node_index, node_name, role, attempt, time.time()),
            )
            self._db.execute("UPDATE tasks SET status='running' WHERE task_id=?", (task_id,))
        return run_id

    def attempt_of(self, run_id: str) -> int:
        return int(self._db.execute("SELECT attempt FROM runs WHERE run_id=?", (run_id,)).fetchone()[0])

    def finish_run(self, run_id: str, record: RunRecord) -> None:
        u = record.usage
        self._db.execute(
            "UPDATE runs SET status='finished', verdict=?, ended_at=?, resets_at=?, duration_s=?, "
            "input_tokens=?, output_tokens=?, cache_creation_input_tokens=?, cache_read_input_tokens=?, cost_usd=?, "
            "memory_peak_mb=? WHERE run_id=?",
            (
                record.verdict,
                time.time(),
                record.resets_at,
                record.duration_s,
                u.input_tokens if u else None,
                u.output_tokens if u else None,
                u.cache_creation_input_tokens if u else None,
                u.cache_read_input_tokens if u else None,
                u.cost_usd if u else None,
                record.memory_peak_mb,
                run_id,
            ),
        )

    def runs(self, task_id: str | None = None) -> list[RunRow]:
        # 列の名前は決まった文字列（外からの値を入れない）。値は ? で渡す
        if task_id is None:
            rows = self._db.execute(f"SELECT {RUN_COLUMNS} FROM runs ORDER BY rowid")  # noqa: S608
        else:
            rows = self._db.execute(f"SELECT {RUN_COLUMNS} FROM runs WHERE task_id=? ORDER BY rowid", (task_id,))  # noqa: S608
        return [RunRow(*r) for r in rows]

    def running_run_ids(self) -> list[str]:
        return [r[0] for r in self._db.execute("SELECT run_id FROM runs WHERE status='running' ORDER BY rowid")]

    def run(self, run_id: str) -> RunRow | None:
        return next((r for r in self.runs() if r.run_id == run_id), None)

    def blocked_reason(self) -> str | None:
        return self._get("blocked_reason")

    def recover(self) -> list[str]:
        """落ちたランナーが残した「実行中」を片付ける。実行は中断にし、タスクは待ちに戻す。戻したタスクを返す。"""
        task_ids = [
            r[0] for r in self._db.execute("SELECT task_id FROM tasks WHERE status='running' ORDER BY position")
        ]
        with self._db:
            self._db.execute("BEGIN")
            self._db.execute("UPDATE runs SET status='interrupted', ended_at=? WHERE status='running'", (time.time(),))
            self._db.execute("UPDATE tasks SET status='pending' WHERE status='running'")
        return task_ids

    # 利用枠の待ち

    def _get(self, key: str) -> str | None:
        row = self._db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def _set(self, key: str, value: str | None) -> None:
        self._db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    def add_failure(self, task_id: str, node: str, kind: str, fingerprint: str, detail: str, at: float) -> None:
        """失敗を決めるたびに残す（画面の「失敗」）。知らせは長いものの末尾だけ。"""
        self._db.execute(
            "INSERT INTO failures VALUES (?, ?, ?, ?, ?, ?)", (task_id, node, kind, fingerprint, detail[-20_000:], at)
        )

    def ensure_interview(self, interview_id: str, title: str) -> None:
        self._db.execute(
            "INSERT OR IGNORE INTO interviews (interview_id, title, created_at) VALUES (?, ?, ?)",
            (interview_id, title or interview_id, time.time()),
        )

    def interview(self, interview_id: str) -> InterviewRow | None:
        row = self._db.execute(
            "SELECT interview_id, title, ready, feature_id, research_count, questions, created_at "
            "FROM interviews WHERE interview_id=?",
            (interview_id,),
        ).fetchone()
        if row is None:
            return None
        return InterviewRow(row[0], row[1], bool(row[2]), row[3], row[4], json.loads(row[5]), row[6])

    def interviews(self) -> list[InterviewRow]:
        ids = [r[0] for r in self._db.execute("SELECT interview_id FROM interviews ORDER BY interview_id")]
        return [row for i in ids if (row := self.interview(i)) is not None]

    def update_interview(self, interview_id: str, **fields: Any) -> None:
        """ready・feature_id・research_count・questions を変える。"""
        allowed = {"ready", "feature_id", "research_count", "questions"}
        if not set(fields) <= allowed:
            raise ValueError(f"変えられない項目：{set(fields) - allowed}")
        for key, value in fields.items():
            stored = json.dumps(value, ensure_ascii=False) if key == "questions" else value
            self._db.execute(f"UPDATE interviews SET {key}=? WHERE interview_id=?", (stored, interview_id))  # noqa: S608

    def add_interview_message(self, interview_id: str, speaker: str, text: str) -> None:
        self._db.execute(
            "INSERT INTO interview_messages VALUES (?, ?, ?, ?)", (interview_id, speaker, text, time.time())
        )

    def interview_messages(self, interview_id: str) -> list[MessageRow]:
        rows = self._db.execute(
            "SELECT speaker, text, at FROM interview_messages WHERE interview_id=? ORDER BY rowid", (interview_id,)
        )
        return [MessageRow(*r) for r in rows]

    def add_improvement(
        self,
        issue: int,
        title: str,
        verdict: str,
        kind: str,
        fingerprint: str,
        task_id: str | None = None,
        related: int | None = None,
    ) -> None:
        self._db.execute(
            "INSERT OR IGNORE INTO improvements VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (issue, title, verdict, kind, fingerprint, task_id, related, time.time()),
        )

    def set_improvement(self, issue: int, verdict: str, task_id: str) -> None:
        """入口の Issue の仕分けを変える（機能の追加に回したとき、閉じたとき。11.4 節）。"""
        self._db.execute("UPDATE improvements SET verdict=?, task_id=? WHERE issue=?", (verdict, task_id, issue))

    def improvement(self, issue: int) -> ImprovementRow | None:
        row = self._db.execute(f"SELECT {IMPROVEMENT_COLUMNS} FROM improvements WHERE issue=?", (issue,)).fetchone()  # noqa: S608
        return ImprovementRow(*row) if row else None

    def improvements(self) -> list[ImprovementRow]:
        rows = self._db.execute(f"SELECT {IMPROVEMENT_COLUMNS} FROM improvements ORDER BY issue")  # noqa: S608
        return [ImprovementRow(*r) for r in rows]

    def known_items(self) -> list[KnownItem]:
        """改善項目にした入口（タスクのあるもの）。タスクが終わっていれば done。"""
        rows = self._db.execute(
            "SELECT i.issue, i.fingerprint, t.status FROM improvements i JOIN tasks t ON t.task_id = i.task_id "
            "ORDER BY i.issue"
        )
        return [KnownItem(issue=r[0], fingerprint=r[1], done=r[2] == "done") for r in rows]

    def failures(self) -> list[FailureRow]:
        rows = self._db.execute("SELECT task_id, node, kind, fingerprint, detail, at FROM failures ORDER BY rowid")
        return [FailureRow(*r) for r in rows]

    def heartbeat(self) -> tuple[float, int] | None:
        """ランナーが最後に書いた生きている印（時刻、プロセスの番号）。"""
        value = self._get("heartbeat")
        if value is None:
            return None
        at, pid = value.split(" ")
        return float(at), int(pid)

    def set_heartbeat(self, at: float, pid: int) -> None:
        self._set("heartbeat", f"{at} {pid}")

    def blocked_until(self) -> float | None:
        value = self._get("blocked_until")
        return float(value) if value else None

    def set_blocked_until(self, until: float | None, reason: str | None) -> None:
        self._set("blocked_until", None if until is None else repr(until))
        self._set("blocked_reason", reason)

    def unknown_reset_count(self) -> int:
        return int(self._get("unknown_reset_count") or 0)

    def set_unknown_reset_count(self, n: int) -> None:
        self._set("unknown_reset_count", str(n))

    # トレースとメトリクス

    def put_span(self, span: Span) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO spans "
            "(span_id, trace_id, parent_span_id, name, start_ns, end_ns, status, attributes, links) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                span.span_id,
                span.trace_id,
                span.parent_span_id,
                span.name,
                span.start_ns,
                span.end_ns,
                span.status,
                json.dumps(span.attributes, ensure_ascii=False),
                json.dumps([link.model_dump() for link in span.links]),
            ),
        )

    def linked_to(self, span_id: str) -> list[Span]:
        """このスパンへのリンクを持つスパン（機能のスパンから、仕事の単位のトレースをたどる）。"""
        return [s for s in self.spans() if any(link.span_id == span_id for link in s.links)]

    def span(self, span_id: str) -> Span | None:
        return next((s for s in self.spans() if s.span_id == span_id), None)

    def spans(self) -> list[Span]:
        rows = self._db.execute(
            "SELECT trace_id, span_id, parent_span_id, name, start_ns, end_ns, status, attributes, links FROM spans "
            "ORDER BY start_ns"
        )
        return [
            Span(
                trace_id=r[0],
                span_id=r[1],
                parent_span_id=r[2],
                name=r[3],
                start_ns=r[4],
                end_ns=r[5],
                status=r[6],
                attributes=json.loads(r[7]),
                links=[SpanLink(**link) for link in json.loads(r[8])],
            )
            for r in rows
        ]

    def metrics_by_role(self) -> dict[str, dict[str, Any]]:
        rows = self._db.execute(
            "SELECT role, COUNT(*), SUM(verdict='passed'), SUM(attempt=1), SUM(attempt=1 AND verdict='passed'), "
            "SUM(COALESCE(duration_s, 0)), "
            "SUM(COALESCE(input_tokens, 0)), SUM(COALESCE(output_tokens, 0)), "
            "SUM(COALESCE(cache_creation_input_tokens, 0)), SUM(COALESCE(cache_read_input_tokens, 0)), "
            "SUM(COALESCE(cost_usd, 0)), MAX(memory_peak_mb) FROM runs WHERE status='finished' GROUP BY role"
        )
        keys = (
            "runs",
            "passed",
            "first_runs",
            "first_passed",
            "duration_s",
            "input_tokens",
            "output_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
            "cost_usd",
            "max_memory_peak_mb",
        )
        return {r[0]: dict(zip(keys, r[1:], strict=True)) for r in rows}

    def metrics_by_task(self) -> list[dict[str, Any]]:
        """タスクごとの実行の数、いちばん多い試行の番号、時間、額（終わった実行だけ）。"""
        rows = self._db.execute(
            "SELECT r.task_id, COUNT(*), MAX(r.attempt), SUM(COALESCE(r.duration_s, 0)), SUM(COALESCE(r.cost_usd, 0)), "
            "SUM(COALESCE(r.input_tokens, 0) + COALESCE(r.output_tokens, 0)) "
            "FROM runs r JOIN tasks t ON t.task_id = r.task_id WHERE r.status='finished' "
            "GROUP BY r.task_id ORDER BY MIN(t.position), MIN(r.rowid)"
        )
        keys = ("task_id", "runs", "max_attempt", "duration_s", "cost_usd", "tokens")
        return [dict(zip(keys, r, strict=True)) for r in rows]
