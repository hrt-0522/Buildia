"""CLI（application-creator、ADR 0102）：OpenAPI の操作 1 つがコマンド 1 つ。作り物のサーバーに本当に呼ぶ。"""

import io
import json
from pathlib import Path

import pytest

from application_creator.adapters import products
from application_creator.client import operations
from application_creator.client.cli import EXCLUDED, build_parser, command_name, commands, run
from tests.client.conftest import connect


def cli(root: Path, *argv: str, scopes: tuple[str, ...] = ("read", "operate")) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = run(list(argv), client=connect(root, scopes=scopes), out=out, err=err)  # type: ignore[arg-type]
    return code, out.getvalue(), err.getvalue()


def test_every_operation_is_a_command() -> None:
    ops = operations()
    names = commands(ops)
    for op_id in ops:
        if op_id in EXCLUDED:
            continue
        assert command_name(op_id) in names, op_id
    assert {"create_session", "delete_session"} == EXCLUDED  # ブラウザのクッキーのためのものだけ外す
    build_parser(ops)  # 全部のコマンドの引数が作れる


def test_products_are_listed_created_paused_and_resumed(root: Path) -> None:
    code, out, _ = cli(root, "list-products", "--all")
    assert code == 0
    assert [p["name"] for p in json.loads(out)] == ["demo"]
    code, out, _ = cli(root, "create-product", "--name", "my-app", "--title", "わたしのアプリ")
    assert code == 0
    assert json.loads(out) == {"name": "my-app"}
    assert [r.name for _, r in products.pending(root)] == ["my-app"]
    assert cli(root, "pause-product", "demo")[0] == 0
    assert products.paused(root, "demo") is not None
    assert cli(root, "resume-product", "demo")[0] == 0
    assert products.paused(root, "demo") is None


def test_settings_are_changed_with_typed_flags(root: Path) -> None:
    code, out, _ = cli(root, "update-product-settings", "demo", "--daily-limit", "3", "--dependabot", "false")
    assert code == 0, out
    assert json.loads(out) == {"title": "試し", "dependabot": False, "daily_limit": 3}
    assert products.find(root, "demo").daily_limit == 3  # type: ignore[union-attr]


def test_a_whole_body_can_come_from_a_file(root: Path, tmp_path: Path) -> None:
    body = tmp_path / "要求.json"
    body.write_text(json.dumps({"title": "ログイン", "text": "メールでログインしたい"}), encoding="utf-8")
    code, out, err = cli(root, "create-interview", "demo", "--body", f"@{body}")
    assert code == 0, err
    interview = json.loads(out)["interview_id"]
    code, out, _ = cli(root, "list-interviews", "demo")
    assert interview in [i["interview_id"] for i in json.loads(out)["items"]]


def test_refusals_print_the_problem_and_exit_2(root: Path) -> None:
    code, out, err = cli(root, "get-product", "nobody")
    assert code == 2
    assert out == ""
    assert json.loads(err)["code"] == "not_found"
    code, _, err = cli(root, "update-product-settings", "demo", "--daily-limit", "1", scopes=("read",))
    assert code == 2
    assert json.loads(err)["code"] == "forbidden"


def test_usage_errors_exit_1(root: Path) -> None:
    assert cli(root, "no-such-command")[0] == 1
    assert cli(root, "update-product-settings", "demo", "--dependabot", "maybe")[0] == 1
    assert cli(root, "create-interview", "demo", "--body", "[1]")[0] == 1


def test_the_help_comes_from_the_contract(capsys: pytest.CaptureFixture[str]) -> None:
    parser = build_parser(operations())
    with pytest.raises(SystemExit):
        parser.parse_args(["update-product-settings", "--help"])
    text = capsys.readouterr().out
    assert "--daily-limit" in text
    assert "0〜100" in text
    assert io  # 標準出力は capsys が受ける
