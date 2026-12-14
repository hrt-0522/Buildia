"""役（エージェント）の定義と、機能のグラフ・標準のタスクのグラフ（基本設計書 5・6 節）。

役ごとに、書いてよい場所・守る場所・使える道具・モデル・指示（同じフォルダの .md）を持つ。
モデルは版を固定した名前で書く。利用枠が足りないときも、下のモデルに落とさない（要件 6 節）。
"""

import hashlib
import json
from importlib.resources import files
from string import Template
from typing import Any

from buildia.core.charter import CHARTER_FILE
from buildia.core.config_diff import ConfigDiff
from buildia.core.design_docs import DESIGN_DOCS
from buildia.core.evaluation import JUDGE_SCHEMA
from buildia.core.feature import (
    DEPENDABOT_FILE,
    EXEC_PLAN_SCHEMA,
    FINDINGS_SCHEMA,
    IMPLEMENTATION_SCHEMA,
    PROJECT_FILE,
    ExecPlan,
    ProjectInfo,
    TaskList,
    collector_template,
    contracts_template,
    signals_template,
    slo_workflow,
)
from buildia.core.improvement import IMPROVEMENT_SCHEMA
from buildia.core.interview import LISTENER_SCHEMA, MAX_RESEARCH_PER_MESSAGE, RESEARCH_SCHEMA
from buildia.core.models import RoleSpec
from buildia.core.plan import NodeSpec, TaskSpec
from buildia.core.product_evals import (
    EVAL_BASELINE,
    EVAL_SUITE,
    EVALS_COMPARE,
    EVALS_WORKFLOW,
    evals_compare_script,
    evals_template,
)
from buildia.core.profiles import (
    CHOICE_FILE,
    PRODUCT_DOCKERFILE,
    PRODUCT_PROFILE_DIR,
    render_catalog,
)

MODEL = "claude-opus-5-5"
RESEARCH_MODEL = "claude-sonnet-5-5"
TOOLS_READ = ["Read", "Glob", "Grep"]


def _read(role: str) -> str:
    return (files("buildia.roles") / f"{role}.md").read_text(encoding="utf-8")


# どの役の指示にも最後に足す約束（セキュリティ設計書 T4、#145）。入口の文に混ざった指示で役を操られないように
UNTRUSTED_INPUT_RULE = _read("_untrusted")


def cloud_session_prompt() -> str:
    """クラウドの予定タスクに置く指示（M19、基本設計書 9.5）。役の中身は指示書の prompt で渡す。"""
    return _read("_cloud_session").rstrip() + "\n\n" + UNTRUSTED_INPUT_RULE


# 型を使わないとき（取り込んだリポジトリ・評価の問題のセット）の、型の段の差し込み（#239）
NO_PROFILE = {"profile_step": "", "profile_file": ""}


def instructions(role: str, **values: str) -> str:
    return Template(_read(role)).substitute({**NO_PROFILE, **values}).rstrip() + "\n\n" + UNTRUSTED_INPUT_RULE


def detail_designer(task_id: str) -> RoleSpec:
    return RoleSpec(
        name="詳細設計役",
        writable=[f"docs/baton/tasks/{task_id}/*"],
        protected=[".github"],
        tools=[*TOOLS_READ, "Write", "Edit"],
        model=MODEL,
    )


def test_writer() -> RoleSpec:
    return RoleSpec(
        name="テスト作成役",
        writable=["tests/*"],
        protected=[".github", "docs/baton", "src"],
        tools=[*TOOLS_READ, "Write", "Edit", "Bash"],
        model=MODEL,
    )


def implementer() -> RoleSpec:
    return RoleSpec(
        name="実装役",
        writable=["*"],
        protected=["tests", ".github", "docs/baton"],
        tools=[*TOOLS_READ, "Write", "Edit", "Bash"],
        model=MODEL,
        max_turns=60,
        output_schema=IMPLEMENTATION_SCHEMA,
    )


def conflict_resolver() -> RoleSpec:
    """書いてよい場所は、ランナーが動かすときにコンフリクトしたファイルにする。"""
    return RoleSpec(
        name="コンフリクト解消役",
        writable=[],
        protected=[".github"],
        tools=[*TOOLS_READ, "Write", "Edit", "Bash"],
        model=MODEL,
    )


def standard_task(
    task_id: str,
    title: str,
    requirement: str,
    test_command: str,
    deps: list[str] | None = None,
    stack_on: str | None = None,
    aws: bool = False,
) -> TaskSpec:
    """詳細設計 → テスト作成 → テストが先に落ちる → 実装 → PR → CI → main の取り込み → マージ。"""
    values = {"task_id": task_id, "title": title, "requirement": requirement, "test_command": test_command}
    return TaskSpec(
        task_id=task_id,
        title=title,
        deps=deps or [],
        stack_on=stack_on,
        aws=aws,
        nodes=[
            NodeSpec(
                name="design",
                role=detail_designer(task_id),
                prompt=instructions("detail_designer", **values) + "\n\n" + PROFILE_RULES,
            ),
            NodeSpec(
                name="tests", role=test_writer(), prompt=instructions("test_writer", **values) + "\n\n" + PROFILE_RULES
            ),
            NodeSpec(name="tests-fail", kind="tests_must_fail", command=test_command, back_to="tests"),
            NodeSpec(
                name="implement",
                role=implementer(),
                prompt=instructions("implementer", **values) + "\n\n" + PROFILE_RULES,
                blame_to="tests",
            ),
            NodeSpec(name="pr", kind="pull_request"),
            NodeSpec(name="ci", kind="ci", back_to="implement"),
            NodeSpec(
                name="sync",
                kind="sync",
                role=conflict_resolver(),
                prompt=instructions("conflict_resolver", **values),
                back_to="ci",
            ),
            NodeSpec(name="merge", kind="merge", back_to="ci"),
        ],
    )


# 機能のグラフの役（基本設計書 6 節の表）


def requirements_writer(feature_id: str) -> RoleSpec:
    folder = f"docs/baton/{feature_id}"
    return RoleSpec(
        name="要件定義役",
        writable=[f"{folder}/requirements.md", f"{folder}/tasks.json"],
        protected=[".github"],
        tools=[*TOOLS_READ, "Write", "Edit"],
        model=MODEL,
    )


def reviewer(name: str) -> RoleSpec:
    """レビュー役は読むだけ。指摘は構造化した出力で返す。"""
    return RoleSpec(name=name, writable=[], tools=TOOLS_READ, model=MODEL, output_schema=FINDINGS_SCHEMA)


def basic_designer(feature_id: str, profiles: bool = False) -> RoleSpec:
    """profiles：型を選ぶ（新しいプロダクト。#239）。型の選びも書ける。"""
    choice = [f"docs/baton/{feature_id}/{CHOICE_FILE}"] if profiles else []
    return RoleSpec(
        name="基本設計役",
        writable=[f"docs/baton/{feature_id}/basic-design.md", *choice],
        protected=[".github"],
        tools=[*TOOLS_READ, "Write", "Edit"],
        model=MODEL,
    )


DEPENDABOT_STEP = (
    f"`{DEPENDABOT_FILE}` を作る。このプロダクトの依存の種類（例：pip、npm）と `github-actions` を、週に 1 回更新する"
)
DEPENDABOT_STEP_ADOPTED = (
    f"`{DEPENDABOT_FILE}` は足さない・変えない。取り込んだリポジトリなので、依存の更新は持ち主が決める"
    "（Buildia は Dependabot の PR を扱わない）"
)


# 観測と API の約束の土台（M14、#116）。プロダクトに向けた決まりは 1 つの文書（_product_baseline.md）にまとめる
PRODUCT_BASELINE = _read("_product_baseline")
CONTRACTS_STEP = (
    f"観測と API の約束の土台を置く（下の 4 つ。プログラムが検査する）。`{PROJECT_FILE}` に `contract_command` も書く"
)
CONTRACTS_STEP_ADOPTED = (
    "観測と API の約束の土台（下の 4 つ）は、取り込んだリポジトリなので求めない。アプリに観測を足すかは持ち主が決める。"
    "基本設計書で足すと決めたときだけ、新しいプロダクトと同じ形で置く（置いたら同じように検査する）。"
    f"`{PROJECT_FILE}` の `contract_command` は、足さないなら空にする"
)


# AI を使うプロダクトの評価の土台（M16、#118）
EVALS_STEP = (
    f"基本設計書でプロダクトが AI のモデルを使うと決めていたら、評価の土台を置く（下の「AI を使うプロダクトの評価」。"
    f"プログラムが検査する）。`{PROJECT_FILE}` に `uses_ai: true` と `eval_command` を書く。"
    "AI を使わないなら、`uses_ai` は書かないか false にし、何も置かない"
)
EVALS_STEP_ADOPTED = (
    "評価の土台（下の「AI を使うプロダクトの評価」）は、取り込んだリポジトリなので求めない。"
    f"基本設計書で足すと決めたときだけ、新しいプロダクトと同じ形で置く（`{EVAL_SUITE}`・`{EVAL_BASELINE}`・"
    f"`{EVALS_COMPARE}`・`{EVALS_WORKFLOW}`。置いたら同じように検査する）"
)


# 型（プロファイル、M20 #239、ADR 0065）。役が読む決まり
PROFILE_RULES = (
    f"## 憲章と型\n\n`{CHARTER_FILE}`（憲章：どのプロダクトも守る共通の約束）と `{PRODUCT_PROFILE_DIR}/rules.md`"
    "（このプロダクトの型の規則）があれば、読んで守る。層の分け方と検査の設定（lint・型・層の検査）を緩めない"
)


def design_profile_values(feature_id: str, profiles: bool) -> dict[str, str]:
    if not profiles:
        return {"profile_step": "", "profile_file": ""}
    choice = f"docs/baton/{feature_id}/{CHOICE_FILE}"
    step = (
        f"\n## 型を選ぶ\n\nBuildia は、種類と言語ごとの作り方（型）を持つ。下の一覧から、このプロダクトに合う型を "
        f"1 つ選び、`{choice}` に書く（プログラムが検査する）。\n\n{render_catalog()}\n\n"
        "- 前の機能で型を選んでいれば（`docs/baton/project.json` の `profile`）、同じ型を選ぶ。"
        "`docs/baton/project.json` があるのに `profile` が空なら、型の前に作ったプロダクト。"
        '`{"profile": "", "reason": "型の前に作ったプロダクト"}` と書き、今の作りに合わせて設計する\n'
        "- 「言語・フレームワーク・道具」「フォルダの構成」「CI と土台」は、選んだ型のひな形（言語・道具・層）に"
        "合わせて書く。型のひな形は、土台役の前にランナーが置く\n"
        "- 合う型が無ければ `profile` を空にし、`reason` にわけを書く（人が型を足すか、要求を変えるかを決める）\n\n"
        '```json\n{"profile": "<型>@v<版>", "reason": "この型を選んだ理由"}\n```\n'
    )
    return {"profile_step": step, "profile_file": f" と `{choice}`"}


def foundation_profile_step(profiles: bool) -> str:
    if not profiles:
        return ""
    return (
        f"0. **型のとおりに作る**。ランナーが、選んだ型を置いた：`{PRODUCT_PROFILE_DIR}/`（型の情報 profile.json と"
        f"規則 rules.md）、`{CHARTER_FILE}`（憲章）、`{PRODUCT_DOCKERFILE}`（役のイメージ）、ひな形のファイル。\n"
        "   - ひな形を土台にし、作り直さない。下の 1〜4 で、ひな形にあるものは足りない分だけ足す\n"
        f"   - `{PRODUCT_DOCKERFILE}` と `{CHARTER_FILE}` と `{PRODUCT_PROFILE_DIR}/` は変えない\n"
        "   - `docs/baton/project.json` の `profile` と、6 つのコマンド（setup・test・format・e2e・bench・contract）"
        f"は、`{PRODUCT_PROFILE_DIR}/profile.json` の `<name>@v<version>` と `commands` のとおりに書く"
        "（プログラムが検査する）\n"
        "   - パッケージの名前・層の作り・検査の設定（lint・型・層の検査）は、ひな形のまま残す\n"
    )


def foundation_prompt_values(adopted: bool = False) -> dict[str, str]:
    return {
        "signals_workflow": signals_template(),
        "dependabot_step": DEPENDABOT_STEP_ADOPTED if adopted else DEPENDABOT_STEP,
        "contracts_step": CONTRACTS_STEP_ADOPTED if adopted else CONTRACTS_STEP,
        "contracts_workflow": contracts_template(),
        "collector_config": collector_template(),
        "slo_workflow": slo_workflow(),
        "product_baseline": PRODUCT_BASELINE,
        "evals_step": EVALS_STEP_ADOPTED if adopted else EVALS_STEP,
        "evals_workflow": evals_template(),
        "evals_compare": evals_compare_script(),
        "profile_step": "",
    }


def foundation(feature_id: str, adopted: bool = False) -> RoleSpec:
    """`.github/` を書けるのはこの役だけ。設計書は変えさせない。取り込んだリポジトリでは Dependabot の設定も。"""
    return RoleSpec(
        name="土台役",
        writable=["*"],
        protected=[f"docs/baton/{feature_id}", *([DEPENDABOT_FILE] if adopted else [])],
        tools=[*TOOLS_READ, "Write", "Edit", "Bash"],
        model=MODEL,
        max_turns=60,
    )


def orchestrator() -> RoleSpec:
    return RoleSpec(
        name="オーケストレーター", writable=[], tools=TOOLS_READ, model=MODEL, output_schema=EXEC_PLAN_SCHEMA
    )


def feature_flow(feature_id: str, title: str, request: str, adopted: bool = False, profiles: bool = False) -> TaskSpec:
    """機能のグラフ（基本設計書 5 節の図）：要件定義 → 基本設計 → 土台 → PR・CI・マージ → 計画と展開。

    要求書は docs/baton/<機能>/request.md に置いて残す（ランナーが置く。どの役も書けない）。

    設計物と土台は 1 つの PR で main に入れる。CI が土台を確かめる。計画は、それが main に入ってから立てる。

    adopted：取り込んだリポジトリの機能。土台役は Dependabot の設定を足さず、形の検査も求めない（11.3 節）。

    profiles：基本設計役が型（プロファイル）を選び、検査を通ったらランナーが型を置き、土台役が型のとおりに埋める
    （M20 #239、11.9 節）。新しいプロダクトだけ（取り込んだリポジトリは自分の作り方を持つので使わない）。
    """
    profiles = profiles and not adopted
    values = {"feature_id": feature_id, "title": title, "request": request}
    folder = f"docs/baton/{feature_id}"
    return TaskSpec(
        task_id=feature_id,
        title=title,
        branch_type="docs",
        seed={f"{folder}/request.md": request},
        nodes=[
            NodeSpec(
                name="requirements",
                role=requirements_writer(feature_id),
                prompt=instructions("requirements_writer", **values),
            ),
            NodeSpec(
                name="requirements-check",
                kind="validate",
                check="task_list",
                path=f"{folder}/tasks.json",
                back_to="requirements",
            ),
            NodeSpec(
                name="requirements-review",
                kind="review",
                role=reviewer("要件レビュー役"),
                prompt=instructions("requirements_reviewer", **values),
                back_to="requirements",
            ),
            NodeSpec(
                name="design",
                role=basic_designer(feature_id, profiles),
                prompt=instructions("basic_designer", **values, **design_profile_values(feature_id, profiles)),
            ),
            NodeSpec(
                name="design-review",
                kind="review",
                role=reviewer("基本設計レビュー役"),
                prompt=instructions("design_reviewer", **values),
                back_to="design",
            ),
            *(
                [
                    NodeSpec(
                        name="profile-check",
                        kind="validate",
                        check="profile_choice",
                        path=f"{folder}/{CHOICE_FILE}",
                        back_to="design",
                    )
                ]
                if profiles
                else []
            ),
            NodeSpec(
                name="foundation",
                role=foundation(feature_id, adopted),
                prompt=instructions(
                    "foundation",
                    **values,
                    **{**foundation_prompt_values(adopted), "profile_step": foundation_profile_step(profiles)},
                ),
            ),
            NodeSpec(
                name="project-check",
                kind="validate",
                check="project_adopted" if adopted else "project",
                path=PROJECT_FILE,
                back_to="foundation",
            ),
            NodeSpec(
                name="pr",
                kind="pull_request",
                docs_note=f"機能の要件と基本設計の PR。設計は {folder}/ に置いた（土台のコードはそれに合わせたもの）",
            ),
            NodeSpec(name="ci", kind="ci", back_to="foundation"),
            NodeSpec(
                name="sync",
                kind="sync",
                role=conflict_resolver(),
                prompt=instructions(
                    "conflict_resolver",
                    task_id=feature_id,
                    title=title,
                    requirement=request,
                    test_command="（docs/baton/project.json の test_command）",
                ),
                back_to="ci",
            ),
            NodeSpec(name="merge", kind="merge", back_to="ci"),
            NodeSpec(
                name="plan",
                kind="plan",
                role=orchestrator(),
                prompt=instructions("orchestrator", **values),
                path=f"{folder}/tasks.json",
            ),
        ],
    )


def feature_tasks(feature_id: str, task_list: TaskList, plan: ExecPlan, project: ProjectInfo) -> list[TaskSpec]:
    """検査を通った計画を、計画の順に標準のタスクへ展開する。ID は <機能>-<タスク>。"""
    items = {t.id: t for t in task_list.tasks}
    stacks = {s.task: s.on for s in plan.stacks}
    apart: dict[str, set[str]] = {}
    for group in plan.exclusive:
        for tid in group:
            apart.setdefault(tid, set()).update(g for g in group if g != tid)
    folder = f"docs/baton/{feature_id}"
    specs = []
    for tid in plan.order:
        item = items[tid]
        lines = [item.title, "", "受け入れ条件：", *(f"- {a}" for a in item.acceptance)]
        if item.kind == "integration":
            lines += [
                "",
                "これは結合タスク。機能全体を通して確かめる E2E テストを書き、通るようにする。",
                "機能はほかのタスクでもう main に入っている。テストが先に落ちることは、プログラムが、"
                "この機能の実装が無い状態（設計物と土台だけのコミット）にテストを重ねて確かめる。",
            ]
        lines += ["", f"要件定義書 `{folder}/requirements.md` と基本設計書 `{folder}/basic-design.md` に従う。"]
        specs.append(
            standard_task(
                task_id=f"{feature_id}-{tid}",
                title=item.title,
                requirement="\n".join(lines),
                test_command=project.test_command,
                deps=[f"{feature_id}-{d}" for d in item.deps],
                stack_on=f"{feature_id}-{stacks[tid]}" if tid in stacks else None,
                aws=item.aws,
            ).model_copy(update={"exclusive": [f"{feature_id}-{p}" for p in sorted(apart.get(tid, set()))]})
        )
    return specs


# 要求定義の対話の役（基本設計書 6 節の表）


def listener() -> RoleSpec:
    return RoleSpec(name="聞き手", writable=[], tools=TOOLS_READ, model=MODEL, output_schema=LISTENER_SCHEMA)


def researcher() -> RoleSpec:
    """調べるだけ。Web を使う。ファイルは読まない・書かない。"""
    return RoleSpec(
        name="調査役", writable=[], tools=["WebSearch", "WebFetch"], model=RESEARCH_MODEL, output_schema=RESEARCH_SCHEMA
    )


def interview_task(interview_id: str, title: str) -> TaskSpec:
    """要求定義の対話を、1 つのタスクとして持つ。聞き手 → （調べ物があれば）調査役 → 聞き手 → 人の返事待ち。

    どのノードに進むかはランナーが決める（聞き手の答えの research と、調べた回数による）。調査役の指示の
    $questions は、ランナーが調べ物の依頼で埋める。
    """
    return TaskSpec(
        task_id=interview_id,
        title=title,
        nodes=[
            NodeSpec(name="listen", kind="interview", role=listener(), prompt=instructions("listener", title=title)),
            NodeSpec(name="research", kind="research", role=researcher(), prompt=_read("researcher")),
        ],
    )


# 既存のリポジトリの取り込み（v1.9、基本設計書 11.3 節）

ADOPTION_ID = "A001"


def adopter() -> RoleSpec:
    """`docs/baton/project.json`・`.baton/`・`.github/` だけを書く。アプリのコードは直さない。"""
    return RoleSpec(
        name="取り込み役",
        writable=[PROJECT_FILE, ".baton/*", ".github/*"],
        tools=[*TOOLS_READ, "Write", "Edit", "Bash"],
        model=MODEL,
        max_turns=40,
    )


def adoption_task(title: str) -> TaskSpec:
    """取り込みのタスク：取り込み役 → 形の検査 → PR → CI → マージ。マージされたら、入口の Issue を見始める。"""
    return TaskSpec(
        task_id=ADOPTION_ID,
        title=f"{title} を Buildia に取り込む",
        branch_type="chore",
        nodes=[
            NodeSpec(name="adopt", role=adopter(), prompt=instructions("adopter", title=title)),
            NodeSpec(name="adopt-check", kind="validate", check="adopted_project", path=PROJECT_FILE, back_to="adopt"),
            NodeSpec(name="pr", kind="pull_request"),
            NodeSpec(name="ci", kind="ci", back_to="adopt"),
            NodeSpec(
                name="sync",
                kind="sync",
                role=conflict_resolver(),
                prompt=instructions(
                    "conflict_resolver",
                    task_id=ADOPTION_ID,
                    title=title,
                    requirement="取り込み（docs/baton/project.json・.baton/・.github/）",
                    test_command="（docs/baton/project.json の test_command）",
                ),
                back_to="ci",
            ),
            NodeSpec(name="merge", kind="merge", back_to="ci"),
        ],
    )


# 継続的改善の役（基本設計書 6・11 節）


def filer() -> RoleSpec:
    """入口の Issue と CI のログを読んで、改善項目を構造化した出力で返す。書かない。"""
    return RoleSpec(
        name="起票役", writable=[], tools=TOOLS_READ, model=RESEARCH_MODEL, output_schema=IMPROVEMENT_SCHEMA
    )


def improvement_folder(item_id: str) -> str:
    return f"docs/baton/improvements/{item_id}"


def improvement_task(item_id: str, title: str, signal: str, test_command: str) -> TaskSpec:
    """改善項目：起票役 → 標準のタスクの流れ（詳細設計から。基本設計書 5.2 節）。

    入口の Issue と CI のログは signal.md に置いて残す（ランナーが置く）。起票役の答えは、ランナーが item.md に書く。
    """
    folder = improvement_folder(item_id)
    requirement = (
        f"改善項目 `{folder}/item.md` を直す（再現・期待・範囲）。入口の Issue と CI のログは `{folder}/signal.md`。\n"
        "直したことを確かめるテスト（再現の手順が落ちることを確かめるもの）を足す。"
    )
    base = standard_task(item_id, title, requirement, test_command)
    file_node = NodeSpec(
        name="file", kind="file", role=filer(), prompt=instructions("filer", item_id=item_id, folder=folder)
    )
    return base.model_copy(
        update={"nodes": [file_node, *base.nodes], "branch_type": "fix", "seed": {f"{folder}/signal.md": signal}}
    )


def dependency_task(item_id: str, title: str, signal: str, test_command: str, branch: str, pr: int) -> TaskSpec:
    """依存の更新で落ちた CI を直す改善項目。小さいので実装から入る（基本設計書 5.2 節）。

    作業ツリーは Dependabot のブランチから始め（start_from）、マージしたら Dependabot の PR を閉じる（supersedes）。
    """
    folder = improvement_folder(item_id)
    values = {"task_id": item_id, "title": title, "test_command": test_command, "folder": folder}
    return TaskSpec(
        task_id=item_id,
        title=title,
        branch_type="chore",
        start_from=branch,
        supersedes=pr,
        seed={f"{folder}/signal.md": signal},
        nodes=[
            NodeSpec(name="implement", role=implementer(), prompt=instructions("dependency_fixer", **values)),
            NodeSpec(name="pr", kind="pull_request"),
            NodeSpec(name="ci", kind="ci", back_to="implement"),
            NodeSpec(
                name="sync",
                kind="sync",
                role=conflict_resolver(),
                prompt=instructions(
                    "conflict_resolver", task_id=item_id, title=title, requirement=title, test_command=test_command
                ),
                back_to="ci",
            ),
            NodeSpec(name="merge", kind="merge", back_to="ci"),
        ],
    )


# 評価の採点役（docs/evaluation.md の「LLM の採点と人の採点」）。作る側の役ではないので、設定のバージョン
# （config_snapshot）には入れない。代わりに、モデル・指示・答えの形から自分の版（JUDGE_VERSION）を作る

JUDGE_MODEL = MODEL
JUDGE_FILE = "judge.md"


def judge() -> RoleSpec:
    """読むだけ。点は構造化した出力（core.evaluation.JudgeReport）で返す。"""
    return RoleSpec(name="採点役", writable=[], tools=TOOLS_READ, model=JUDGE_MODEL, output_schema=JUDGE_SCHEMA)


def judge_prompt(title: str, request: str) -> str:
    return instructions("judge", title=title, request=request)


def _judge_version() -> str:
    """採点のしかたの版（約束 3 の app_creator.evaluator.version）。モデル・指示・答えの形のどれかが変われば変わる。"""
    text = json.dumps(
        {"model": JUDGE_MODEL, "prompt": _read("judge"), "rule": UNTRUSTED_INPUT_RULE, "schema": JUDGE_SCHEMA},
        ensure_ascii=False,
        sort_keys=True,
    )
    return f"judge-{hashlib.sha256(text.encode()).hexdigest()[:12]}"


JUDGE_VERSION = _judge_version()


def config_snapshot() -> dict[str, Any]:
    """設定のバージョン（観測の約束 1）に入れるもの：結果を左右する設定のすべて。

    役の指示の文面と、役の定義（モデル・道具・書いてよい場所。このファイル）、スキルの中身、
    設計書の種類の一覧、上限。core.telemetry.config_version でこの JSON の指紋にする。
    """
    roles = files("buildia.roles")
    skills = files("buildia.skills")
    return {
        "models": {"default": MODEL, "research": RESEARCH_MODEL},
        "roles": {
            entry.name: entry.read_text(encoding="utf-8")
            for entry in sorted(roles.iterdir(), key=lambda e: e.name)
            if entry.name.endswith((".md", ".py")) and entry.name != JUDGE_FILE
        },
        "skills": {
            f"{kind.name}/{entry.name}": entry.read_text(encoding="utf-8")
            for kind in sorted(skills.iterdir(), key=lambda e: e.name)
            if kind.is_dir() and not kind.name.startswith("__")
            for entry in sorted(kind.iterdir(), key=lambda e: e.name)
            if entry.name.endswith(".md")
        },
        "design_docs": [[d.key, list(d.headings), d.may_skip, d.per] for d in DESIGN_DOCS],
        "limits": {
            "max_rounds": TaskSpec.model_fields["max_rounds"].default,
            "max_attempts": TaskSpec.model_fields["max_attempts"].default,
            "max_research_per_message": MAX_RESEARCH_PER_MESSAGE,
        },
    }


def apply_config(task: TaskSpec, diff: ConfigDiff) -> TaskSpec:
    """設定の差分をタスクに当てる：役のモデル・指示の足し書き・試行と周の上限。

    評価の実験（設定を比べる）と、本番のランナー（人が採用した差分。docs/evaluation.md）の両方が使う。
    """
    models = {MODEL: diff.models.get("default"), RESEARCH_MODEL: diff.models.get("research")}
    nodes = []
    for node in task.nodes:
        if node.role is None:
            nodes.append(node)
            continue
        role = node.role
        if (model := models.get(role.model or "")) is not None:
            role = role.model_copy(update={"model": model})
        prompt = node.prompt
        if extra := diff.prompt_additions.get(role.name):
            prompt = f"{prompt}\n\n## この設定で足す指示\n\n{extra}"
        nodes.append(node.model_copy(update={"role": role, "prompt": prompt}))
    return task.model_copy(update={"nodes": nodes, **diff.limits.model_dump(exclude_none=True)})
