"""プロダクト（基本設計書 4.1・4.2 節、v1.8）：Application Creator が作るソフトウェア 1 つ。

GitHub のリポジトリ 1 つに対応する。

画面から新しく作れて、作ったものを一覧から選んで直せる（要件定義書 v1.8）。名前は GitHub のリポジトリの名前と、
画面の URL（/p/<名前>/）に使うので、小文字・数字・ハイフンだけにする。
"""

import re

from pydantic import Field, field_validator

from application_creator.core.models import Model

PRODUCT_NAME = r"^[a-z0-9][a-z0-9-]{0,38}[a-z0-9]$"
MIN_NAME = 2
GITHUB_REPO = r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"
PRODUCT_FILE = "product.json"
PAUSED_FILE = "paused.json"
DAILY_LIMIT = 5


class ProductRequest(Model):
    """新しいプロダクトの依頼。サーバーが <root>/inbox/products/ に置き、ランナーが受け取る。"""

    name: str = Field(pattern=PRODUCT_NAME, description="リポジトリの名前（小文字・数字・ハイフン、2〜40 文字）")
    title: str = Field(min_length=1, max_length=80, description="人が読む題")
    adopt: str | None = Field(
        default=None,
        pattern=GITHUB_REPO,
        description="既存のリポジトリを取り込むなら、その `owner/名前`（v1.9、基本設計書 11.3 節）。無ければ新しく作る",
    )
    traceparent: str | None = Field(
        default=None, max_length=64, description="観測の文脈（W3C Trace Context）。サーバーの操作のスパン"
    )

    @field_validator("adopt")
    @classmethod
    def _no_dot_parts(cls, value: str | None) -> str | None:
        if value is not None and any(part in (".", "..") for part in value.split("/")):
            raise ValueError("リポジトリの名前に . と .. は使えない")
        return value


def name_from_repo(repo: str) -> str:
    """取り込むリポジトリ（owner/名前）から、プロダクトの名前を作る。小文字にし、使えない文字はハイフンにする。"""
    slug = re.sub(r"[^a-z0-9]+", "-", repo.rsplit("/", maxsplit=1)[-1].lower()).strip("-")[:40].strip("-")
    return slug if len(slug) >= MIN_NAME else f"{slug or 'repo'}-app"


class ProductInfo(Model):
    """登録したプロダクト（<root>/products/<名前>/product.json）。"""

    name: str = Field(pattern=PRODUCT_NAME)
    title: str
    repo_url: str | None = Field(description="GitHub のリポジトリの URL")
    created_at: float
    base: str = Field(default="main", description="main にあたるブランチ（取り込んだリポジトリは、その既定のブランチ）")
    adopted: bool = Field(default=False, description="既存のリポジトリを取り込んだものか（v1.9、11.3 節）")
    dependabot: bool = Field(default=True, description="Dependabot の PR を扱うか（取り込んだものは既定で false）")
    daily_limit: int = Field(
        default=DAILY_LIMIT, ge=0, description="24 時間に自動で始める改善項目と Dependabot のマージの数（11.5 節）"
    )


class PausedInfo(Model):
    """止めるスイッチ（<root>/products/<名前>/paused.json。基本設計書 11.5 節）。あれば、自動の仕事を止めている。"""

    reason: str
    at: float
