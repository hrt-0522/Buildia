"""API の壊す変更の例外の表（api/breaking-changes.json、docs/api.md#rules）。

CI は oasdiff で、向け先の api/openapi.json と比べた壊す変更（level 3 = ERR）を JSON で出す。
ここでは、その中から「この PR で壊すと決めた」と表に書いた行のものだけを除き、残りを返す。

- 行は規則（oasdiff の id）・方法・パスの組でぴったり合うものだけを除く。* や前方一致は無い
- 行は、書いた PR の中でだけ効く（pr が今の PR の番号と同じとき）。マージした後は向け先に入るので、
  行は記録として残る。後の PR で同じ変更がもう一度起きても、その PR の行が無ければ落ちる
- 理由と PR 番号の無い行は読めない（表を読むところで落ちる）
- 警告（level 2）と知らせ（level 1）は数えない（今までの --fail-on ERR と同じ）
"""

from typing import Any, Literal

from pydantic import Field

from application_creator.core.models import Model

ERR = 3
Method = Literal["GET", "PUT", "POST", "DELETE", "OPTIONS", "HEAD", "PATCH", "TRACE"]


class AcceptedBreak(Model):
    """壊すと決めた変更 1 つ。"""

    id: str = Field(min_length=1, pattern=r"^[a-z0-9-]+$", description="oasdiff の規則の id")
    method: Method = Field(description="操作の方法（大文字）")
    path: str = Field(pattern=r"^/[^*\s]*$", description="操作のパス（OpenAPI のとおり。* は書けない）")
    reason: str = Field(min_length=1, pattern=r"\S", description="なぜ壊すのか（使う側への影響と、代わりの手）")
    pr: int = Field(gt=0, description="壊すと決めた PR の番号。その PR の中でだけ効く")


class AcceptedBreaks(Model):
    """api/breaking-changes.json の中身。行は消さない（記録として残す）。"""

    accepted: list[AcceptedBreak] = Field(default_factory=list)


def unaccepted(changes: list[dict[str, Any]], table: AcceptedBreaks, pr: int | None) -> list[dict[str, Any]]:
    """表で認めていない壊す変更（level 3）を、oasdiff の出した順で返す。pr が None なら例外は効かない。"""
    allowed = {(row.id, row.method, row.path) for row in table.accepted if pr is not None and row.pr == pr}
    return [
        c for c in changes if c.get("level") == ERR and (c.get("id"), c.get("operation"), c.get("path")) not in allowed
    ]
