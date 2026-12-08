"""本物の役の、Claude に頼らない部分（時刻の直し方、トークンの数え方）。"""

from claude_agent_sdk import ResultMessage

from application_creator.agent.claude import epoch_seconds, usage_of


def test_epoch_seconds_accepts_seconds_and_milliseconds() -> None:
    assert epoch_seconds(1_763_227_200) == 1_763_227_200.0
    assert epoch_seconds(1_763_227_200_000) == 1_763_227_200.0
    assert epoch_seconds(None) is None
    assert epoch_seconds(0) is None


def test_usage_is_read_from_the_result_message() -> None:
    message = ResultMessage(
        subtype="success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=False,
        num_turns=1,
        session_id="s",
        total_cost_usd=0.07,
        usage={
            "input_tokens": 9,
            "output_tokens": 489,
            "cache_creation_input_tokens": 15386,
            "cache_read_input_tokens": 29881,
        },
    )
    assert usage_of(message).model_dump() == {
        "input_tokens": 9,
        "output_tokens": 489,
        "cache_creation_input_tokens": 15386,
        "cache_read_input_tokens": 29881,
        "cost_usd": 0.07,
    }
