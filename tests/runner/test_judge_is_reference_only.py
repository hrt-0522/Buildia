"""LLM の採点と人の採点は参考。関門と、ランナーが自動で決めることには使わない（docs/evaluation.md の「考え方」）。

import-linter の約束（ランナーは core.evaluation を import しない）に加えて、ランナーのコードが採点の点の名前に
触れていないことを確かめる。
"""

from pathlib import Path

import application_creator.runner

RUNNER = Path(application_creator.runner.__file__).parent
WORDS = ("judge", "JUDGE", "rating", "core.evaluation", "evaluation import")


def test_the_runner_never_reads_judge_or_human_scores() -> None:
    sources = sorted(RUNNER.rglob("*.py"))
    assert sources
    for path in sources:
        text = path.read_text(encoding="utf-8")
        for word in WORDS:
            assert word not in text, f"{path.name} に {word}"


def test_the_import_contract_keeps_the_runner_away_from_the_scores() -> None:
    pyproject = (RUNNER.parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    assert 'forbidden_modules = ["application_creator.core.evaluation"]' in pyproject
