"""本番の設定からの差分（設定の直しの案と、人が採用した本番の差分。docs/evaluation.md）。

評価の実験（設定を比べる）と、本番のランナー（人が採用した差分を当てる）の両方が使う。採点の点（core.evaluation）とは
分けて置く。ランナーは採点の点を読まない約束なので（import-linter）、ランナーが要るのはこちらだけ。
"""

import copy
from typing import Any, Literal

from pydantic import Field

from application_creator.core.models import Model

FakeVariant = Literal["correct", "sloppy"]


class Limits(Model):
    max_attempts: int | None = Field(default=None, ge=1)
    max_rounds: int | None = Field(default=None, ge=1)


class ConfigDiff(Model):
    """本番の設定からの差分。空なら本番と同じ（baseline）。"""

    models: dict[Literal["default", "research"], str] = Field(
        default_factory=dict, description="モデルの差し替え（default：ふつうの役、research：調査役と起票役）"
    )
    limits: Limits = Field(default_factory=Limits, description="試行と周の上限")
    prompt_additions: dict[str, str] = Field(
        default_factory=dict, description="役の名前（実装役など）ごとに、指示の最後に足す文"
    )


def apply_diff(snapshot: dict[str, Any], diff: ConfigDiff, fake: FakeVariant | None = None) -> dict[str, Any]:
    """本番の設定（roles.config_snapshot()）に差分を当てたもの。設定のバージョンはこれから計算する。

    差分が空で fake も無ければ、本番と同じもの（同じバージョン）を返す。作り物の役で回すときは、台本も
    結果を左右するので入れる（同じ差分で台本が違う設定を、同じものとして数えないように）。
    """
    out = copy.deepcopy(snapshot)
    for key, model in diff.models.items():
        out["models"][key] = model
    for limit, value in diff.limits.model_dump(exclude_none=True).items():
        out["limits"][limit] = value
    if diff.prompt_additions:
        out["prompt_additions"] = dict(sorted(diff.prompt_additions.items()))
    if fake is not None:
        out["fake"] = fake
    return out
