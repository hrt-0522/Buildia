"""プロダクト（基本設計書 4.1・4.2 節、v1.8）：Application Creator が作るソフトウェア 1 つ。

GitHub のリポジトリ 1 つに対応する。

画面から新しく作れて、作ったものを一覧から選んで直せる（要件定義書 v1.8）。名前は GitHub のリポジトリの名前と、
画面の URL（/p/<名前>/）に使うので、小文字・数字・ハイフンだけにする。
"""

from pydantic import Field

from application_creator.core.models import Model

PRODUCT_NAME = r"^[a-z0-9][a-z0-9-]{0,38}[a-z0-9]$"
PRODUCT_FILE = "product.json"


class ProductRequest(Model):
    """新しいプロダクトの依頼。サーバーが <root>/inbox/products/ に置き、ランナーが受け取る。"""

    name: str = Field(pattern=PRODUCT_NAME, description="リポジトリの名前（小文字・数字・ハイフン、2〜40 文字）")
    title: str = Field(min_length=1, max_length=80, description="人が読む題")


class ProductInfo(Model):
    """登録したプロダクト（<root>/products/<名前>/product.json）。"""

    name: str = Field(pattern=PRODUCT_NAME)
    title: str
    repo_url: str | None = Field(description="GitHub のリポジトリの URL")
    created_at: float
