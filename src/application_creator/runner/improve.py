"""継続的改善の入口（基本設計書 11 節）：プロダクトの Issue（ラベル baton）を仕分けて、新しいものを改善項目にする。

仕分けはプログラムが決める（core.improvement.triage）。ランナーのメインのスレッドだけが呼ぶ（状態を書くため）。
"""

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from application_creator.adapters import git
from application_creator.adapters.state import StateStore
from application_creator.core.feature import PROJECT_FILE, ProjectInfo
from application_creator.core.fingerprint import Fingerprint, eval_fingerprint, fingerprint, slo_fingerprint
from application_creator.core.improvement import EMULATOR_LABEL, eval_of, improvement_ids, run_id_of, slo_of, triage
from application_creator.core.plan import Plan, TaskSpec
from application_creator.runner.forge import Forge

log = logging.getLogger("application_creator.runner")

ImprovementBuilder = Callable[[str, str, str, str], TaskSpec]
DependencyBuilder = Callable[[str, str, str, str, str, int], TaskSpec]
SIGNAL_LOG_LIMIT = 20_000
EMULATOR_NOTE = (
    "Application Creator：AWS Emulator が未実装の操作（HTTP 501）で落ちた。コードの誤りではないので、改善項目にしない。"
    "エミュレーターが対応するまで待つか、そのテストの扱いを人が決める。"
)


def signal_markdown(signal: dict[str, Any], ci_log: str) -> str:
    """起票役が読む入口の中身。Issue の題と本文、CI の落ちたジョブのログ（末尾）。"""
    parts = [f"# 入口の Issue #{signal['number']}：{signal['title']}", "", str(signal.get("body") or "").strip()]
    if ci_log:
        parts += ["", "## CI の落ちたジョブのログ（末尾）", "", "```", ci_log[-SIGNAL_LOG_LIMIT:], "```"]
    return "\n".join(parts) + "\n"


def opened_at(signal: dict[str, Any]) -> float | None:
    """入口の Issue を作った時刻（GitHub の created_at）。無ければ None。"""
    created = signal.get("created_at")
    if not created:
        return None
    try:
        return datetime.fromisoformat(str(created)).timestamp()
    except ValueError:
        return None


def intake(
    store: StateStore,
    forge: Forge,
    repo: Path,
    main_ref: str,
    signal: dict[str, Any],
    make_improvement: ImprovementBuilder,
) -> None:
    number = int(signal["number"])
    title = str(signal["title"])
    run_id = run_id_of(str(signal.get("body") or ""))
    ci_log = forge.run_log(run_id) if run_id is not None else ""
    slo = slo_of(str(signal.get("body") or ""))
    regressed = eval_of(str(signal.get("body") or ""))
    if slo is not None:
        fp = slo_fingerprint(slo)
    elif regressed is not None:
        fp = eval_fingerprint(regressed)  # 評価の回帰（M16）。ログは起票役が読むので、上で取っておく
    else:
        fp = fingerprint("e2e" if run_id is not None else "issue", ci_log or f"{title}\n{signal.get('body') or ''}")
    verdict, related = triage(fp, store.known_items())
    if verdict == "emulator_unsupported":
        forge.add_label(number, EMULATOR_LABEL)
        forge.comment(number, EMULATOR_NOTE)
        store.add_improvement(number, title, verdict, fp.kind, fp.id)
    elif verdict == "duplicate":
        forge.close_issue(
            number,
            f"Application Creator：#{related} と同じ失敗（フィンガープリント {fp.id}）。#{related} で直している。",
        )
        store.add_improvement(number, title, verdict, fp.kind, fp.id, related=related)
    elif verdict == "repeat":
        forge.comment(
            number,
            f"Application Creator：#{related} で直した失敗（フィンガープリント {fp.id}）がまた出た。"
            "同じ失敗の繰り返しなので、"
            "改善項目にせず、人の確認を待つ。",
        )
        store.add_improvement(number, title, verdict, fp.kind, fp.id, related=related)
    else:
        _file(store, forge, repo, main_ref, signal, ci_log=ci_log, fp=fp, make_improvement=make_improvement)
    log.info("入口の Issue #%d（%s）：%s", number, title, verdict)


def _test_command(
    store: StateStore, forge: Forge, repo: Path, main_ref: str, number: int, title: str, fp: Fingerprint
) -> str | None:
    raw = git.show_file(repo, main_ref, PROJECT_FILE)
    if raw is None:
        forge.comment(number, f"Application Creator：main に `{PROJECT_FILE}` が無いので、改善項目にできない。")
        store.add_improvement(number, title, "error", fp.kind, fp.id)
        return None
    return ProjectInfo.model_validate_json(raw).test_command


def dependabot(
    store: StateStore,
    forge: Forge,
    repo: Path,
    main_ref: str,
    pr: dict[str, Any],
    make_dependency: DependencyBuilder,
) -> None:
    """Dependabot の PR：CI が通ればマージ、落ちたら改善項目（実装から）。CI が終わるまでは何もしない。"""
    number, title, branch, sha = int(pr["number"]), str(pr["title"]), str(pr["branch"]), str(pr["sha"])
    state, ci_log = forge.ci_status(sha)
    if state in ("pending", "missing"):
        return
    if state == "success":
        forge.merge(number, sha)
        store.add_improvement(number, title, "dependency_merged", "dependency", "")
        log.info("Dependabot の PR #%d（%s）：CI が通ったのでマージした", number, title)
        return
    fp = fingerprint("dependency", ci_log)
    test_command = _test_command(store, forge, repo, main_ref, number, title, fp)
    if test_command is None:
        return
    item_id = next(improvement_ids({t.task_id for t in store.tasks()}))
    item_title = f"依存の更新で落ちた CI を直す（{title}）"
    note = f"Dependabot の PR #{number}「{title}」（ブランチ `{branch}`）が CI で落ちた。"
    issue = forge.ensure_issue(f"{item_id} {item_title}", f"{note}\n\n改善項目 {item_id} で直す。")
    signal = signal_markdown({"number": number, "title": title, "body": note}, ci_log)
    store.load_plan(
        Plan(plan_id=item_id, tasks=[make_dependency(item_id, item_title, signal, test_command, branch, number)])
    )
    store.set_progress(item_id, replace(store.progress(item_id), issue_number=issue))
    store.add_improvement(number, title, "dependency_failed", fp.kind, fp.id, task_id=item_id, related=issue)
    forge.comment(
        number,
        f"Application Creator：CI が落ちたので、改善項目 {item_id}（#{issue}）で直す。直したら、この PR は閉じる。",
    )
    log.info("Dependabot の PR #%d（%s）：CI が落ちた。%s で直す", number, title, item_id)


def _file(
    store: StateStore,
    forge: Forge,
    repo: Path,
    main_ref: str,
    signal: dict[str, Any],
    *,
    ci_log: str,
    fp: Fingerprint,
    make_improvement: ImprovementBuilder,
) -> None:
    number, title = int(signal["number"]), str(signal["title"])
    test_command = _test_command(store, forge, repo, main_ref, number, title, fp)
    if test_command is None:
        return
    item_id = next(improvement_ids({t.task_id for t in store.tasks()}))
    spec = make_improvement(item_id, title, signal_markdown(signal, ci_log), test_command)
    store.load_plan(Plan(plan_id=item_id, tasks=[spec]))
    store.set_progress(
        item_id, replace(store.progress(item_id), issue_number=number, issue_opened_at=opened_at(signal))
    )
    store.add_improvement(number, title, "new", fp.kind, fp.id, task_id=item_id)
    forge.comment(
        number,
        f"Application Creator：改善項目 {item_id} にした（フィンガープリント {fp.id}）。直して、この Issue を閉じる。",
    )
