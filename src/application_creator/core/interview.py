"""要求定義の対話（M6）で受け渡す形。

- 人の発言と「この要求書で始める」は、サーバーが inbox に置き、ランナーが拾う（状態を書くのはランナーだけ）
- 聞き手は、人への返事・要求書の下書き（全文）・調べ物の依頼を、構造化した出力で返す
- 調査役は、調べた結果のメモ（出どころの URL 付き）を返す
"""

from typing import Any, Literal

from pydantic import Field

from application_creator.core.models import Model

INTERVIEW_ID = r"^I[0-9]{3,}$"
MAX_RESEARCH_PER_MESSAGE = 2  # 1 回の人の発言につき、調査役に頼むのは 2 回まで


class InboxItem(Model):
    interview_id: str = Field(pattern=INTERVIEW_ID)
    kind: Literal["message", "start"]
    text: str = Field(default="", max_length=20_000)
    title: str = Field(default="", max_length=200)
    traceparent: str | None = Field(
        default=None, max_length=64, description="観測の文脈（W3C Trace Context）。サーバーの操作のスパン"
    )


class ListenerTurn(Model):
    reply: str = Field(min_length=1, description="人への返事。次に決めたいことを 1〜3 個、短く聞く")
    request: str = Field(min_length=1, description="要求書の下書きの全文（Markdown）。今までの対話をすべて反映する")
    research: list[str] = Field(
        default_factory=list, max_length=3, description="調査役に調べてほしいこと（Web で確かめたい事実）。無ければ空"
    )
    ready: bool = Field(description="要求書が、要件定義を始められるだけ詰まったか")


class ResearchNotes(Model):
    notes: str = Field(min_length=1, description="調べた結果。事実ごとに、出どころの URL を付ける")


LISTENER_SCHEMA: dict[str, Any] = ListenerTurn.model_json_schema()
RESEARCH_SCHEMA: dict[str, Any] = ResearchNotes.model_json_schema()
