"""評価の実験の記録を読み、人の採点を残す（<root>/experiments/<ID>/、docs/evaluation.md、#117）。

results.json は実験の器（application_creator.evaluation）が書き、ここでは読むだけ。人の採点は ratings.json に
書く（一時ファイルに書いてから置き換える）。LLM と人の点の合い方の計算は core.evaluation.agreement。
"""

import os
import re
import secrets
import threading
from pathlib import Path

from pydantic import ValidationError

from application_creator.core.evaluation import (
    Agreement,
    ExperimentResults,
    HumanRating,
    HumanScores,
    JudgeReport,
    Ratings,
)
from application_creator.core.evaluation import (
    agreement as agreement_of,
)

FOLDER = "experiments"
RESULTS_FILE = "results.json"
RATINGS_FILE = "ratings.json"
EXPERIMENT_ID = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
_ID = re.compile(EXPERIMENT_ID)
_lock = threading.Lock()  # 同じ ratings.json への書き込みを 1 つずつにする（サーバーは 1 つのプロセス）


class UnknownRun(LookupError):
    """その実験か、実験の中のその回（問題 × 設定 × くり返し）が無い。"""


def _folder(root: Path, experiment_id: str) -> Path | None:
    if not _ID.match(experiment_id):
        return None
    return root / FOLDER / experiment_id


def load(root: Path, experiment_id: str) -> ExperimentResults | None:
    folder = _folder(root, experiment_id)
    if folder is None:
        return None
    try:
        return ExperimentResults.model_validate_json((folder / RESULTS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValidationError):
        return None


def listed(root: Path) -> list[ExperimentResults]:
    """終わった実験（results.json があり、形が合うもの）。新しい順。"""
    base = root / FOLDER
    if not base.is_dir():
        return []
    found = [load(root, p.name) for p in sorted(base.iterdir()) if p.is_dir()]
    return sorted((e for e in found if e is not None), key=lambda e: e.started_at, reverse=True)


def ratings(root: Path, experiment_id: str) -> list[HumanRating]:
    folder = _folder(root, experiment_id)
    if folder is None:
        return []
    try:
        return Ratings.model_validate_json((folder / RATINGS_FILE).read_text(encoding="utf-8")).ratings
    except (OSError, ValidationError):
        return []


def _key(problem: str, config: str, repeat: int) -> tuple[str, str, int]:
    return problem, config, repeat


def rate(root: Path, experiment_id: str, rating: HumanRating) -> HumanRating:
    """人の点を残す。同じ回にもう点があれば置き換える。その実験か回が無ければ UnknownRun。"""
    experiment = load(root, experiment_id)
    folder = _folder(root, experiment_id)
    if experiment is None or folder is None:
        raise UnknownRun(f"{experiment_id} という実験は無い")
    key = _key(rating.problem, rating.config, rating.repeat)
    if key not in {_key(r.problem, r.config, r.repeat) for r in experiment.results}:
        raise UnknownRun(f"{experiment_id} に {rating.problem}・{rating.config}・{rating.repeat} 回目は無い")
    with _lock:
        saved = ratings(root, experiment_id)
        keys = [_key(r.problem, r.config, r.repeat) for r in saved]
        if key in keys:
            saved[keys.index(key)] = rating  # 付け直し：並びはそのまま
        else:
            saved.append(rating)
        text = Ratings(ratings=saved).model_dump_json(indent=2) + "\n"
        tmp = folder / f".{RATINGS_FILE}.{secrets.token_hex(4)}.tmp"
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, folder / RATINGS_FILE)
    return rating


def rated_pairs(root: Path) -> list[tuple[JudgeReport, HumanScores]]:
    """LLM と人の両方の点がある回の（LLM の点、人の点）。すべての実験から。"""
    out = []
    for experiment in listed(root):
        human = {_key(r.problem, r.config, r.repeat): r.scores for r in ratings(root, experiment.experiment_id)}
        for r in experiment.results:
            scores = human.get(_key(r.problem, r.config, r.repeat))
            if r.judge is not None and scores is not None:
                out.append((r.judge, scores))
    return out


def agreement(root: Path) -> Agreement:
    return agreement_of(rated_pairs(root))
