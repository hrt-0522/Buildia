"""計画：機能 1 つ分のタスクと、その依存関係。タスクはノード（役の実行）を順に通る。

プログラムが検査するので JSON で持ち、形は JSON Schema（schemas/plan.schema.json）で決める。
"""

from typing import Literal

from pydantic import Field, model_validator

from application_creator.core.models import FakeAction, Model, RoleSpec

NodeKind = Literal[
    "agent",
    "review",
    "validate",
    "tests_must_fail",
    "pull_request",
    "ci",
    "sync",
    "merge",
    "plan",
    "interview",
    "research",
    "file",
]

# 役の無いノードを、記録や画面でどう呼ぶか
KIND_NAMES = {
    "validate": "形の検査",
    "tests_must_fail": "テストのゲート",
    "pull_request": "PR",
    "ci": "CI",
    "sync": "main の取り込み",
    "merge": "マージ",
}


class NodeSpec(Model):
    """タスクのグラフのノード 1 つ（基本設計書 5 節の図）。

    - agent：1 つの役が 1 回動く（コンテナ 1 つ）
    - review：レビュー役が読んで、指摘を構造化した出力で返す。「必須」が残れば back_to の役に直させる（2 周まで）
    - validate：設計物の形をプログラムで検査する（check の名前、path のファイル）。落ちたら back_to の役に直させる
    - tests_must_fail：テストが実装の前に落ちることを確かめる（command をコンテナで動かす。品質ゲート）
    - pull_request：push して、Issue と PR を用意する
    - ci：PR の先端のコミットの CI を待つ
    - sync：積む先がマージされるのを待ち、main を取り込む。変わったら back_to（CI）に戻る。
      コンフリクトしたら、role（コンフリクト解消役）が、コンフリクトしたファイルだけを直す
    - merge：CI の合格を確かめてから、そのコミットを指定して squash マージする
    - interview：聞き手（role）が、人の発言に答え、要求書の下書きを直す（要求定義の対話。M6）
    - research：調査役（role）が、聞き手の調べ物の依頼を Web で調べて返す
    - file：起票役（role）が、入口の Issue と CI のログを読んで、改善項目を構造化した出力で返す（M7）
    - plan：オーケストレーター（role）が実行の計画を構造化した出力で返す。ランナーは path のタスク一覧と照らして
      検査し、合えばタスクに展開して状態に足す。合わなければ、問題を渡してやり直させる
    back_to は、そのノードが落ちたときに戻る先のノード（前にあるもの）。
    """

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    kind: NodeKind = "agent"
    role: RoleSpec | None = None
    prompt: str = ""
    fake_script: list[FakeAction] | None = None
    command: str | None = None
    back_to: str | None = None
    blame_to: str | None = Field(
        default=None,
        description="役が「テストが誤り」と返したとき（構造化した出力の status が tests_wrong）に戻る先（戻り道）",
    )
    check: str | None = None
    path: str | None = None
    docs_note: str = Field(
        default="",
        description="pull_request のノード：PR の本文に足す「文書の変更なし：<理由>」の決まった理由。"
        "差分にコードがあり、プロダクトの文書（docs/baton/ を除く docs/）が無いときだけ入れる。"
        "実装役が理由を返したら、そちらを使う（#158）",
    )

    @model_validator(mode="after")
    def _check_kind(self) -> "NodeSpec":
        if self.kind in ("agent", "review", "sync", "plan", "interview", "research", "file") and self.role is None:
            raise ValueError(f"{self.name}：{self.kind} のノードには role が要る")
        if self.kind == "plan" and not self.path:
            raise ValueError(f"{self.name}：plan のノードには path（タスク一覧）が要る")
        if self.kind == "validate" and not (self.check and self.path):
            raise ValueError(f"{self.name}：validate のノードには check と path が要る")
        if self.kind == "tests_must_fail" and not self.command:
            raise ValueError(f"{self.name}：tests_must_fail のノードには command が要る")
        if self.kind in ("review", "validate", "tests_must_fail", "ci", "sync", "merge") and not self.back_to:
            raise ValueError(f"{self.name}：{self.kind} のノードには back_to が要る")
        return self


class TaskSpec(Model):
    task_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]*$")
    title: str = ""
    branch_type: Literal["feature", "fix", "docs", "chore", "refactor", "test"] = "feature"
    deps: list[str] = Field(default_factory=list)
    stack_on: str | None = Field(default=None, description="このタスクのブランチを積む先のタスク（deps のどれか）")
    nodes: list[NodeSpec] = Field(min_length=1)
    max_rounds: int = Field(default=2, ge=1, description="1 試行で、CI のログを渡して直す周の上限")
    max_attempts: int = Field(default=2, ge=1, description="実装の前からやり直す試行の上限")
    aws: bool = Field(default=False, description="AWS を使う。役とテストのゲートのコンテナで AWS Emulator を起動する")
    fail_base: str | None = Field(
        default=None,
        description="結合タスクだけ：この機能の実装が無い状態のコミット。テストが先に落ちることを、"
        "今の main ではなく、ここにテストを重ねて確かめる（ほかのタスクがもう機能を入れているため）",
    )
    exclusive: list[str] = Field(
        default_factory=list, description="並べて動かさないタスク（計画の exclusive。始めるのは、それが終わってから）"
    )
    start_from: str | None = Field(
        default=None, description="このタスクのブランチを始める、origin のブランチ（Dependabot の PR のブランチなど）"
    )
    supersedes: int | None = Field(
        default=None, description="マージしたら閉じる PR の番号（取り込んだ Dependabot の PR。マージはしない）"
    )
    seed: dict[str, str] = Field(
        default_factory=dict,
        description="作業ツリーに置いてコミットするファイル（作業ツリーからの相対パス → 中身）。要求書など",
    )

    @model_validator(mode="after")
    def _check_back_to(self) -> "TaskSpec":
        if self.stack_on is not None and self.stack_on not in self.deps:
            raise ValueError(f"{self.task_id}：stack_on（{self.stack_on}）は deps のどれかにする")
        names = [n.name for n in self.nodes]
        for i, node in enumerate(self.nodes):
            for field, target in (("back_to", node.back_to), ("blame_to", node.blame_to)):
                if target is not None and target not in names[:i]:
                    raise ValueError(f"{self.task_id} の {node.name}：{field}（{target}）は前にあるノードの名前にする")
        return self

    def branch(self) -> str:
        """Conventional Branch：<type>/<タスク ID>"""
        return f"{self.branch_type}/{self.task_id}"

    def role_name(self, index: int) -> str:
        node = self.nodes[index]
        return node.role.name if node.role else KIND_NAMES.get(node.kind, node.kind)

    def index_of(self, name: str) -> int:
        return next(i for i, n in enumerate(self.nodes) if n.name == name)


class Plan(Model):
    plan_id: str
    tasks: list[TaskSpec]
    traceparent: str | None = Field(
        default=None,
        max_length=64,
        description="観測の文脈（W3C Trace Context）。あれば、計画のトレースをその続きにする",
    )

    @model_validator(mode="after")
    def _check_graph(self) -> "Plan":
        ids = [t.task_id for t in self.tasks]
        if dup := sorted({i for i in ids if ids.count(i) > 1}):
            raise ValueError(f"タスクの ID が重複している：{dup}")
        known = set(ids)
        for t in self.tasks:
            if missing := [d for d in t.deps if d not in known]:
                raise ValueError(f"{t.task_id} の依存先が無い：{missing}")
        deps = {t.task_id: t.deps for t in self.tasks}
        state: dict[str, int] = {}  # 0 = 見ている途中、1 = 見終わった

        def visit(task_id: str, path: list[str]) -> None:
            if state.get(task_id) == 1:
                return
            if state.get(task_id) == 0:
                raise ValueError(f"依存関係に輪がある：{' → '.join([*path, task_id])}")
            state[task_id] = 0
            for d in deps[task_id]:
                visit(d, [*path, task_id])
            state[task_id] = 1

        for task_id in ids:
            visit(task_id, [])
        return self
