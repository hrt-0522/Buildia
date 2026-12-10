"""トレース：OpenTelemetry と同じ形のスパン。外のサービスなしで画面に出し、あとで外の道具にも流せるようにする。"""

import secrets
from typing import Literal

from pydantic import Field

from application_creator.core.models import Model


def new_trace_id() -> str:
    return secrets.token_hex(16)


def new_span_id() -> str:
    return secrets.token_hex(8)


class SpanLink(Model):
    """ほかのトレースのスパンへのリンク（仕事の単位のトレースと、機能のトレースを両方向につなぐ。#136）。"""

    trace_id: str
    span_id: str


class Span(Model):
    trace_id: str
    span_id: str
    parent_span_id: str | None
    name: str
    start_ns: int
    end_ns: int | None = None
    status: Literal["unset", "ok", "error"] = "unset"
    attributes: dict[str, str | int | float | bool] = Field(default_factory=dict)
    links: list[SpanLink] = Field(default_factory=list)
