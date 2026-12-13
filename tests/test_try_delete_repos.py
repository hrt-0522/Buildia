"""試しで作ったリポジトリを消す道具：消してよいのは、Buildia の試しの名前だけ。"""

import httpx
import pytest
import try_delete_repos


@pytest.mark.parametrize("name", ["baton-trial-20261117-131313", "baton-trial-feature-20261118-121910", "repo"])
def test_trial_repositories_may_be_deleted(name: str) -> None:
    assert try_delete_repos.deletable(name)


@pytest.mark.parametrize(
    "name", ["buildia", "lightcycle-game", "textbook-creator", "baton-trial", "x-baton-trial-1", ""]
)
def test_other_repositories_are_never_deleted(name: str) -> None:
    assert not try_delete_repos.deletable(name)


def test_the_tool_refuses_a_name_it_must_not_delete() -> None:
    with pytest.raises(SystemExit):
        try_delete_repos.main(["buildia"])


def _github(repos: list[dict[str, object]], deleted: list[str]) -> httpx.Client:
    """持ち主 me の GitHub の作り物。一覧は 1 ページ 2 件で返す。"""

    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/user/repos":
            page = int(request.url.params["page"])
            return httpx.Response(200, json=repos[(page - 1) * 2 : page * 2])
        if request.method == "DELETE":
            deleted.append(request.url.path.rsplit("/", 1)[1])
            return httpx.Response(204)
        if request.method == "GET" and request.url.path.startswith("/repos/me/"):
            name = request.url.path.rsplit("/", 1)[1]
            found = [r for r in repos if r["name"] == name]
            return httpx.Response(200, json=found[0]) if found else httpx.Response(404)
        return httpx.Response(404)

    return httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(handle))


def _repo(name: str, *, owner: str = "me", private: bool = True) -> dict[str, object]:
    return {"name": name, "owner": {"login": owner}, "private": private}


def test_unused_trial_repositories_are_deleted_and_others_are_kept() -> None:
    """#223：試しのアプリのリポジトリは、登録から外れたら GitHub からも消す。"""
    repos = [
        _repo("baton-trial-service-20261212-143158"),  # removed/ に移した（登録に無い）→ 消す
        _repo("baton-trial-service-20261213-130505"),  # 登録中 → 残す
        _repo("Buildia"),  # 試しではない → 残す
        _repo("textbook_site"),
        _repo("baton-trial-service-20261212-180149", private=False),  # 公開 → 触らない
        _repo("baton-trial-feature-20261118-121910"),  # service 以外の試しは、ほかの確かめが使っているかもしれない
        _repo("baton-trial-service-20261211-101707", owner="someone"),  # 自分のものではない
    ]
    deleted: list[str] = []
    results = try_delete_repos.sweep(
        _github(repos, deleted), "me", keep={"baton-trial-service-20261213-130505", "Buildia"}
    )
    assert deleted == ["baton-trial-service-20261212-143158"]
    assert results == {"baton-trial-service-20261212-143158": "消した"}


def test_nothing_is_deleted_when_every_trial_is_registered() -> None:
    deleted: list[str] = []
    repos = [_repo("baton-trial-service-20261213-130505"), _repo("Evertome")]
    assert try_delete_repos.sweep(_github(repos, deleted), "me", keep={"baton-trial-service-20261213-130505"}) == {}
    assert deleted == []
