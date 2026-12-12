"""プロダクトの中の API（/api/v1/products/{product}/…）。状態（SQLite）と記録（runs/、runner.log）を読むだけで、
グラフは動かさない。書き換える操作（要求定義の対話）は、依頼を inbox に置くだけ（ランナーが拾う）。
"""

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi import Path as PathParam
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from application_creator.adapters import analysis, experiments, git, interviews, products
from application_creator.adapters.state import StateStore
from application_creator.core.evaluation import MIN_KAPPA, MIN_RATED, ExperimentResults, HumanRating, HumanScores
from application_creator.core.interview import INTERVIEW_ID, InboxItem
from application_creator.core.liveness import alive
from application_creator.core.products import PRODUCT_NAME, ProductInfo
from application_creator.core.schedule import blocked
from application_creator.core.telemetry import NULL_TELEMETRY, TelemetrySink, VersionStamp, format_traceparent
from application_creator.core.trace import Span, new_span_id, new_trace_id
from application_creator.server import schemas as s
from application_creator.server.auth import authorize
from application_creator.server.keys import Scope
from application_creator.server.problems import ApiError

MAX_PARALLEL = 2
LOG_CHUNK = 256 * 1024
log = logging.getLogger("application_creator.server")

# 一覧の区切り（docs/api.md#rules）
Cursor = Annotated[
    str | None, Query(pattern=r"^[0-9]{1,9}$", description="前の答えの next_cursor。最初のページでは付けない")
]
Limit = Annotated[int, Query(ge=1, le=200, description="1 ページの数（1〜200）")]
ProductName = Annotated[str, PathParam(pattern=PRODUCT_NAME, description="アプリの名前")]


TAGS = {
    "service": "サーバーと fleet が生きているか",
    "products": "アプリの一覧・作る・取り込む・止める",
    "state": "いま動いているもの・実行・ランナーのログ",
    "work": "タスク・確認待ち・失敗・機能・改善項目",
    "interviews": "要求定義の対話",
    "observe": "トレース・メトリクス・品質と費用・評価",
    "config": "設定の直しの案・採用・本番の設定",
    "keys": "入口ごとの鍵を作る・並べる・取り消す",
}


def requirements(*ids: str, tag: str, scope: Scope | None = "read") -> dict[str, Any]:
    """操作が満たす要件の番号（docs/requirements.md#fr。OpenAPI の x-requirements）、まとまり（TAGS）、鍵の範囲。

    scope が None の操作は、鍵が要らない（health と session だけ）。
    """
    if tag not in TAGS:
        raise ValueError(f"知らないまとまり：{tag}")
    extra: dict[str, Any] = {"x-requirements": list(ids), "x-scope": scope or "public"}
    deps = [] if scope is None else [Depends(authorize(scope))]
    return {"openapi_extra": extra, "tags": [tag], "dependencies": deps}


def paged[P: s.Page[Any]](model: type[P], items: Sequence[Any], cursor: str | None, limit: int) -> P:
    start = int(cursor or 0)
    end = start + limit
    return model.model_validate(
        {"items": list(items[start:end]), "next_cursor": str(end) if end < len(items) else None}
    )


@dataclass(frozen=True)
class ProductHome:
    """API から見たアプリ 1 つ：登録した情報、状態の置き場所、状態。

    observed は観測の記録の中で、このアプリを表す名前（None ならすべて。1 つだけ見る形のとき）。
    """

    info: ProductInfo
    home: Path
    store: StateStore
    observed: str | None


class Registry:
    """登録したアプリ（<root>/products/）を、名前から引く。状態（SQLite）の接続はアプリごとに 1 つ持ち続ける。"""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._stores: dict[str, StateStore] = {}

    def listed(self) -> list[ProductInfo]:
        return products.listed(self.root)

    def home_of(self, product: str) -> Path:
        return products.home_of(self.root, product)

    def find(self, product: str) -> ProductInfo | None:
        return products.find(self.root, product)

    def observed(self, product: str) -> str | None:
        return product

    def store(self, product: str) -> StateStore:
        if product not in self._stores:
            home = self.home_of(product)
            home.mkdir(parents=True, exist_ok=True)
            self._stores[product] = StateStore(home / "state.db")
        return self._stores[product]

    def existing_store(self, product: str) -> StateStore | None:
        """状態があれば、その接続（まだ動いていないアプリの状態を、一覧を読むためだけに作らない）。"""
        has_state = product in self._stores or (self.home_of(product) / "state.db").exists()
        return self.store(product) if has_state else None

    def save(self, info: ProductInfo) -> None:
        """登録した情報（product.json）を書き直す。ランナーは次に入口を見るときに読み直す。"""
        products.register(self.root, info)

    def get(self, product: str) -> ProductHome:
        info = self.find(product)
        if info is None:
            raise ApiError(404, f"{product} というアプリは無い")
        return ProductHome(
            info=info, home=self.home_of(product), store=self.store(product), observed=self.observed(product)
        )


class SingleHome(Registry):
    """1 つだけ見る形（serve --home）：状態の置き場所 1 つを、名前 name のアプリとして見せる。

    観測の記録（<home>/telemetry）は、そのアプリのものだけと見なす（名前で絞らない）。
    """

    def __init__(self, home: Path, name: str = "local", title: str = "このアプリ") -> None:
        super().__init__(home)
        self.home = home
        self.info = ProductInfo(name=name, title=title, repo_url=None, created_at=0)

    def listed(self) -> list[ProductInfo]:
        return [self.info]

    def home_of(self, product: str) -> Path:
        return self.home

    def find(self, product: str) -> ProductInfo | None:
        return self.info if product == self.info.name else None

    def observed(self, product: str) -> str | None:
        return None

    def save(self, info: ProductInfo) -> None:
        raise ApiError(409, "1 つだけ見る形（serve --home）には product.json が無いので、設定を変えられない")


def product_row(root: Path, info: ProductInfo, store: StateStore | None) -> dict[str, Any]:
    tasks = store.tasks() if store is not None else []
    paused = products.paused(root, info.name)
    return {
        **info.model_dump(),
        "tasks": len(tasks),
        "done": sum(t.status == "done" for t in tasks),
        "running": sum(t.status == "running" for t in tasks),
        "waiting": sum(t.status in ("waiting_human", "waiting_input") for t in tasks),
        "paused": paused.model_dump() if paused else None,
    }


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            out.append({"type": "unreadable", "line": line})
    return out


def _summary(runs_dir: Path, run_id: str) -> str:
    record = runs_dir / run_id / "record.json"
    if not record.exists():
        return ""
    return str(json.loads(record.read_text(encoding="utf-8")).get("summary", ""))[:2000]


def _repo_path(home: Path) -> Path | None:
    """プロダクトのリポジトリ：ランナーが残した起こし方（runner.json）の --repo。"""
    try:
        argv = json.loads((home / "runner.json").read_text(encoding="utf-8"))["argv"]
        return Path(argv[argv.index("--repo") + 1])
    except (OSError, ValueError, KeyError, IndexError):
        return None


def repo_url(home: Path) -> str | None:
    """PR へのリンクのため：プロダクトのリポジトリの origin から、GitHub の URL を出す。"""
    repo = _repo_path(home)
    if repo is None:
        return None
    url = git.remote_url(repo, "origin")
    if not url:
        return None
    url = url.removesuffix(".git")
    if url.startswith("git@github.com:"):
        url = "https://github.com/" + url.removeprefix("git@github.com:")
    return url if url.startswith("https://github.com/") else None


FEATURE_PAGES = [
    ("request", "要求書"),
    ("requirements", "要件定義書"),
    ("basic-design", "基本設計書"),
    ("tasks", "タスク一覧"),
]
SITE_PAGE = re.compile(r"^(?:([A-Za-z0-9][A-Za-z0-9-]*)/[a-z-]+\.html|tasks/([A-Za-z0-9][A-Za-z0-9-]*)\.html)$")


def site_page(home: Path, path: str) -> bytes | None:
    """設計物の HTML（docs/baton/site/ の下）を読む。作業ツリー（まだ main に入っていない）→ main の順。

    読めるのは決まった形の名前だけ（機能のページとタスクの詳細設計のページ）。ほかのファイルは読まない。
    """
    found = SITE_PAGE.match(path)
    if found is None:
        return None
    owner = found.group(1) or found.group(2)
    local = home / "work" / owner / "docs" / "baton" / "site" / path
    if local.is_file():
        return local.read_bytes()
    repo = _repo_path(home)
    if repo is None or not repo.exists():
        return None
    for ref in ("origin/main", "main"):
        if (data := git.show_file(repo, ref, f"docs/baton/site/{path}")) is not None:
            return data
    return None


def operation_span(telemetry: TelemetrySink, name: str, product: str) -> str:
    """サーバーの操作 1 つのスパンを観測に送り、ランナーに渡す traceparent を返す（観測の設計の文脈の引き継ぎ）。

    サーバーは依頼を置くだけなので、スパンは短い。ランナーの仕事は、このスパンの子として続く。
    """
    now = time.time_ns()
    span = Span(
        trace_id=new_trace_id(),
        span_id=new_span_id(),
        parent_span_id=None,
        name=name,
        start_ns=now,
        end_ns=now,
        status="ok",
    )
    try:
        telemetry.span(span, VersionStamp(product=product))
    except Exception:  # 観測が落ちても、操作は止めない
        log.exception("観測にスパンを送れなかった（%s）", name)
    return format_traceparent(span.trace_id, span.span_id)


# 依存：アプリ・置き場所・観測の口は、アプリ（FastAPI）の state から引く


def product_home(request: Request, product: ProductName) -> ProductHome:
    registry: Registry = request.app.state.registry
    return registry.get(product)


def app_registry(request: Request) -> Registry:
    registry: Registry = request.app.state.registry
    return registry


def app_root(request: Request) -> Path:
    root: Path = request.app.state.registry.root
    return root


def app_telemetry(request: Request) -> TelemetrySink:
    sink: TelemetrySink = getattr(request.app.state, "telemetry", NULL_TELEMETRY)
    return sink


Home = Annotated[ProductHome, Depends(product_home)]
Root = Annotated[Path, Depends(app_root)]
Products = Annotated[Registry, Depends(app_registry)]
Telemetry = Annotated[TelemetrySink, Depends(app_telemetry)]
router = APIRouter(prefix="/api/v1")


# 状態（SQLite）と実行の記録（runs/）を読む。


@router.get("/products/{product}/overview", **requirements("FR-24", tag="state"))
def get_overview(p: Home) -> s.Overview:
    """いま動いているもの：タスクの状態・動いている実行・ランナーが生きているか。"""
    tasks = p.store.tasks()
    stuck = set(blocked(tasks))
    out = []
    for t in tasks:
        spec = p.store.task_spec(t.task_id)
        out.append(
            {
                "task_id": t.task_id,
                "status": t.status,
                "next_node": t.next_node,
                "nodes": [n.name for n in spec.nodes],
                "deps": list(t.deps),
                "blocked": t.task_id in stuck,
            }
        )
    beat = p.store.heartbeat()
    return s.Overview.model_validate(
        {
            "tasks": out,
            "running": [asdict(r) for r in p.store.runs() if r.status == "running"],
            "blocked_until": p.store.blocked_until(),
            "blocked_reason": p.store.blocked_reason(),
            "max_parallel": MAX_PARALLEL,
            "runner": {
                "alive": alive(beat[0] if beat else None, time.time()),
                "heartbeat": beat[0] if beat else None,
                "pid": beat[1] if beat else None,
            },
        }
    )


@router.get("/products/{product}/runs", **requirements("FR-24", "FR-25", tag="state"))
def list_runs(p: Home, cursor: Cursor = None, limit: Limit = 50) -> s.RunPage:
    """実行の一覧（新しい順）。"""
    return paged(s.RunPage, [asdict(r) for r in reversed(p.store.runs())], cursor, limit)


@router.get("/products/{product}/runs/{run_id}", **requirements("FR-24", "FR-25", tag="state"))
def get_run(p: Home, run_id: Annotated[str, PathParam(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$")]) -> s.RunDetail:
    """実行 1 つ：記録・役との会話・コンテナのログ。"""
    runs_dir = (p.home / "runs").resolve()
    row = p.store.run(run_id)
    run_dir = (runs_dir / run_id).resolve()
    if row is None or run_dir.parent != runs_dir:
        raise ApiError(404, "その実行は無い")
    record_path = run_dir / "record.json"
    container = run_dir / "container.log"
    return s.RunDetail.model_validate(
        {
            "run": asdict(row),
            "record": json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else None,
            "messages": _read_jsonl(run_dir / "messages.jsonl"),
            "container_log": container.read_text(encoding="utf-8", errors="replace") if container.exists() else "",
        }
    )


@router.get("/products/{product}/traces", **requirements("FR-25", tag="observe"))
def list_traces(p: Home, cursor: Cursor = None, limit: Limit = 50) -> s.TracePage:
    """トレース（仕事の単位ごと）と、そのスパン。"""
    spans = p.store.spans()
    out = []
    for trace_id in dict.fromkeys(x.trace_id for x in spans):
        members = [x for x in spans if x.trace_id == trace_id]
        root = next((x for x in members if x.parent_span_id is None), members[0])
        out.append({"trace_id": trace_id, "name": root.name, "spans": members})
    return paged(s.TracePage, out, cursor, limit)


@router.get("/products/{product}/metrics/roles", **requirements("FR-25", tag="observe"))
def list_role_metrics(p: Home, cursor: Cursor = None, limit: Limit = 50) -> s.RoleMetricsPage:
    """役ごとの数（終わった実行だけ）。"""
    rows = [{"role": role, **m} for role, m in p.store.metrics_by_role().items()]
    return paged(s.RoleMetricsPage, rows, cursor, limit)


@router.get("/products/{product}/metrics/tasks", **requirements("FR-25", tag="observe"))
def list_task_metrics(p: Home, cursor: Cursor = None, limit: Limit = 50) -> s.TaskMetricsPage:
    """タスクごとの数（終わった実行だけ）。"""
    return paged(s.TaskMetricsPage, p.store.metrics_by_task(), cursor, limit)


# タスクの図・確認待ち・失敗・機能・改善項目。


@router.get("/products/{product}", **requirements("FR-23", tag="products"))
def get_product(p: Home, root: Root) -> s.ProductDetail:
    """アプリ 1 つ。repo_url は登録したもの、無ければリポジトリの origin から出す。"""
    row = product_row(root, p.info, p.store)
    row["repo_url"] = row["repo_url"] or repo_url(p.home)
    return s.ProductDetail.model_validate(row)


def _settings(info: ProductInfo) -> s.ProductSettings:
    return s.ProductSettings(title=info.title, dependabot=info.dependabot, daily_limit=info.daily_limit)


@router.get("/products/{product}/settings", **requirements("FR-20", "FR-22", tag="products"))
def get_product_settings(p: Home) -> s.ProductSettings:
    """アプリの設定のうち、人が変えてよいもの（題・Dependabot の PR を扱うか・1 日の上限）。"""
    return _settings(p.info)


@router.patch(
    "/products/{product}/settings",
    responses={409: {"description": "1 つだけ見る形なので、変えられない"}},
    **requirements("FR-20", "FR-22", tag="products", scope="operate"),
)
def update_product_settings(p: Home, body: s.ProductSettingsChange, registry: Products) -> s.ProductSettings:
    """アプリの設定を変える。送った項目だけを変え、product.json に書く。ランナーは次に入口を見るときに読み直す。"""
    changed = p.info.model_copy(update=body.model_dump(exclude_none=True))
    registry.save(ProductInfo.model_validate(changed.model_dump()))
    return _settings(changed)


@router.get("/products/{product}/tasks", **requirements("FR-24", tag="work"))
def list_tasks(p: Home, cursor: Cursor = None, limit: Limit = 50) -> s.TaskItemPage:
    """タスクの図：依存関係、状態、今のノード、ブランチ、PR、試行。要求定義の対話は入れない。"""
    states = p.store.tasks()
    stuck = set(blocked(states))
    out = []
    for t in states:
        spec = p.store.task_spec(t.task_id)
        if spec.nodes[0].kind == "interview":
            continue
        prog = p.store.progress(t.task_id)
        out.append(
            {
                "task_id": t.task_id,
                "title": spec.title,
                "status": t.status,
                "node": spec.nodes[t.next_node].name if t.next_node < len(spec.nodes) else None,
                "deps": list(t.deps),
                "stack_on": spec.stack_on,
                "blocked": t.task_id in stuck,
                "branch": spec.branch(),
                "pr_number": prog.pr_number,
                "issue_number": prog.issue_number,
                "head_sha": prog.head_sha,
                "attempt": prog.attempt,
                "rounds": prog.rounds,
                "reason": prog.reason,
            }
        )
    return paged(s.TaskItemPage, out, cursor, limit)


@router.get("/products/{product}/waiting", **requirements("FR-26", tag="work"))
def list_waiting(p: Home, cursor: Cursor = None, limit: Limit = 50) -> s.WaitingPage:
    """人の確認待ち：止まった理由、最後の失敗の知らせ、残した指摘、最後の実行。"""
    failures = p.store.failures()
    runs = p.store.runs()
    out = []
    for t in p.store.tasks():
        if t.status != "waiting_human":
            continue
        spec = p.store.task_spec(t.task_id)
        prog = p.store.progress(t.task_id)
        last = next((f for f in reversed(failures) if f.task_id == t.task_id), None)
        last_run = next((r for r in reversed(runs) if r.task_id == t.task_id), None)
        out.append(
            {
                "task_id": t.task_id,
                "title": spec.title,
                "node": spec.nodes[t.next_node].name if t.next_node < len(spec.nodes) else None,
                "reason": prog.reason,
                "detail": last.detail if last else "",
                "notes": list(prog.notes),
                "pr_number": prog.pr_number,
                "issue_number": prog.issue_number,
                "last_run_id": last_run.run_id if last_run else None,
            }
        )
    return paged(s.WaitingPage, out, cursor, limit)


@router.get("/products/{product}/failures", **requirements("FR-26", tag="work"))
def list_failures(p: Home, cursor: Cursor = None, limit: Limit = 50) -> s.FailurePage:
    """失敗をタスクとフィンガープリントでまとめる（新しい順）。直ったなら、直した実行も付ける。"""
    runs_dir = p.home / "runs"
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for f in p.store.failures():
        g = groups.setdefault(
            (f.task_id, f.fingerprint),
            {"task_id": f.task_id, "fingerprint": f.fingerprint, "kind": f.kind, "node": f.node, "count": 0},
        )
        g["count"] += 1
        g.setdefault("first_at", f.at)
        g["last_at"] = f.at
        g["detail"] = f.detail
    runs = p.store.runs()
    for g in groups.values():
        fixed = next(
            (r for r in runs if r.task_id == g["task_id"] and r.verdict == "passed" and r.started_at > g["last_at"]),
            None,
        )
        g["fixed_by"] = None if fixed is None else {"run_id": fixed.run_id, "summary": _summary(runs_dir, fixed.run_id)}
    ordered = sorted(groups.values(), key=lambda g: g["last_at"], reverse=True)
    return paged(s.FailurePage, ordered, cursor, limit)


@router.get("/products/{product}/features", **requirements("FR-24", tag="work"))
def list_features(p: Home, cursor: Cursor = None, limit: Limit = 50) -> s.FeaturePage:
    """機能（計画のノードがあるグラフ）と、そのフェーズ・タスクの数・設計物のページ。"""
    states = {t.task_id: t for t in p.store.tasks()}
    out = []
    for task_id, state in states.items():
        spec = p.store.task_spec(task_id)
        if not any(n.kind == "plan" for n in spec.nodes):
            continue
        phases = []
        for i, node in enumerate(spec.nodes):
            done = state.status == "done" or i < state.next_node
            current = not done and i == state.next_node
            phases.append(
                {"name": node.name, "kind": node.kind, "state": "done" if done else "current" if current else "todo"}
            )
        children = [t for tid, t in states.items() if tid.startswith(f"{task_id}-")]
        out.append(
            {
                "feature_id": task_id,
                "title": spec.title,
                "status": state.status,
                "phases": phases,
                "tasks": {"total": len(children), "done": sum(t.status == "done" for t in children)},
                "pages": [
                    {
                        "name": name,
                        "label": label,
                        "available": site_page(p.home, f"{task_id}/{name}.html") is not None,
                    }
                    for name, label in FEATURE_PAGES
                ],
            }
        )
    return paged(s.FeaturePage, out, cursor, limit)


@router.get("/products/{product}/improvements", **requirements("FR-26", tag="work"))
def list_improvements(p: Home, cursor: Cursor = None, limit: Limit = 50) -> s.ImprovementPage:
    """継続的改善の入口の仕分け（新しい順）。改善項目にしたものは、そのタスクの状態も付ける。"""
    status = {t.task_id: t.status for t in p.store.tasks()}
    items = [
        {**asdict(r), "task_status": status.get(r.task_id) if r.task_id else None}
        for r in reversed(p.store.improvements())
    ]
    return paged(s.ImprovementPage, items, cursor, limit)


InterviewId = Annotated[str, PathParam(pattern=INTERVIEW_ID, description="対話の番号（I001 など）")]


# 要求定義の対話。サーバーは状態を書かず、発言と「始める」を inbox に置くだけ（ランナーが拾う）。


def known(p: ProductHome, iid: str) -> None:
    if p.store.interview(iid) is None and not any(i.interview_id == iid for i in interviews.pending(p.home)):
        raise ApiError(404, "その対話は無い")


def draft(p: ProductHome, iid: str) -> str | None:
    path = p.home / "interviews" / iid / "request.md"
    return path.read_text(encoding="utf-8") if path.exists() else None


def status(p: ProductHome, iid: str) -> str:
    if p.store.interview(iid) is None or any(
        i.interview_id == iid and i.kind == "message" for i in interviews.pending(p.home)
    ):
        return "waiting_runner"  # ランナーがまだ拾っていない
    return p.store.task_state(iid).status


@router.get("/products/{product}/interviews", **requirements("FR-03", tag="interviews"))
def list_interviews(p: Home, cursor: Cursor = None, limit: Limit = 50) -> s.InterviewSummaryPage:
    """要求定義の対話の一覧（新しい順）。ランナーがまだ拾っていないものも入れる。"""
    out = {
        row.interview_id: {
            "interview_id": row.interview_id,
            "title": row.title,
            "ready": row.ready,
            "feature_id": row.feature_id,
        }
        for row in p.store.interviews()
    }
    for item in interviews.pending(p.home):
        out.setdefault(
            item.interview_id,
            {"interview_id": item.interview_id, "title": item.title, "ready": False, "feature_id": None},
        )
    for iid, row in out.items():
        row["status"] = status(p, iid)
    rows = [out[iid] for iid in sorted(out, reverse=True)]
    return paged(s.InterviewSummaryPage, rows, cursor, limit)


@router.get("/products/{product}/interviews/{interview_id}", **requirements("FR-03", tag="interviews"))
def get_interview(p: Home, interview_id: InterviewId) -> s.InterviewDetail:
    """対話 1 つ：発言・まだ拾われていない発言・要求書の下書き。"""
    known(p, interview_id)
    row = p.store.interview(interview_id)
    waiting = [i for i in interviews.pending(p.home) if i.interview_id == interview_id]
    return s.InterviewDetail.model_validate(
        {
            "interview_id": interview_id,
            "title": row.title if row else next((i.title for i in waiting if i.title), interview_id),
            "status": status(p, interview_id),
            "ready": row.ready if row else False,
            "feature_id": row.feature_id if row else None,
            "messages": [asdict(m) for m in p.store.interview_messages(interview_id)],
            "pending": [i.text for i in waiting if i.kind == "message"],
            "starting": any(i.kind == "start" for i in waiting),
            "draft": draft(p, interview_id),
        }
    )


@router.post(
    "/products/{product}/interviews",
    status_code=201,
    **requirements("FR-03", tag="interviews", scope="operate"),
)
def create_interview(p: Home, body: s.NewInterview, telemetry: Telemetry) -> s.InterviewCreated:
    """新しい対話を始める（最初の発言を置く）。"""
    ids = [r.interview_id for r in p.store.interviews()] + [i.interview_id for i in interviews.pending(p.home)]
    number = max((int(i[1:]) for i in ids), default=0) + 1
    iid = f"I{number:03d}"
    context = operation_span(telemetry, "interview message", p.info.name)
    item = InboxItem(interview_id=iid, kind="message", text=body.text, title=body.title, traceparent=context)
    interviews.post(p.home, item)
    return s.InterviewCreated(interview_id=iid)


@router.post(
    "/products/{product}/interviews/{interview_id}/messages",
    status_code=202,
    responses={409: {"description": "この対話は、もう機能を始めた"}},
    **requirements("FR-03", tag="interviews", scope="operate"),
)
def post_interview_message(p: Home, interview_id: InterviewId, body: s.Said, telemetry: Telemetry) -> s.Ok:
    """対話に発言する。"""
    known(p, interview_id)
    row = p.store.interview(interview_id)
    if row is not None and row.feature_id:
        raise ApiError(409, "この対話は、もう機能を始めた")
    context = operation_span(telemetry, "interview message", p.info.name)
    interviews.post(p.home, InboxItem(interview_id=interview_id, kind="message", text=body.text, traceparent=context))
    return s.Ok(ok=True)


@router.post(
    "/products/{product}/interviews/{interview_id}/start",
    status_code=202,
    responses={409: {"description": "要求書の下書きがまだ無いか、もう始めた"}},
    **requirements("FR-03", tag="interviews", scope="operate"),
)
def start_interview(p: Home, interview_id: InterviewId, body: s.Start, telemetry: Telemetry) -> s.Ok:
    """要求書の下書きから、機能を始める。"""
    known(p, interview_id)
    row = p.store.interview(interview_id)
    if row is None or row.feature_id or draft(p, interview_id) is None:
        raise ApiError(409, "要求書の下書きがまだ無いか、もう始めた")
    context = operation_span(telemetry, "interview start", p.info.name)
    interviews.post(p.home, InboxItem(interview_id=interview_id, kind="start", title=body.title, traceparent=context))
    return s.Ok(ok=True)


# ランナーのログと、変わったことの知らせ。


@router.get("/products/{product}/log", **requirements("FR-24", tag="state"))
def read_runner_log(
    p: Home, offset: Annotated[int, Query(ge=0, le=2**53, description="前の答えの offset")] = 0
) -> s.LogChunk:
    """ランナーのログを offset から最大 256 KiB 読む。offset が大きすぎれば、終わりの近くから読む。"""
    path = p.home / "runner.log"
    if not path.exists():
        return s.LogChunk(text="", offset=0)
    size = path.stat().st_size
    start = offset if offset <= size else max(0, size - LOG_CHUNK)
    with path.open("rb") as f:
        f.seek(start)
        data = f.read(LOG_CHUNK)
    return s.LogChunk(text=data.decode("utf-8", errors="replace"), offset=start + len(data))


@router.get(
    "/products/{product}/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}, "description": "知らせ"}},
    **requirements("FR-24", tag="state"),
)
async def stream_events(p: Home) -> StreamingResponse:
    """状態か記録が変わったら changed を送る（Server-Sent Events。画面はそれを受けて読み直す）。"""
    paths = [p.home / "state.db", p.home / "state.db-wal", p.home / "runner.log"]

    def stamp() -> tuple[float, ...]:
        return tuple(x.stat().st_mtime_ns if x.exists() else 0 for x in paths)

    async def stream() -> AsyncIterator[str]:
        last = stamp()
        yield "event: hello\ndata: {}\n\n"
        ticks = 0
        while True:
            await asyncio.sleep(0.5)
            now = stamp()
            ticks += 1
            if now != last:
                last = now
                yield "event: changed\ndata: {}\n\n"
            elif ticks % 30 == 0:
                yield ": keep-alive\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


# 品質と費用・評価（#114）。Collector のファイル（<root>/telemetry）を DuckDB で読む。
def _slo_report(path: Path) -> s.SloReport | None:
    """fleet が書いた SLO。読めない・形が違う（前の版が書いた）ときは、無いものとして画面を止めない。"""
    if not path.exists():
        return None
    try:
        return s.SloReport.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError):
        log.warning("SLO の記録（%s）を読めなかった", path)
        return None


@router.get("/products/{product}/quality", **requirements("FR-28", "FR-29", tag="observe"))
def get_quality(p: Home, root: Root) -> s.Quality:
    """品質と費用（良くなっているか）。SLO は fleet が 5 分ごとに書く <root>/runs/slo.json（全体の値）。"""
    tasks = {t.task_id for t in p.store.tasks()}
    return s.Quality.model_validate(
        {
            "slo": _slo_report(root / "runs" / "slo.json"),
            **analysis.quality(root / "telemetry", product=p.observed, task_ids=tasks),
        }
    )


@router.get("/products/{product}/evaluation", **requirements("FR-28", tag="observe"))
def get_evaluation(p: Home, root: Root) -> s.Evaluation:
    """評価の枠（どの設定が良いか）：設定のバージョンごとの関門の判定とマージまでの試行の数と、外からの採点
    （評価の実験の、隠した受け入れテストなど。docs/evaluation.md）。"""
    agreement = experiments.agreement(root).model_dump() | {"min_rated": MIN_RATED, "min_kappa": MIN_KAPPA}
    return s.Evaluation.model_validate(
        {"configs": analysis.evaluation(root / "telemetry", product=p.observed), "judge_agreement": agreement}
    )


# 評価の実験と人の採点（docs/evaluation.md の「LLM の採点と人の採点」）。実験はプロダクトを問わないので、
# 置き場所（<root>/experiments/）ごとに 1 つの一覧にする。点は参考で、関門にも自動の判断にも使わない。

ExperimentId = Annotated[str, PathParam(pattern=experiments.EXPERIMENT_ID, description="実験の ID")]


def _experiment(root: Path, experiment_id: str) -> ExperimentResults:
    found = experiments.load(root, experiment_id)
    if found is None:
        raise ApiError(404, f"{experiment_id} という実験は無い")
    return found


@router.get("/experiments", **requirements("FR-28", "FR-31", tag="observe"))
def list_experiments(root: Root, cursor: Cursor = None, limit: Limit = 50) -> s.ExperimentPage:
    """終わった評価の実験（新しい順）と、その回ごとの機械の点・LLM の点・人の点。"""
    rows = []
    for e in experiments.listed(root):
        human = {(r.problem, r.config, r.repeat): r.scores for r in experiments.ratings(root, e.experiment_id)}
        runs = [
            {
                "problem": r.problem,
                "kind": r.kind,
                "config": r.config,
                "config_version": r.config_version,
                "repeat": r.repeat,
                "outcome": r.outcome,
                "hidden_tests": r.scores.hidden_tests,
                "judge": r.judge.model_dump() if r.judge else None,
                "human": h.model_dump() if (h := human.get((r.problem, r.config, r.repeat))) else None,
            }
            for r in e.results
        ]
        rows.append(e.model_dump(include={"experiment_id", "suite", "fake", "started_at", "ended_at", "configs"}))
        rows[-1]["runs"] = runs
    return paged(s.ExperimentPage, rows, cursor, limit)


@router.get(
    "/experiments/{experiment_id}/ratings",
    responses={404: {"description": "その実験は無い"}},
    **requirements("FR-31", tag="observe"),
)
def list_experiment_ratings(
    experiment_id: ExperimentId, root: Root, cursor: Cursor = None, limit: Limit = 50
) -> s.RatingPage:
    """人が付けた点（付けた順）。"""
    _experiment(root, experiment_id)
    rows = [r.model_dump() for r in experiments.ratings(root, experiment_id)]
    return paged(s.RatingPage, rows, cursor, limit)


@router.post(
    "/experiments/{experiment_id}/ratings",
    status_code=201,
    responses={404: {"description": "その実験か、その回（問題・設定・くり返し）が無い"}},
    **requirements("FR-31", tag="observe", scope="operate"),
)
def rate_experiment_run(experiment_id: ExperimentId, body: s.NewRating, root: Root) -> s.Rating:
    """実験の回 1 つに、人が点を付ける（LLM の採点役と同じ観点、1〜5）。同じ回の点は置き換える。"""
    _experiment(root, experiment_id)
    rating = HumanRating(
        problem=body.problem,
        config=body.config,
        repeat=body.repeat,
        scores=HumanScores(
            requirements_fit=body.requirements_fit,
            readability=body.readability,
            design_consistency=body.design_consistency,
        ),
        rated_at=time.time(),
    )
    try:
        saved = experiments.rate(root, experiment_id, rating)
    except experiments.UnknownRun as exc:
        raise ApiError(404, str(exc)) from exc
    return s.Rating.model_validate(saved.model_dump())
