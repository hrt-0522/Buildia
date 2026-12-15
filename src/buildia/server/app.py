"""Buildia サーバー：画面と、型付きの API（/api/v1、docs/api.md）。

API は 1 つ。アプリ（プロダクト）の一覧・作る・取り込む・止めるはこのファイル、
アプリの中（/api/v1/products/{product}/…）は product_api.py、設定の直しの案と本番の設定は config_api.py にある。
サーバーは状態と記録を読むだけで、グラフは動かさない。書き換える操作は依頼を inbox に置き、
ランナー（fleet）が拾う。ランナーを見張って起こし直すのは supervisor（serve のときに別のスレッドで動かす）。

画面は /（アプリの一覧）と /p/<名前>/…（アプリごとの画面）。どちらも同じ index.html を返し、画面が /api/v1 を読む。
"""

import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Request
from fastapi import Path as PathParam
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from buildia.adapters import delivery, products
from buildia.core import telemetry as t
from buildia.core.delivery import BASIC_USER, mcp_command, portal_url, url
from buildia.core.liveness import alive
from buildia.core.products import ProductRequest, name_from_repo
from buildia.core.telemetry import NULL_TELEMETRY, TelemetrySink
from buildia.server import config_api, launchd, problems
from buildia.server import schemas as s
from buildia.server.auth import COOKIE, COOKIE_MAX_AGE_S, authorize, check_origin, key_store
from buildia.server.keys import Key, KeyStore, audit
from buildia.server.problems import PROBLEM_JSON, ApiError, problem
from buildia.server.product_api import (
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
    site_page,
)

STATIC = Path(__file__).resolve().parent / "static"
ICONS = {"favicon.svg": "image/svg+xml", "favicon.ico": "image/x-icon", "apple-touch-icon.png": "image/png"}
log = logging.getLogger("buildia.server")
API_VERSION = "1.0.0"
API_DESCRIPTION = (
    "Buildia の API。画面・CLI・これからの MCP は、どれもこの API だけを使う。"
    "決まり（バージョン・型・失敗の形・一覧の区切り・鍵）は docs/api.md にある。"
)


@router.get("/health", **requirements("FR-30", tag="service", scope=None))
def health(root: Root) -> s.Health:
    """サーバーが生きているか。"""
    return s.Health(ok=True, instance=launchd.instance_of(root))


@router.get("/delivery", **requirements("FR-23", tag="products", scope="operate"))
def get_delivery(root: Root) -> s.Delivery:
    """配達したアプリの URL と鍵、入口のページ、MCP サーバーを Claude Code からつなぐ 1 行（M23）。鍵を返すので
    操作の鍵が要る。"""
    ledger = delivery.read_ledger(root)
    apps = []
    for d in ledger.deployments:
        app_url = url(d.name, delivery.DOMAIN, delivery.HOST_PORT)
        apps.append(
            s.DeliveredApp(
                name=d.name,
                product=d.product,
                pr=d.pr,
                url=app_url,
                token=d.token,
                public=d.public,
                mcp_command=mcp_command(d, app_url),
            )
        )
    return s.Delivery(
        portal_url=portal_url(delivery.DOMAIN, delivery.HOST_PORT) if ledger.portal else None,
        user=BASIC_USER,
        token=ledger.portal.token if ledger.portal else None,
        apps=apps,
    )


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
    responses={409: {"description": "同じ名前のアプリがもうある"}},
    **requirements("FR-01", "FR-23", tag="products", scope="operate"),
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
    responses={409: {"description": "同じ名前のアプリがもうある"}},
    **requirements("FR-02", "FR-23", tag="products", scope="operate"),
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


@router.post("/products/{product}/pause", **requirements("FR-21", tag="products", scope="operate"))
def pause_product(p: Home, root: Root) -> s.PauseState:
    """止めるスイッチ（基本設計書 11.5 節）。fleet が次の周でランナーを止める。"""
    products.pause(root, p.info.name, "画面から止めた", time.time())
    return s.PauseState(paused=True)


@router.post("/products/{product}/resume", **requirements("FR-21", tag="products", scope="operate"))
def resume_product(p: Home, root: Root) -> s.PauseState:
    """止めるスイッチを戻す。"""
    products.resume(root, p.info.name)
    return s.PauseState(paused=False)


# ログイン（画面）：鍵をクッキーに替える。docs/api.md#keys


@router.post(
    "/session",
    responses={401: {"description": "鍵が違う"}},
    **requirements("FR-30", tag="service", scope=None),
)
def create_session(body: s.Login, request: Request, response: Response) -> s.Session:
    """鍵を HttpOnly・SameSite=Strict のクッキーに替える（画面のログイン。/login#<鍵> のページが呼ぶ）。"""
    if request.headers.get("origin") is not None:
        check_origin(request)
    key = key_store(request).verify(body.key)
    if key is None or not key.allows("read"):
        raise ApiError(401, "鍵が違うか、取り消されている")
    response.set_cookie(
        COOKIE,
        body.key,
        max_age=COOKIE_MAX_AGE_S,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
        path="/",
    )
    return s.Session(name=key.name, entry=key.entry, scopes=list(key.scopes))


@router.get("/session", **requirements("FR-30", tag="service"))
def get_session(key: Annotated[Key, Depends(authorize("read"))]) -> s.Session:
    """今の鍵の名前・入口・範囲（画面がログインしているかを知る）。"""
    return s.Session(name=key.name, entry=key.entry, scopes=list(key.scopes))


@router.delete("/session", **requirements("FR-30", tag="service", scope=None))
def delete_session(request: Request, response: Response) -> s.Ok:
    """ログアウト：クッキーを消す。"""
    if request.headers.get("origin") is not None:
        check_origin(request)
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
    return s.Ok(ok=True)


# 入口ごとの鍵（admin）。docs/api.md#keys。受け口の CLI（python -m buildia.server keys）と同じことをする

KeyId = Annotated[str, PathParam(pattern=r"^[0-9a-f]{8}$", description="鍵の番号")]


def _key_out(key: Key) -> s.ApiKey:
    return s.ApiKey.model_validate(key.model_dump(exclude={"sha256"}))


@router.get("/keys", **requirements("FR-30", tag="keys", scope="admin"))
def list_keys(request: Request, cursor: Cursor = None, limit: Limit = 50) -> s.ApiKeyPage:
    """鍵の一覧（取り消したものも、新しい順）。鍵そのものとハッシュは出さない。"""
    keys = sorted(key_store(request).listed(), key=lambda k: k.created_at, reverse=True)
    return paged(s.ApiKeyPage, [_key_out(k) for k in keys], cursor, limit)


@router.post("/keys", status_code=201, **requirements("FR-30", tag="keys", scope="admin"))
def create_key(body: s.NewApiKey, request: Request) -> s.ApiKeyCreated:
    """鍵を作る。鍵そのもの（secret）は、この答えでしか見られない。CLI と MCP の鍵を画面から出すため。"""
    secret, key = key_store(request).create(body.name, body.entry, list(body.scopes))
    return s.ApiKeyCreated(key=_key_out(key), secret=secret)


@router.delete(
    "/keys/{key_id}",
    responses={409: {"description": "今使っている鍵は、ここからは取り消せない"}},
    **requirements("FR-30", tag="keys", scope="admin"),
)
def revoke_key(key_id: KeyId, request: Request) -> s.ApiKey:
    """鍵を取り消す。今使っている鍵は取り消せない（取り消すと入れなくなる。受け口の CLI でなら取り消せる）。"""
    store = key_store(request)
    if request.state.key.key_id == key_id:
        raise ApiError(409, "今使っている鍵は、ここからは取り消せない")
    if not store.revoke(key_id):
        raise ApiError(404, f"{key_id} という有効な鍵は無い")
    return _key_out(next(k for k in store.listed() if k.key_id == key_id))


def openapi(app: FastAPI) -> dict[str, Any]:
    """OpenAPI の約束を作る。失敗の答えを Problem Details にそろえ、FastAPI の既定の 422 の形を消す。"""
    spec = get_openapi(
        title="Buildia API",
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
    spec["components"]["securitySchemes"] = {
        "bearer": {"type": "http", "scheme": "bearer", "description": "CLI と道具の鍵（入口ごと）"},
        "cookie": {"type": "apiKey", "in": "cookie", "name": COOKIE, "description": "画面のログインで替えたクッキー"},
    }
    ref = {"$ref": "#/components/schemas/Problem"}
    for path, item in spec.get("paths", {}).items():
        for _method, op in item.items():
            responses = op.setdefault("responses", {})
            wanted: dict[str, str] = {"500": "サーバーで失敗した"}
            if op.get("parameters") or op.get("requestBody"):
                wanted["422"] = "送った中身が型に合わない"
            if op.get("requestBody"):
                wanted["400"] = "送った中身が JSON として読めない"
            if "{" in path:
                wanted["404"] = "無い"
            if op.get("x-scope") == "public":
                op["security"] = []
            else:
                op["security"] = [{"bearer": []}, {"cookie": []}]
                wanted["401"] = "鍵が無いか、違う"
                wanted["403"] = "鍵の範囲が足りないか、ほかのサイトからの書き込み"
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
    """Buildia のサーバー（常駐の形）。root はアプリを置く場所、telemetry は観測の口。"""
    return _create(Registry(root), telemetry)


def create_app(home: Path, telemetry: TelemetrySink = NULL_TELEMETRY, name: str = "local") -> FastAPI:
    """1 つだけ見る形（serve --home）。状態の置き場所 home を、名前 name のアプリとして見せる。"""
    return _create(SingleHome(home, name), telemetry)


def _create(registry: Registry, telemetry: TelemetrySink) -> FastAPI:
    app = FastAPI(
        title="Buildia API",
        version=API_VERSION,
        docs_url="/api/v1/docs",
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,
        openapi_url="/api/v1/openapi.json",
        generate_unique_id_function=lambda route: route.name,
    )
    app.state.registry = registry
    app.state.telemetry = telemetry
    app.state.keys = KeyStore(registry.root)
    problems.install(app, page=_screen)

    @app.middleware("http")
    async def record(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """書き換える操作を、操作の記録（<root>/audit.jsonl）と観測（出来事）に残す。断ったものも残す。"""
        try:
            response = await call_next(request)
        except Exception:
            _audit(request, registry.root, telemetry, 500)
            raise
        _audit(request, registry.root, telemetry, response.status_code)
        return response

    app.include_router(router)
    app.openapi = lambda: app.openapi_schema or _cache(app)  # type: ignore[method-assign]

    if (STATIC / "assets").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    # ファビコン（#184、ADR 0105）。ログインの前でも要るので鍵なしで返す。決まった名前だけ
    for name, media in ICONS.items():

        def icon(name: str = name, media: str = media) -> Response:
            path = STATIC / name
            if not path.exists():
                raise ApiError(404, "画面がまだ作られていない（ui/ で npm run build）")
            return FileResponse(path, media_type=media, headers={"Cache-Control": "public, max-age=86400"})

        app.add_api_route(f"/{name}", icon, methods=["GET"], include_in_schema=False)

    @app.get("/p/{product}/site/{path:path}", include_in_schema=False, dependencies=[Depends(authorize("read"))])
    def site(p: Home, path: str) -> Response:
        """設計物の HTML（画面から開く）。"""
        data = site_page(p.home, path)
        if data is None:
            raise ApiError(404, "その設計物のページは無い")
        return Response(data, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})

    return app


def _audit(request: Request, root: Path, telemetry: TelemetrySink, status: int) -> None:
    if not getattr(request.state, "audit", False):
        return
    key: Key | None = getattr(request.state, "key", None)
    route = request.scope.get("route")
    operation = str(getattr(route, "name", "") or request.url.path)
    product = request.scope.get("path_params", {}).get("product")
    code = None if status < 400 else problems.CODE_OF.get(status, "internal")
    row: dict[str, object] = {
        "at": time.time(),
        "key_id": key.key_id if key else None,
        "key_name": key.name if key else None,
        "entry": key.entry if key else None,
        "operation_id": operation,
        "method": request.method,
        "product": product,
        "status": status,
        "code": code,
    }
    try:
        audit(root, row)
    except OSError:
        log.exception("操作の記録を書けなかった（%s）", operation)
    attrs: dict[str, str | int | float | bool] = {t.API_OPERATION: operation, t.API_STATUS: status}
    if key is not None:
        attrs |= {t.API_KEY_NAME: key.name, t.API_ENTRY: key.entry}
    if code is not None:
        attrs[t.API_ERROR_CODE] = code
    if product:
        attrs[t.PRODUCT] = str(product)
    try:
        telemetry.event(t.API_AUDIT, attrs)
    except Exception:  # 観測が落ちても、操作は止めない
        log.exception("操作の記録を観測に送れなかった（%s）", operation)


def _cache(app: FastAPI) -> dict[str, Any]:
    app.openapi_schema = openapi(app)
    return app.openapi_schema


__all__ = ["ProductName", "config_api", "create_app", "create_root_app", "openapi"]
