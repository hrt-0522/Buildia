"""領域の型と計算。外の世界（HTTP・DB・ファイル・時計）に触れない。"""

from pydantic import BaseModel


class Health(BaseModel):
    status: str


def health() -> Health:
    return Health(status="ok")
