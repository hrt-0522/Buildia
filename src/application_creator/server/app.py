"""Application Creator サーバー：画面と API。状態（SQLite）と記録（runs/、runner.log）を読むだけで、グラフは動かさない。

ランナーを見張って起こし直すのは supervisor（serve のときに別のスレッドで動かす）。
"""

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from application_creator.adapters import analysis, git, interviews, products
from application_creator.adapters.state import StateStore
from application_creator.core.interview import INTERVIEW_ID, InboxItem
from application_creator.core.liveness import alive
from application_creator.core.products import GITHUB_REPO, ProductRequest, name_from_repo
from application_creator.core.schedule import blocked
from application_creator.core.telemetry import NULL_TELEMETRY, TelemetrySink, VersionStamp, format_traceparent
from application_creator.core.trace import Span, new_span_id, new_trace_id

STATIC = Path(__file__).resolve().parent / "static"
MAX_PARALLEL = 2
LOG_CHUNK = 256 * 1024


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


def state_api(home: Path, store: StateStore) -> APIRouter:
    """状態（SQLite）と実行の記録（runs/）を読む API。"""
    api = APIRouter(prefix="/api")
    runs_dir = (home / "runs").resolve()

    @api.get("/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "home": str(home)}

    @api.get("/overview")
    def overview() -> dict[str, Any]:
        tasks = store.tasks()
        stuck = set(blocked(tasks))
        out = []
        for t in tasks:
            spec = store.task_spec(t.task_id)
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
        running = [asdict(r) for r in store.runs() if r.status == "running"]
        beat = store.heartbeat()
        return {
            "tasks": out,
            "running": running,
            "blocked_until": store.blocked_until(),
            "blocked_reason": store.blocked_reason(),
            "max_parallel": MAX_PARALLEL,
            "runner": {
                "alive": alive(beat[0] if beat else None, time.time()),
                "heartbeat": beat[0] if beat else None,
                "pid": beat[1] if beat else None,
            },
        }

    @api.get("/runs")
    def runs() -> list[dict[str, Any]]:
        return [asdict(r) for r in reversed(store.runs())]

    @api.get("/runs/{run_id}")
    def run_detail(run_id: str) -> dict[str, Any]:
        row = store.run(run_id)
        run_dir = (runs_dir / run_id).resolve()
        if row is None or run_dir.parent != runs_dir:
            raise HTTPException(status_code=404, detail="その実行は無い")
        record_path = run_dir / "record.json"
        log = run_dir / "container.log"
        return {
            "run": asdict(row),
            "record": json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else None,
            "messages": _read_jsonl(run_dir / "messages.jsonl"),
            "container_log": log.read_text(encoding="utf-8", errors="replace") if log.exists() else "",
        }

    @api.get("/traces")
    def traces() -> list[dict[str, Any]]:
        spans = store.spans()
        out = []
        for trace_id in dict.fromkeys(s.trace_id for s in spans):
            members = [s.model_dump() for s in spans if s.trace_id == trace_id]
            root = next((s for s in members if s["parent_span_id"] is None), members[0])
            out.append({"trace_id": trace_id, "name": root["name"], "spans": members})
        return out

    @api.get("/metrics")
    def metrics() -> dict[str, dict[str, Any]]:
        return store.metrics_by_role()

    return api


def work_api(home: Path, store: StateStore) -> APIRouter:
    """タスクの図・確認待ち・失敗の画面のための API。"""
    api = APIRouter(prefix="/api")
    runs_dir = (home / "runs").resolve()

    @api.get("/tasks")
    def tasks() -> dict[str, Any]:
        """タスクの図：依存関係、状態、今のノード、ブランチ、PR、試行。"""
        states = store.tasks()
        stuck = set(blocked(states))
        out = []
        for t in states:
            spec = store.task_spec(t.task_id)
            if spec.nodes[0].kind == "interview":
                continue  # 要求定義の対話は、要求定義の画面で見せる
            p = store.progress(t.task_id)
            node = spec.nodes[t.next_node].name if t.next_node < len(spec.nodes) else None
            out.append(
                {
                    "task_id": t.task_id,
                    "title": spec.title,
                    "status": t.status,
                    "node": node,
                    "deps": list(t.deps),
                    "stack_on": spec.stack_on,
                    "blocked": t.task_id in stuck,
                    "branch": spec.branch(),
                    "pr_number": p.pr_number,
                    "issue_number": p.issue_number,
                    "head_sha": p.head_sha,
                    "attempt": p.attempt,
                    "rounds": p.rounds,
                    "reason": p.reason,
                }
            )
        return {"tasks": out, "repo_url": _repo_url(home)}

    @api.get("/waiting")
    def waiting() -> list[dict[str, Any]]:
        """人の確認待ち：止まった理由、最後の失敗の知らせ、残した指摘、最後の実行。"""
        failures = store.failures()
        runs = store.runs()
        out = []
        for t in store.tasks():
            if t.status != "waiting_human":
                continue
            spec = store.task_spec(t.task_id)
            p = store.progress(t.task_id)
            last = next((f for f in reversed(failures) if f.task_id == t.task_id), None)
            last_run = next((r for r in reversed(runs) if r.task_id == t.task_id), None)
            out.append(
                {
                    "task_id": t.task_id,
                    "title": spec.title,
                    "node": spec.nodes[t.next_node].name if t.next_node < len(spec.nodes) else None,
                    "reason": p.reason,
                    "detail": last.detail if last else "",
                    "notes": list(p.notes),
                    "pr_number": p.pr_number,
                    "issue_number": p.issue_number,
                    "last_run_id": last_run.run_id if last_run else None,
                }
            )
        return out

    @api.get("/failures")
    def failures() -> list[dict[str, Any]]:
        """失敗をタスクとフィンガープリントでまとめる。直ったなら、直した実行（その後に初めて合格したもの）も付ける。"""
        groups: dict[tuple[str, str], dict[str, Any]] = {}
        for f in store.failures():
            g = groups.setdefault(
                (f.task_id, f.fingerprint),
                {"task_id": f.task_id, "fingerprint": f.fingerprint, "kind": f.kind, "node": f.node, "count": 0},
            )
            g["count"] += 1
            g.setdefault("first_at", f.at)
            g["last_at"] = f.at
            g["detail"] = f.detail
        runs = store.runs()
        for g in groups.values():
            fixed = next(
                (
                    r
                    for r in runs
                    if r.task_id == g["task_id"] and r.verdict == "passed" and r.started_at > g["last_at"]
                ),
                None,
            )
            g["fixed_by"] = (
                None if fixed is None else {"run_id": fixed.run_id, "summary": _summary(runs_dir, fixed.run_id)}
            )
        return sorted(groups.values(), key=lambda g: g["last_at"], reverse=True)

    return api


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


def _repo_url(home: Path) -> str | None:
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


def feature_api(home: Path, store: StateStore) -> APIRouter:
    """機能の画面と、メトリクスのタスクごとの数。"""
    api = APIRouter()

    @api.get("/api/features")
    def features() -> list[dict[str, Any]]:
        states = {t.task_id: t for t in store.tasks()}
        out = []
        for task_id, state in states.items():
            spec = store.task_spec(task_id)
            if not any(n.kind == "plan" for n in spec.nodes):
                continue  # 機能のグラフ（計画のノードがあるもの）だけ
            phases = []
            for i, node in enumerate(spec.nodes):
                done = state.status == "done" or i < state.next_node
                current = not done and i == state.next_node
                phases.append(
                    {
                        "name": node.name,
                        "kind": node.kind,
                        "state": "done" if done else "current" if current else "todo",
                    }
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
                            "available": site_page(home, f"{task_id}/{name}.html") is not None,
                        }
                        for name, label in FEATURE_PAGES
                    ],
                }
            )
        return out

    @api.get("/api/improvements")
    def improvements() -> dict[str, Any]:
        """継続的改善の入口の仕分け（基本設計書 11.1 節）。改善項目にしたものは、そのタスクの状態も付ける。"""
        status = {t.task_id: t.status for t in store.tasks()}
        items = [
            {**asdict(r), "task_status": status.get(r.task_id) if r.task_id else None}
            for r in reversed(store.improvements())
        ]
        return {"items": items, "repo_url": _repo_url(home)}

    @api.get("/api/metrics/tasks")
    def metrics_tasks() -> list[dict[str, Any]]:
        return store.metrics_by_task()

    @api.get("/site/{path:path}", include_in_schema=False)
    def site(path: str) -> Response:
        data = site_page(home, path)
        if data is None:
            raise HTTPException(status_code=404, detail="その設計物のページは無い")
        return Response(data, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})

    return api


class Adopt(BaseModel):
    repo: str = Field(pattern=GITHUB_REPO, description="取り込むリポジトリ（owner/名前）")
    title: str = Field(default="", max_length=80)


class NewInterview(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=20_000)


class Said(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)


class Start(BaseModel):
    title: str = Field(default="", max_length=200)


def _operation(telemetry: TelemetrySink, name: str, product: str) -> str:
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
        logging.getLogger("application_creator.server").exception("観測にスパンを送れなかった（%s）", name)
    return format_traceparent(span.trace_id, span.span_id)


def _same_site(request: Request) -> None:
    """ほかのサイトのページからの書き込みを断る（利用枠を使う操作のため）。Origin が無いもの（curl など）は通す。"""
    origin = request.headers.get("origin")
    if origin is not None and urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(status_code=403, detail="ほかのサイトからは書けない")


def interview_api(
    home: Path, store: StateStore, telemetry: TelemetrySink = NULL_TELEMETRY, product: str = ""
) -> APIRouter:
    """要求定義の対話。サーバーは状態を書かず、発言と「始める」を inbox に置くだけ（ランナーが拾う）。"""
    api = APIRouter(prefix="/api/interviews")

    def known(iid: str) -> bool:
        return store.interview(iid) is not None or any(i.interview_id == iid for i in interviews.pending(home))

    def check_id(iid: str) -> None:
        if not re.fullmatch(INTERVIEW_ID, iid) or not known(iid):
            raise HTTPException(status_code=404, detail="その対話は無い")

    def draft(iid: str) -> str | None:
        path = home / "interviews" / iid / "request.md"
        return path.read_text(encoding="utf-8") if path.exists() else None

    def status(iid: str) -> str:
        if store.interview(iid) is None or any(
            i.interview_id == iid and i.kind == "message" for i in interviews.pending(home)
        ):
            return "waiting_runner"  # ランナーがまだ拾っていない
        return store.task_state(iid).status

    @api.get("")
    def listing() -> list[dict[str, Any]]:
        out = {
            row.interview_id: {
                "interview_id": row.interview_id,
                "title": row.title,
                "ready": row.ready,
                "feature_id": row.feature_id,
            }
            for row in store.interviews()
        }
        for item in interviews.pending(home):
            out.setdefault(
                item.interview_id,
                {"interview_id": item.interview_id, "title": item.title, "ready": False, "feature_id": None},
            )
        for iid, row in out.items():
            row["status"] = status(iid)
        return sorted(out.values(), key=lambda r: r["interview_id"], reverse=True)

    @api.get("/{iid}")
    def detail(iid: str) -> dict[str, Any]:
        check_id(iid)
        row = store.interview(iid)
        waiting = [i for i in interviews.pending(home) if i.interview_id == iid]
        return {
            "interview_id": iid,
            "title": row.title if row else next((i.title for i in waiting if i.title), iid),
            "status": status(iid),
            "ready": row.ready if row else False,
            "feature_id": row.feature_id if row else None,
            "messages": [asdict(m) for m in store.interview_messages(iid)],
            "pending": [i.text for i in waiting if i.kind == "message"],
            "starting": any(i.kind == "start" for i in waiting),
            "draft": draft(iid),
        }

    @api.post("")
    def create(body: NewInterview, request: Request) -> dict[str, str]:
        _same_site(request)
        ids = [r.interview_id for r in store.interviews()] + [i.interview_id for i in interviews.pending(home)]
        number = max((int(i[1:]) for i in ids), default=0) + 1
        iid = f"I{number:03d}"
        context = _operation(telemetry, "interview message", product or home.name)
        item = InboxItem(interview_id=iid, kind="message", text=body.text, title=body.title, traceparent=context)
        interviews.post(home, item)
        return {"interview_id": iid}

    @api.post("/{iid}/messages")
    def say(iid: str, body: Said, request: Request) -> dict[str, bool]:
        _same_site(request)
        check_id(iid)
        row = store.interview(iid)
        if row is not None and row.feature_id:
            raise HTTPException(status_code=409, detail="この対話は、もう機能を始めた")
        context = _operation(telemetry, "interview message", product or home.name)
        interviews.post(home, InboxItem(interview_id=iid, kind="message", text=body.text, traceparent=context))
        return {"ok": True}

    @api.post("/{iid}/start")
    def start(iid: str, body: Start, request: Request) -> dict[str, bool]:
        _same_site(request)
        check_id(iid)
        row = store.interview(iid)
        if row is None or row.feature_id or draft(iid) is None:
            raise HTTPException(status_code=409, detail="要求書の下書きがまだ無いか、もう始めた")
        context = _operation(telemetry, "interview start", product or home.name)
        interviews.post(home, InboxItem(interview_id=iid, kind="start", title=body.title, traceparent=context))
        return {"ok": True}

    return api


def stream_api(home: Path) -> APIRouter:
    """ランナーのログと、変わったことの知らせ。"""
    api = APIRouter(prefix="/api")
    log_path = home / "runner.log"

    @api.get("/log")
    def runner_log(offset: int = 0) -> dict[str, Any]:
        if not log_path.exists():
            return {"text": "", "offset": 0}
        size = log_path.stat().st_size
        start = offset if 0 <= offset <= size else max(0, size - LOG_CHUNK)
        with log_path.open("rb") as f:
            f.seek(start)
            data = f.read(LOG_CHUNK)
        return {"text": data.decode("utf-8", errors="replace"), "offset": start + len(data)}

    @api.get("/events")
    async def events() -> StreamingResponse:
        """状態か記録が変わったら changed を送る（画面はそれを受けて読み直す）。"""

        def stamp() -> tuple[float, ...]:
            paths = [home / "state.db", home / "state.db-wal", log_path]
            return tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in paths)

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

    return api


def observe_api(store: StateStore, observe: Path, product: str | None) -> APIRouter:
    """品質と費用・評価の画面のための API（#114）。Collector のファイル（observe）を DuckDB で読む。

    SLO は、fleet が 5 分ごとに書く <observe の親>/runs/slo.json を読む（Application Creator 全体の値）。
    """
    api = APIRouter(prefix="/api")

    @api.get("/quality")
    def quality() -> dict[str, Any]:
        slo_file = observe.parent / "runs" / "slo.json"
        tasks = {t.task_id for t in store.tasks()}
        return {
            "slo": json.loads(slo_file.read_text(encoding="utf-8")) if slo_file.exists() else None,
            **analysis.quality(observe, product=product, task_ids=tasks),
        }

    @api.get("/evaluation")
    def evaluation() -> dict[str, Any]:
        return {"configs": analysis.evaluation(observe, product=product)}

    return api


def create_app(
    home: Path, telemetry: TelemetrySink = NULL_TELEMETRY, product: str = "", observe: Path | None = None
) -> FastAPI:
    """1 つのプロダクトの画面と API。observe は観測のファイルの置き場所（無ければ home/telemetry）。"""
    app = FastAPI(title="Application Creator")
    store = StateStore(home / "state.db")
    app.include_router(observe_api(store, observe or home / "telemetry", product or None))
    app.include_router(state_api(home, store))
    app.include_router(work_api(home, store))
    app.include_router(feature_api(home, store))
    app.include_router(interview_api(home, store, telemetry, product))
    app.include_router(stream_api(home))

    if (STATIC / "assets").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def screen(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(status_code=404)
        index = STATIC / "index.html"
        if not index.exists():
            raise HTTPException(status_code=503, detail="画面がまだ作られていない（ui/ で npm run build）")
        return FileResponse(index, headers={"Cache-Control": "no-store"})

    return app


# 複数のプロダクト（M8、基本設計書 12.2 節）


def products_api(root: Path, telemetry: TelemetrySink = NULL_TELEMETRY) -> APIRouter:
    """アプリの一覧と、新しいアプリの依頼。サーバーは依頼を置くだけ（リポジトリはランナーが作る）。"""
    api = APIRouter(prefix="/api")

    @api.get("/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "home": str(root)}

    @api.get("/products")
    def listed() -> dict[str, Any]:
        rows = []
        for info in products.listed(root):
            db = products.home_of(root, info.name) / "state.db"
            tasks = StateStore(db).tasks() if db.exists() else []
            rows.append(
                {
                    **info.model_dump(),
                    "tasks": len(tasks),
                    "done": sum(t.status == "done" for t in tasks),
                    "running": sum(t.status == "running" for t in tasks),
                    "waiting": sum(t.status in ("waiting_human", "waiting_input") for t in tasks),
                    "paused": state.model_dump() if (state := products.paused(root, info.name)) else None,
                }
            )
        creating = [r.model_dump() for _, r in products.pending(root)]
        beat = products.fleet_heartbeat(root)
        return {"products": rows, "creating": creating, "fleet_alive": alive(beat, time.time())}

    @api.post("/products", status_code=202)
    def create(request: Request, body: ProductRequest) -> dict[str, str]:
        _same_site(request)
        try:
            products.post(
                root, body.model_copy(update={"traceparent": _operation(telemetry, "product create", body.name)})
            )
        except products.ProductExists as exc:
            raise HTTPException(status_code=409, detail=f"{body.name} はもうある") from exc
        return {"name": body.name}

    @api.post("/products/adopt", status_code=202)
    def adopt(request: Request, body: Adopt) -> dict[str, str]:
        """既存のリポジトリを取り込む依頼（11.3 節）。clone と登録はランナーが行う（サーバーは GitHub に触らない）。"""
        _same_site(request)
        name = name_from_repo(body.repo)
        try:
            wanted = ProductRequest(
                name=name,
                title=body.title or body.repo.split("/")[-1],
                adopt=body.repo,
                traceparent=_operation(telemetry, "product adopt", name),
            )
            products.post(root, wanted)
        except products.ProductExists as exc:
            raise HTTPException(status_code=409, detail=f"{name} はもうある") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"name": name}

    def _known(name: str) -> None:
        if products.find(root, name) is None:
            raise HTTPException(status_code=404, detail=f"{name} は無い")

    @api.post("/products/{name}/pause")
    def pause(name: str, request: Request) -> dict[str, bool]:
        """止めるスイッチ（基本設計書 11.5 節）。fleet が次の周でランナーを止める。"""
        _same_site(request)
        _known(name)
        products.pause(root, name, "画面から止めた", time.time())
        return {"paused": True}

    @api.post("/products/{name}/resume")
    def resume(name: str, request: Request) -> dict[str, bool]:
        _same_site(request)
        _known(name)
        products.resume(root, name)
        return {"paused": False}

    return api


class _ProductDispatch:
    """/p/<名前>/… を、そのプロダクトの画面と API（create_app）に渡す。それ以外は一覧の側へ。"""

    def __init__(self, root: Path, outer: FastAPI, telemetry: TelemetrySink = NULL_TELEMETRY) -> None:
        self.root = root
        self.outer = outer
        self.telemetry = telemetry
        self.apps: dict[str, FastAPI] = {}

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "http" and (m := re.match(r"^/p/([a-z0-9-]+)(/.*)?$", scope["path"])):
            name, rest = m.group(1), m.group(2) or "/"
            if products.find(self.root, name) is None:
                await Response(content='{"detail":"そのアプリは無い"}', status_code=404, media_type="application/json")(
                    scope, receive, send
                )
                return
            if name not in self.apps:
                home = products.home_of(self.root, name)
                home.mkdir(parents=True, exist_ok=True)
                self.apps[name] = create_app(home, self.telemetry, name, observe=self.root / "telemetry")
            await self.apps[name](dict(scope, path=rest, raw_path=rest.encode()), receive, send)
            return
        await self.outer(scope, receive, send)


def create_root_app(root: Path, telemetry: TelemetrySink = NULL_TELEMETRY) -> Any:
    """複数のプロダクトを扱う画面（常駐の形）。telemetry は観測の口（サーバーの操作のスパンを送る）。"""
    app = FastAPI(title="Application Creator")
    app.include_router(products_api(root, telemetry))
    if (STATIC / "assets").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def screen(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(status_code=404)
        index = STATIC / "index.html"
        if not index.exists():
            raise HTTPException(status_code=503, detail="画面がまだ作られていない（ui/ で npm run build）")
        return FileResponse(index, headers={"Cache-Control": "no-store"})

    return _ProductDispatch(root, app, telemetry)
