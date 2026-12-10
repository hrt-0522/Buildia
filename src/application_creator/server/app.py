"""Application Creator サーバー：画面と、型付きの API（/api/v1、docs/api.md）。

API は 1 つ。アプリ（プロダクト）の一覧・作る・取り込む・止めるはこのファイル、
アプリの中（/api/v1/products/{product}/…）は product_api.py、設定の直しの案と本番の設定は config_api.py にある。
サーバーは状態と記録を読むだけで、グラフは動かさない。書き換える操作は依頼を inbox に置き、
ランナー（fleet）が拾う。ランナーを見張って起こし直すのは supervisor（serve のときに別のスレッドで動かす）。

画面は /（アプリの一覧）と /p/<名前>/…（アプリごとの画面）。どちらも同じ index.html を返し、画面が /api/v1 を読む。
"""

import time
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from application_creator.adapters import products
from application_creator.core.liveness import alive
from application_creator.core.products import ProductRequest, name_from_repo
from application_creator.core.telemetry import NULL_TELEMETRY, TelemetrySink
from application_creator.server import config_api, launchd, problems
from application_creator.server import schemas as s
from application_creator.server.problems import PROBLEM_JSON, ApiError, problem
from application_creator.server.product_api import (
    TAGS,
    Cursor,
    Home,
    Limit,
    ProductName,
    Products,
    Registry,
    Root,
    SingleHome,
    Telemetry,
    operation_span,
    paged,
    product_row,
    requirements,
    router,
    same_origin,
    site_page,
)

STATIC = Path(__file__).resolve().parent / "static"
API_VERSION = "1.0.0"
API_DESCRIPTION = (
    "Application Creator の API。画面・CLI・これからの MCP は、どれもこの API だけを使う。"
    "決まり（バージョン・型・失敗の形・一覧の区切り・鍵）は docs/api.md にある。"
)


@router.get("/health", **requirements("FR-30", tag="service"))
def health(root: Root) -> s.Health:
    """サーバーが生きているか。"""
    return s.Health(ok=True, instance=launchd.instance_of(root))


@router.get("/fleet", **requirements("FR-23", "FR-14", tag="service"))
def get_fleet(root: Root) -> s.Fleet:
    """fleet（ランナーをまとめて動かすもの）が生きているかと、作っている途中のアプリ。"""
    beat = products.fleet_heartbeat(root)
    return s.Fleet.model_validate(
        {
            "alive": alive(beat, time.time()),
            "heartbeat": beat,
            "creating": [r.model_dump() for _, r in products.pending(root)],
        }
    )


@router.get("/products", **requirements("FR-23", tag="products"))
def list_products(registry: Products, cursor: Cursor = None, limit: Limit = 50) -> s.ProductPage:
    """登録したアプリの一覧と、そのタスクの数。"""
    root = registry.root
    rows = []
    for info in registry.listed():
        rows.append(product_row(root, info, registry.existing_store(info.name)))
    return paged(s.ProductPage, rows, cursor, limit)


@router.post(
    "/products",
    status_code=202,
    dependencies=[Depends(same_origin)],
    responses={409: {"description": "同じ名前のアプリがもうある"}},
    **requirements("FR-01", "FR-23", tag="products"),
)
def create_product(body: s.NewProduct, root: Root, telemetry: Telemetry) -> s.Accepted:
    """新しいアプリを作る依頼を置く。GitHub のリポジトリはランナーが作る（サーバーは GitHub に触らない）。"""
    wanted = ProductRequest(
        name=body.name, title=body.title, traceparent=operation_span(telemetry, "product create", body.name)
    )
    try:
        products.post(root, wanted)
    except products.ProductExists as exc:
        raise ApiError(409, f"{body.name} はもうある") from exc
    return s.Accepted(name=body.name)


@router.post(
    "/adoptions",
    status_code=202,
    dependencies=[Depends(same_origin)],
    responses={409: {"description": "同じ名前のアプリがもうある"}},
    **requirements("FR-02", "FR-23", tag="products"),
)
def adopt_product(body: s.Adoption, root: Root, telemetry: Telemetry) -> s.Accepted:
    """手持ちのリポジトリを取り込む依頼を置く（基本設計書 11.3 節）。clone と登録はランナーが行う。"""
    name = name_from_repo(body.repo)
    try:
        wanted = ProductRequest(
            name=name,
            title=body.title or body.repo.split("/")[-1][:80],
            adopt=body.repo,
            traceparent=operation_span(telemetry, "product adopt", name),
        )
        products.post(root, wanted)
    except products.ProductExists as exc:
        raise ApiError(409, f"{name} はもうある") from exc
    except ValueError as exc:
        raise ApiError(422, str(exc)) from exc
    return s.Accepted(name=name)


@router.post("/products/{product}/pause", dependencies=[Depends(same_origin)], **requirements("FR-21", tag="products"))
def pause_product(p: Home, root: Root) -> s.PauseState:
    """止めるスイッチ（基本設計書 11.5 節）。fleet が次の周でランナーを止める。"""
    products.pause(root, p.info.name, "画面から止めた", time.time())
    return s.PauseState(paused=True)


@router.post("/products/{product}/resume", dependencies=[Depends(same_origin)], **requirements("FR-21", tag="products"))
def resume_product(p: Home, root: Root) -> s.PauseState:
    """止めるスイッチを戻す。"""
    products.resume(root, p.info.name)
    return s.PauseState(paused=False)


def openapi(app: FastAPI) -> dict[str, Any]:
    """OpenAPI の約束を作る。失敗の答えを Problem Details にそろえ、FastAPI の既定の 422 の形を消す。"""
    spec = get_openapi(
        title="Application Creator API",
        version=API_VERSION,
        description=API_DESCRIPTION,
        routes=app.routes,
    )
    spec["servers"] = [{"url": "http://127.0.0.1:8765", "description": "Mac で常駐しているサーバー（ふつうのポート）"}]
    spec["tags"] = [{"name": k, "description": v} for k, v in TAGS.items()]
    spec["paths"] = {k: v for k, v in spec.get("paths", {}).items() if k.startswith("/api/v1/")}
    schemas = spec.setdefault("components", {}).setdefault("schemas", {})
    schemas.pop("HTTPValidationError", None)
    schemas.pop("ValidationError", None)
    schemas["Problem"] = s.Problem.model_json_schema(ref_template="#/components/schemas/{model}")
    ref = {"$ref": "#/components/schemas/Problem"}
    for path, item in spec.get("paths", {}).items():
        for method, op in item.items():
            responses = op.setdefault("responses", {})
            wanted: dict[str, str] = {"500": "サーバーで失敗した"}
            if op.get("parameters") or op.get("requestBody"):
                wanted["422"] = "送った中身が型に合わない"
            if op.get("requestBody"):
                wanted["400"] = "送った中身が JSON として読めない"
            if "{" in path:
                wanted["404"] = "無い"
            if method != "get":
                wanted["403"] = "ほかのサイトからの書き込み"
            for code, text in wanted.items():
                responses.setdefault(code, {"description": text})
            for code, response in responses.items():
                if code.startswith(("4", "5")):
                    response["content"] = {PROBLEM_JSON: {"schema": ref}}
    return spec


def _screen(request: Request) -> Response | None:
    """画面の道（/、/p/<名前>/… など。API の外の GET）には index.html を返す。画面の中の道は画面が決める。"""
    if request.method != "GET" or request.url.path.startswith("/api/"):
        return None
    index = STATIC / "index.html"
    if not index.exists():
        return problem(request, 503, "画面がまだ作られていない（ui/ で npm run build）", "internal")
    return FileResponse(index, headers={"Cache-Control": "no-store"})


def create_root_app(root: Path, telemetry: TelemetrySink = NULL_TELEMETRY) -> FastAPI:
    """Application Creator のサーバー（常駐の形）。root はアプリを置く場所、telemetry は観測の口。"""
    return _create(Registry(root), telemetry)


def create_app(home: Path, telemetry: TelemetrySink = NULL_TELEMETRY, name: str = "local") -> FastAPI:
    """1 つだけ見る形（serve --home）。状態の置き場所 home を、名前 name のアプリとして見せる。"""
    return _create(SingleHome(home, name), telemetry)


def _create(registry: Registry, telemetry: TelemetrySink) -> FastAPI:
    app = FastAPI(
        title="Application Creator API",
        version=API_VERSION,
        docs_url="/api/v1/docs",
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,
        openapi_url="/api/v1/openapi.json",
        generate_unique_id_function=lambda route: route.name,
    )
    app.state.registry = registry
    app.state.telemetry = telemetry
    problems.install(app, page=_screen)
    app.include_router(router)
    app.openapi = lambda: app.openapi_schema or _cache(app)  # type: ignore[method-assign]

    if (STATIC / "assets").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/p/{product}/site/{path:path}", include_in_schema=False)
    def site(p: Home, path: str) -> Response:
        """設計物の HTML（画面から開く）。"""
        data = site_page(p.home, path)
        if data is None:
            raise ApiError(404, "その設計物のページは無い")
        return Response(data, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})

    return app


def _cache(app: FastAPI) -> dict[str, Any]:
    app.openapi_schema = openapi(app)
    return app.openapi_schema


__all__ = ["ProductName", "config_api", "create_app", "create_root_app", "openapi"]
