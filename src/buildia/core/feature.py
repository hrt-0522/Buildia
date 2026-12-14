"""機能のグラフで受け渡す設計物の形（プログラムが検査するので JSON。形は JSON Schema）。

- タスク一覧（要件定義役が出す）：docs/baton/<機能>/tasks.json
- プロダクトの約束（土台役が出す）：docs/baton/project.json。テストのコマンドなど
- レビューの指摘（レビュー役が構造化した出力で返す）
- 実行の計画（オーケストレーターが構造化した出力で返す）。ランナーが依存関係と照らして検査する
"""

import re
from importlib.resources import files
from typing import Any, Literal

from pydantic import Field, model_validator

from buildia.core.models import Model


class TaskItem(Model):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]*$")
    title: str = Field(min_length=1)
    acceptance: list[str] = Field(min_length=1, description="受け入れ条件。テストで確かめられる形で書く")
    deps: list[str] = Field(default_factory=list)
    aws: bool = False
    kind: Literal["task", "integration"] = Field(
        default="task", description="integration は、機能全体の E2E テストを書く結合タスク（最後に 1 つ）"
    )


class TaskList(Model):
    feature_id: str
    tasks: list[TaskItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> "TaskList":
        ids = [t.id for t in self.tasks]
        if dup := sorted({i for i in ids if ids.count(i) > 1}):
            raise ValueError(f"タスクの ID が重複している：{dup}")
        for t in self.tasks:
            if missing := [d for d in t.deps if d not in ids]:
                raise ValueError(f"{t.id} の依存先が無い：{missing}")
        deps = {t.id: t.deps for t in self.tasks}
        seen: dict[str, int] = {}

        def visit(task_id: str, path: list[str]) -> None:
            if seen.get(task_id) == 1:
                return
            if seen.get(task_id) == 0:
                raise ValueError(f"依存関係に輪がある：{' → '.join([*path, task_id])}")
            seen[task_id] = 0
            for d in deps[task_id]:
                visit(d, [*path, task_id])
            seen[task_id] = 1

        for task_id in ids:
            visit(task_id, [])
        integrations = [t for t in self.tasks if t.kind == "integration"]
        if len(integrations) > 1:
            raise ValueError("結合タスクは 1 つだけにする")
        if integrations:
            others = {t.id for t in self.tasks if t.kind != "integration"}
            if lacking := sorted(others - set(integrations[0].deps)):
                raise ValueError(f"結合タスクは、ほかのすべてのタスクに依存する（足りない：{lacking}）")
        return self


class Finding(Model):
    level: Literal["must", "should"] = Field(description="must は直さないと先へ進めない指摘")
    where: str
    what: str


class Findings(Model):
    findings: list[Finding]


FINDINGS_SCHEMA: dict[str, Any] = Findings.model_json_schema()


class ImplementationReport(Model):
    """実装役の答え（構造化した出力）。テストが誤っていて直せないときに、それを伝える道（戻り道）。"""

    status: Literal["implemented", "tests_wrong"] = Field(
        description="implemented：実装した。tests_wrong：テストが要件や設計と食い違っていて、実装では通せない"
    )
    explanation: str = Field(
        min_length=1, description="したこと。tests_wrong なら、どのテストがなぜ誤りかと、直し方の案"
    )
    wrong_tests: list[str] = Field(default_factory=list, description="誤っているテスト（ファイルとテストの名前）")
    docs_unchanged: str = Field(
        default="",
        description="プロダクトの文書（docs/ の下。docs/baton/ を除く）を直さなかったときの理由（1 行）。"
        "ランナーが PR の本文に「文書の変更なし：<理由>」として入れる（コードを変えて文書を直していないときだけ）。"
        "文書を直したら空",
    )


IMPLEMENTATION_SCHEMA: dict[str, Any] = ImplementationReport.model_json_schema()


PROJECT_FILE = "docs/baton/project.json"


class ProjectInfo(Model):
    test_command: str = Field(min_length=1, description="プロダクトのテストを動かすコマンド（リポジトリの根で動かす）")
    setup_command: str = Field(
        default="",
        description="依存を入れるコマンド（例：npm ci、uv sync）。新しい作業ツリーで、書式やテストの前に"
        "ランナーが動かす。何度動かしても結果が同じで、速いもの",
    )
    e2e_command: str = Field(
        default="", description="E2E だけを動かすコマンド。main で定期的に動かす（土台役の検査で必須。M7）"
    )
    bench_command: str = Field(
        default="",
        description="ベンチマークを動かし、基準より悪くなったら 0 以外で終わるコマンド（土台役の検査で必須。M7）",
    )
    contract_command: str = Field(
        default="",
        description="観測（OpenTelemetry）と API の約束のテストだけを動かすコマンド。約束の検査のワークフロー"
        "（baton-contracts）が PR と main で動かす（新しいプロダクトの土台役の検査で必須。M14）",
    )
    uses_ai: bool = Field(
        default=False,
        description="プロダクトが AI のモデル（LLM など）を使うか。基本設計書で決める。true なら評価の土台"
        "（evals/ と回帰のワークフロー baton-evals）が要る（新しいプロダクトの土台役の検査で必須。M16）",
    )
    eval_command: str = Field(
        default="",
        description="評価の問題のセット（evals/suite.json）を解かせて採点し、evals/results.jsonl に "
        "gen_ai.evaluation.result の形で書くコマンド。uses_ai が true なら必須（M16）",
    )
    profile: str = Field(
        default="",
        pattern=r"^$|^[a-z][a-z0-9-]*@v[1-9][0-9]*$",
        description="このプロダクトの型（<名前>@v<版>。M20、ADR 0065）。基本設計役が選び、土台役がそのまま書く。"
        "空は型の前に作ったプロダクトか、取り込んだリポジトリ",
    )
    format_command: str | None = Field(
        default=None,
        description="書式と lint の自動の直しをかけるコマンド（CI の書式の検査が通るように直す）。"
        "直せないエラーが残れば 0 以外で終わる。ランナーが、役のあとに毎回かける",
    )


class Stack(Model):
    task: str = Field(description="積むタスク")
    on: str = Field(description="積む先のタスク（task の依存先のどれか）")


class ExecPlan(Model):
    """オーケストレーターが出す実行の計画（基本設計書 8.1 節）。"""

    order: list[str] = Field(description="タスクを始める順番。すべてのタスクを 1 回ずつ。依存先を先に")
    stacks: list[Stack] = Field(
        default_factory=list, description="どのタスクのブランチの上にどれを積むか（積む先のマージを待たずに始める）"
    )
    exclusive: list[list[str]] = Field(
        default_factory=list,
        description="並べて動かさないタスクの組（同じファイルを触りそうなもの）。組の中では、先のものが main に入るまで"
        "後のものを始めない",
    )
    reason: str = Field(min_length=1, description="この順番と積み方にした理由（短く）")


EXEC_PLAN_SCHEMA: dict[str, Any] = ExecPlan.model_json_schema()


def check_exec_plan(tasks: TaskList, plan: ExecPlan) -> list[str]:
    """計画が依存関係と矛盾していないか。問題の一覧を返す（無ければ空）。"""
    known = {t.id: t for t in tasks.tasks}
    problems = []
    if lacking := [t for t in known if t not in plan.order]:
        problems.append(f"順番に無いタスク：{', '.join(lacking)}")
    if unknown := [t for t in plan.order if t not in known]:
        problems.append(f"タスク一覧に無いタスク：{', '.join(unknown)}")
    if twice := sorted({t for t in plan.order if plan.order.count(t) > 1}):
        problems.append(f"順番に 2 回出てくる：{', '.join(twice)}")
    position = {t: i for i, t in reversed(list(enumerate(plan.order)))}
    for tid in plan.order:
        for dep in known[tid].deps if tid in known else []:
            if dep in position and position[dep] > position[tid]:
                problems.append(f"{tid} は依存先 {dep} より後にする")
    stacked: set[str] = set()
    for s in plan.stacks:
        if s.task not in known:
            problems.append(f"積むタスクが一覧に無い：{s.task}")
            continue
        if s.task in stacked:
            problems.append(f"{s.task} を 2 回積んでいる")
        stacked.add(s.task)
        if s.on not in known[s.task].deps:
            problems.append(f"{s.task} を {s.on} に積めない（依存先ではない）")
    return problems + _check_exclusive(known, plan.exclusive)


def _check_exclusive(known: dict[str, Any], groups: list[list[str]]) -> list[str]:
    problems = []
    for group in groups:
        if unknown := [t for t in group if t not in known]:
            problems.append(f"並べない組のタスクが一覧に無い：{', '.join(unknown)}")
        if len(set(group)) < 2:
            problems.append(f"並べない組には、違うタスクを 2 つ以上書く：{group}")
    return problems


# 土台役のひな形（M7、基本設計書 11.1 節）

SIGNALS_WORKFLOW = ".github/workflows/baton-signals.yml"
CONTRACTS_WORKFLOW = ".github/workflows/baton-contracts.yml"
COLLECTOR_FILE = ".baton/collector.yaml"
DEPENDABOT_FILE = ".github/dependabot.yml"
FILL_MARK = "BATON_FILL"


def signals_template() -> str:
    """定期の E2E とベンチマークのワークフローのひな形。土台役は BATON_FILL の場所だけを埋める。"""
    return (files("buildia.core") / "baton-signals.yml").read_text(encoding="utf-8")


SLO_WORKFLOW = ".github/workflows/baton-slo.yml"


def slo_workflow() -> str:
    """SLO の予算の知らせ（repository_dispatch の slo-burn）から Issue を立てるワークフロー（M14）。そのまま写す。"""
    return (files("buildia.core") / "baton-slo.yml").read_text(encoding="utf-8")


def report_job() -> str:
    """ひな形の、Issue を立てる job。土台役は変えない（ランナーがこの Issue を読む）。"""
    template = signals_template()
    return template[template.index("  report:") :]


# 観測と API の約束の土台（M14、基本設計書 11.6 節）


def contracts_template() -> str:
    """約束のテストと文書の鮮度の検査のワークフローのひな形。土台役は BATON_FILL の場所だけを埋める。"""
    return (files("buildia.core") / "baton-contracts.yml").read_text(encoding="utf-8")


def freshness_job() -> str:
    """ひな形の、文書の鮮度を確かめる job。土台役は変えない（どのプロダクトでも同じ決まりにする）。"""
    template = contracts_template()
    return template[template.index("  freshness:") :]


def contracts_fixed_part() -> str:
    """ひな形の、API の書き方と壊す変更を確かめる job（#156）と、文書の鮮度の job。土台役は変えない。"""
    template = contracts_template()
    return template[template.index("  api:") :]


CODE_EXEMPT = re.compile(r"^(docs/|tests?/|\.github/|\.baton/)|\.md$")


def needs_docs_note(changed: list[str]) -> bool:
    """PR の差分（ファイルの一覧）に、コードの変更があり、プロダクトの文書（docs/ の下。docs/baton/ を除く）の
    変更が無いか。freshness の job と同じ決まり（#158）。ランナーは、このときだけ PR の本文に理由を入れる。
    """
    code = [p for p in changed if p and not CODE_EXEMPT.search(p)]
    docs = [p for p in changed if p.startswith("docs/") and not p.startswith("docs/baton/")]
    return bool(code) and not docs


def collector_template() -> str:
    """OpenTelemetry Collector の設定。Buildia 自身とプロダクトの土台（.baton/collector.yaml）で同じ。"""
    return (files("buildia.core") / "collector.yaml").read_text(encoding="utf-8")
