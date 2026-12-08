"""試しで作ったリポジトリを消す道具：消してよいのは、Application Creator の試しの名前だけ。"""

import pytest
import try_delete_repos


@pytest.mark.parametrize("name", ["baton-trial-20261117-131313", "baton-trial-feature-20261118-121910", "repo"])
def test_trial_repositories_may_be_deleted(name: str) -> None:
    assert try_delete_repos.deletable(name)


@pytest.mark.parametrize(
    "name", ["application_creator", "lightcycle-game", "textbook-creator", "baton-trial", "x-baton-trial-1", ""]
)
def test_other_repositories_are_never_deleted(name: str) -> None:
    assert not try_delete_repos.deletable(name)


def test_the_tool_refuses_a_name_it_must_not_delete() -> None:
    with pytest.raises(SystemExit):
        try_delete_repos.main(["application_creator"])
