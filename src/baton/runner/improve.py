"""継続的改善の入口（基本設計書 11 節）：プロダクトの Issue（ラベル baton）を仕分けて、新しいものを改善項目にする。

仕分けはプログラムが決める（core.improvement.triage）。ランナーのメインのスレッドだけが呼ぶ（状態を書くため）。
"""

import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from baton.adapters import git
from baton.adapters.state import StateStore
from baton.core.feature import PROJECT_FILE, ProjectInfo
from baton.core.fingerprint import Fingerprint, fingerprint
from baton.core.improvement import EMULATOR_LABEL, improvement_ids, run_id_of, triage
from baton.core.plan import Plan, TaskSpec
from baton.runner.forge import Forge

log = logging.getLogger("baton.runner")

ImprovementBuilder = Callable[[str, str, str, str], TaskSpec]
SIGNAL_LOG_LIMIT = 20_000
EMULATOR_NOTE = (
    "baton：AWS Emulator が未実装の操作（HTTP 501）で落ちた。コードの誤りではないので、改善項目にしない。"
    "エミュレーターが対応するまで待つか、そのテストの扱いを人が決める。"
)


def signal_markdown(signal: dict[str, Any], ci_log: str) -> str:
    """起票役が読む入口の中身。Issue の題と本文、CI の落ちたジョブのログ（末尾）。"""
    parts = [f"# 入口の Issue #{signal['number']}：{signal['title']}", "", str(signal.get("body") or "").strip()]
    if ci_log:
        parts += ["", "## CI の落ちたジョブのログ（末尾）", "", "```", ci_log[-SIGNAL_LOG_LIMIT:], "```"]
    return "\n".join(parts) + "\n"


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
    fp = fingerprint("e2e" if run_id is not None else "issue", ci_log or f"{title}\n{signal.get('body') or ''}")
    verdict, related = triage(fp, store.known_items())
    if verdict == "emulator_unsupported":
        forge.add_label(number, EMULATOR_LABEL)
        forge.comment(number, EMULATOR_NOTE)
        store.add_improvement(number, title, verdict, fp.kind, fp.id)
    elif verdict == "duplicate":
        forge.close_issue(
            number, f"baton：#{related} と同じ失敗（フィンガープリント {fp.id}）。#{related} で直している。"
        )
        store.add_improvement(number, title, verdict, fp.kind, fp.id, related=related)
    elif verdict == "repeat":
        forge.comment(
            number,
            f"baton：#{related} で直した失敗（フィンガープリント {fp.id}）がまた出た。同じ失敗の繰り返しなので、"
            "改善項目にせず、人の確認を待つ。",
        )
        store.add_improvement(number, title, verdict, fp.kind, fp.id, related=related)
    else:
        _file(store, forge, repo, main_ref, signal, ci_log=ci_log, fp=fp, make_improvement=make_improvement)
    log.info("入口の Issue #%d（%s）：%s", number, title, verdict)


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
    raw = git.show_file(repo, main_ref, PROJECT_FILE)
    if raw is None:
        forge.comment(number, f"baton：main に `{PROJECT_FILE}` が無いので、改善項目にできない。")
        store.add_improvement(number, title, "error", fp.kind, fp.id)
        return
    project = ProjectInfo.model_validate_json(raw)
    item_id = next(improvement_ids({t.task_id for t in store.tasks()}))
    spec = make_improvement(item_id, title, signal_markdown(signal, ci_log), project.test_command)
    store.load_plan(Plan(plan_id=item_id, tasks=[spec]))
    store.set_progress(item_id, replace(store.progress(item_id), issue_number=number))
    store.add_improvement(number, title, "new", fp.kind, fp.id, task_id=item_id)
    forge.comment(
        number, f"baton：改善項目 {item_id} にした（フィンガープリント {fp.id}）。直して、この Issue を閉じる。"
    )
