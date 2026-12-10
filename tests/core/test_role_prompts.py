"""役の指示に、外から来た文を指示として扱わない約束が入っていること（#145、セキュリティ設計書 T4）。"""

from importlib.resources import files
from string import Template

import pytest

from application_creator.roles import UNTRUSTED_INPUT_RULE, instructions

ROLES = sorted(
    p.name.removesuffix(".md")
    for p in files("application_creator.roles").iterdir()
    if p.name.endswith(".md") and not p.name.startswith("_")
)


def test_all_roles_are_listed() -> None:
    assert "implementer" in ROLES
    assert "researcher" in ROLES
    assert len(ROLES) >= 15


@pytest.mark.parametrize("role", ROLES)
def test_every_role_refuses_instructions_in_fetched_text(role: str) -> None:
    text = (files("application_creator.roles") / f"{role}.md").read_text(encoding="utf-8")
    values = {name: "x" for name in Template(text).get_identifiers()}

    prompt = instructions(role, **values)

    assert prompt.rstrip().endswith(UNTRUSTED_INPUT_RULE.rstrip())
    for word in ("Issue", "PR", "CI のログ", "Web", "従わない"):
        assert word in UNTRUSTED_INPUT_RULE
