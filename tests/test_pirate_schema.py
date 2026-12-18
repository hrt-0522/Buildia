"""配布用の型だけを既存の生成手順に登録する。"""

import build_schemas


def test_pirate_schema() -> None:
    name = "pirate-puzzle.schema.json"
    assert name in build_schemas.SCHEMAS
    schema = build_schemas.SCHEMAS[name].model_json_schema()
    assert (
        set(schema["properties"]) == set(schema["required"]) == {"version", "attempt", "component", "clue", "choices"}
    )
    assert schema["additionalProperties"] is False
    assert schema["properties"]["version"]["const"] == 1
