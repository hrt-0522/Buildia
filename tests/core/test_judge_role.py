"""LLM の採点役（docs/evaluation.md の「LLM の採点と人の採点」、#117）：読むだけで、点は構造化した出力で返す。"""

from application_creator.core.evaluation import EVALUATOR_VERSION, JUDGE_SCHEMA
from application_creator.roles import (
    JUDGE_VERSION,
    TOOLS_READ,
    UNTRUSTED_INPUT_RULE,
    config_snapshot,
    judge,
    judge_prompt,
)


def test_the_judge_only_reads_and_answers_in_a_fixed_shape() -> None:
    role = judge()
    assert role.writable == []
    assert role.protected == []
    assert set(role.tools) <= set(TOOLS_READ)
    assert role.output_schema == JUDGE_SCHEMA
    assert role.model


def test_the_judge_prompt_gets_the_untrusted_input_rule() -> None:
    prompt = judge_prompt("数を数える", "行と単語を数える")
    assert "数を数える" in prompt
    assert "行と単語を数える" in prompt
    assert prompt.rstrip().endswith(UNTRUSTED_INPUT_RULE.rstrip())


def test_the_judge_has_its_own_version_and_is_not_part_of_the_config() -> None:
    assert JUDGE_VERSION.startswith("judge-")
    assert JUDGE_VERSION != EVALUATOR_VERSION
    # 採点役の指示を直しても、比べる設定（作る側）のバージョンは変わらない
    assert "judge.md" not in config_snapshot()["roles"]
