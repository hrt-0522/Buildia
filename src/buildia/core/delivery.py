"""配達の形（M23 #250、ADR 0067）：作ったアプリを、すぐ URL で開けるように置く。

- 配達 1 つ（`Deployment`）＝アプリのコンテナ 1 つ。main の配達は `<プロダクト>`、PR ごとの試しは
  `<プロダクト>-pr<番号>`
- Caddy 1 つが、名前（`<名前>.<ドメイン>`）で道を分ける。設定は台帳（`Ledger`）から毎回まるごと作り直す
- 既定で鍵：ブラウザは Basic 認証（利用者は `buildia`、合言葉は鍵）、プログラム（MCP など）は
  `Authorization: Bearer <鍵>`。鍵はアプリに渡さない。公開（鍵なし）は人の操作だけ
- 柵：置ける数、コンテナごとのメモリと CPU

載せ先に依らない形だけをここに置く。イメージを作る・コンテナを起こす・Caddy に読ませるのは adapters。
"""

import base64
import html
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from pydantic import Field

from buildia.core.models import Model

if TYPE_CHECKING:
    from buildia.core.profiles import ProfileDeploy

NAME_PATTERN = r"^[a-z][a-z0-9-]{0,62}$"
BASIC_USER = "buildia"
APP_NETWORK = "buildia-apps"
CADDY_CONTAINER = "buildia-caddy"
CADDY_ADMIN = "localhost:2019"  # コンテナの中だけ。外には出さない
NOT_FOUND = "そのアプリはありません"


class DeliveryError(RuntimeError):
    """配達できなかった（イメージを作れない・起きない・置ける数を超える など）。"""


@dataclass(frozen=True)
class Delivered:
    name: str
    url: str
    token: str = ""  # 鍵（ブラウザは Basic 認証の合言葉、プログラムは Bearer）。人に見せる場所でだけ使う


class Deliverer(Protocol):
    """配達先（手元は adapters.delivery.DockerDelivery）。ランナーは、これだけを使う。"""

    def deliver(
        self, product: str, source: Path, deploy: "ProfileDeploy", commit: str, pr: int | None = None
    ) -> Delivered: ...

    def remove(self, name: str) -> None: ...


class Limits(Model):
    """柵。1 台に置くので、数と大きさを絞る。"""

    max_apps: int = Field(default=10, ge=1, description="同時に置ける配達の数（main と PR の試しを合わせて）")
    memory_mb: int = Field(default=256, ge=32, description="コンテナ 1 つのメモリの上限")
    cpus: float = Field(default=0.5, gt=0, description="コンテナ 1 つの CPU の上限")


class Deployment(Model):
    name: str = Field(pattern=NAME_PATTERN, description="URL の名前（DNS の 1 段）。main は製品名、PR は <製品>-pr<N>")
    product: str = Field(min_length=1)
    pr: int | None = Field(default=None, ge=1, description="PR ごとの試しなら PR の番号")
    image: str = Field(min_length=1, description="動かすイメージ（コミットごとのタグ）")
    port: int = Field(ge=1, le=65535, description="アプリがコンテナの中で待ち受けるポート")
    token: str = Field(min_length=1, description="鍵。Bearer と Basic 認証の合言葉に使う")
    basic_hash: str = Field(min_length=1, description="鍵の bcrypt（Caddy の Basic 認証が読む）")
    public: bool = Field(default=False, description="鍵なしで開ける。人の操作だけで true にする")
    mcp_path: str | None = Field(default=None, pattern=r"^/", description="MCP サーバーなら、その道（例：/mcp）")


class Portal(Model):
    """入口のページ（`<ドメイン>` そのもの）の鍵。どの鍵つきのアプリにも効く（持ち主 1 人のための合鍵）。"""

    token: str = Field(min_length=1)
    basic_hash: str = Field(min_length=1)


class Ledger(Model):
    """配達の台帳。Caddy の設定とコンテナは、これに合わせる。"""

    deployments: list[Deployment] = Field(default_factory=list)
    portal: Portal | None = None

    def get(self, name: str) -> Deployment | None:
        return next((d for d in self.deployments if d.name == name), None)

    def put(self, deployment: Deployment) -> "Ledger":
        """同じ名前があれば置き換える（場所は変えない）。無ければ後ろに足す。"""
        if self.get(deployment.name) is None:
            return self.model_copy(update={"deployments": [*self.deployments, deployment]})
        changed = [deployment if d.name == deployment.name else d for d in self.deployments]
        return self.model_copy(update={"deployments": changed})

    def remove(self, name: str) -> "Ledger":
        return self.model_copy(update={"deployments": [d for d in self.deployments if d.name != name]})


def deployment_name(product: str, pr: int | None) -> str:
    return product if pr is None else f"{product}-pr{pr}"


def app_container(name: str) -> str:
    return f"buildia-app-{name}"


def url(name: str, domain: str, port: int, https: bool = False) -> str:
    return portal_url(f"{name}.{domain}", port, https)


def portal_url(domain: str, port: int, https: bool = False) -> str:
    """入口のページの URL（`<ドメイン>` そのもの）。"""
    scheme = "https" if https else "http"
    default = 443 if https else 80
    return f"{scheme}://{domain}" + ("" if port == default else f":{port}")


def placement_problems(ledger: Ledger, deployment: Deployment, limits: Limits) -> list[str]:
    """置く前の確かめ。同じ名前は置き換えなので、数に入れない。"""
    others = [d for d in ledger.deployments if d.name != deployment.name]
    if len(others) + 1 > limits.max_apps:
        return [f"置ける数（{limits.max_apps}）を超える。使わない配達を消す"]
    return []


def _proxy(deployment: Deployment) -> dict[str, Any]:
    return {
        "handler": "reverse_proxy",
        "upstreams": [{"dial": f"{app_container(deployment.name)}:{deployment.port}"}],
        "headers": {"request": {"delete": ["Authorization"]}},  # 鍵をアプリに渡さない
    }


def _locked(host: str, keys: list[tuple[str, str]], handle: dict[str, Any]) -> dict[str, Any]:
    """鍵つきの道。keys は（鍵, その bcrypt）。初めが道の鍵、続きは合鍵。

    Caddy の Basic 認証は同じ利用者の名前を 2 つ持てない。だから Basic の確かめ（と問い返し）は
    初めの鍵だけにし、どの鍵も Bearer と、決まった形の Basic の頭（`buildia:<鍵>`）の一致で通す。
    """
    headers = [f"Bearer {token}" for token, _ in keys] + [
        "Basic " + base64.b64encode(f"{BASIC_USER}:{token}".encode()).decode() for token, _ in keys
    ]
    direct = {
        "match": [{"header": {"Authorization": [value]}} for value in headers],
        "handle": [handle],
        "terminal": True,
    }
    basic = {
        "handle": [
            {
                "handler": "authentication",
                "providers": {
                    "http_basic": {
                        "accounts": [{"username": BASIC_USER, "password": keys[0][1]}],
                        "hash": {"algorithm": "bcrypt"},
                    }
                },
            },
            handle,
        ]
    }
    return {
        "match": [{"host": [host]}],
        "handle": [{"handler": "subroute", "routes": [direct, basic]}],
        "terminal": True,
    }


def _route(deployment: Deployment, domain: str, portal: Portal | None) -> dict[str, Any]:
    host = f"{deployment.name}.{domain}"
    if deployment.public:
        return {"match": [{"host": [host]}], "handle": [_proxy(deployment)], "terminal": True}
    keys = [(deployment.token, deployment.basic_hash)]
    if portal is not None:
        keys.append((portal.token, portal.basic_hash))
    return _locked(host, keys, _proxy(deployment))


def portal_html(deployments: list[Deployment], domain: str, port: int) -> str:
    """入口のページ。配達したアプリへの道だけを並べる（鍵は出さない）。"""
    rows = "".join(
        f'<li><a href="{html.escape(url(d.name, domain, port))}">{html.escape(d.name)}</a>'
        f"{' （PR #' + str(d.pr) + '）' if d.pr else ''}{' （公開）' if d.public else ''}</li>"
        for d in deployments
    )
    body = f"<ul>{rows}</ul>" if rows else "<p>まだ配達したアプリはありません。</p>"
    return (
        '<!doctype html><html lang="ja"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Buildia のアプリ</title>"
        '<body style="font-family: system-ui, sans-serif; max-width: 40rem; margin: 2rem auto; padding: 0 1rem">'
        f"<h1>Buildia のアプリ</h1>{body}</body></html>"
    )


def mcp_command(deployment: Deployment, app_url: str) -> str | None:
    """Claude Code から MCP サーバーにつなぐ 1 行。MCP サーバーでなければ None。"""
    if deployment.mcp_path is None:
        return None
    return (
        f"claude mcp add --transport http {deployment.name} {app_url}{deployment.mcp_path}"
        f' --header "Authorization: Bearer {deployment.token}"'
    )


def caddy_config(
    deployments: list[Deployment], domain: str, portal: Portal | None = None, port: int = 80
) -> dict[str, Any]:
    """Caddy の設定（JSON）を、台帳からまるごと作る。知らない名前は 404。

    portal があれば、`<ドメイン>` そのものに入口のページを出し、その鍵をどのアプリにも効かせる。
    port は入口のページのリンクに使う（外から見たポート）。
    """
    routes = [_route(d, domain, portal) for d in deployments]
    if portal is not None:
        page = {
            "handler": "static_response",
            "status_code": 200,
            "headers": {"Content-Type": ["text/html; charset=utf-8"]},
            "body": portal_html(deployments, domain, port),
        }
        routes.append(_locked(domain, [(portal.token, portal.basic_hash)], page))
    routes.append({"handle": [{"handler": "static_response", "status_code": 404, "body": NOT_FOUND}]})
    return {
        "admin": {"listen": CADDY_ADMIN},
        "apps": {
            "http": {
                "servers": {
                    "apps": {"listen": [":80"], "automatic_https": {"disable": True}, "routes": routes},
                }
            }
        },
    }
