"""評価の実験の一覧と、人の採点の API（docs/api.md・docs/evaluation.md、#117）。"""

from pathlib import Path

from fastapi.testclient import TestClient

from application_creator.adapters import products
from application_creator.core.products import ProductInfo
from application_creator.server.app import create_app, create_root_app
from tests.adapters.test_experiments import judged, result, save
from tests.server.signin import signed_in, with_cookie

PROBLEM = "application/problem+json"
GOOD = {"problem": "p1", "config": "a", "repeat": 1, "requirements_fit": 4, "readability": 3, "design_consistency": 5}


def client(root: Path) -> TestClient:
    products.register(root, ProductInfo(name="todo", title="やること", repo_url=None, created_at=1))
    return signed_in(create_root_app(root))


def test_experiments_list_their_runs_with_judge_and_human_scores(tmp_path: Path) -> None:
    save(tmp_path, "e1", [result("p1", "a", judged(4, 3, 2)), result("p2", "a", None)], started=1.0)
    save(tmp_path, "e2", [result("p1", "b", judged(5, 5, 5))], started=2.0)
    c = client(tmp_path)
    page = c.get("/api/v1/experiments").json()
    assert page["next_cursor"] is None
    assert [e["experiment_id"] for e in page["items"]] == ["e2", "e1"]
    runs = page["items"][1]["runs"]
    assert runs[0]["judge"]["readability"] == {"score": 3, "reason": "読みやすい"}
    assert runs[0]["human"] is None
    assert runs[1]["judge"] is None
    assert runs[1]["outcome"] == "stuck"
    assert c.get("/api/v1/experiments?limit=1").json()["next_cursor"] == "1"


def test_a_human_rating_is_stored_and_listed(tmp_path: Path) -> None:
    save(tmp_path, "e1", [result("p1", "a", judged(4, 3, 2))])
    c = client(tmp_path)
    res = c.post("/api/v1/experiments/e1/ratings", json=GOOD)
    assert res.status_code == 201
    body = res.json()
    assert body["scores"] == {"requirements_fit": 4, "readability": 3, "design_consistency": 5}
    assert body["rated_at"] > 0
    ratings = c.get("/api/v1/experiments/e1/ratings").json()
    assert [r["problem"] for r in ratings["items"]] == ["p1"]
    assert c.get("/api/v1/experiments").json()["items"][0]["runs"][0]["human"]["design_consistency"] == 5
    assert (tmp_path / "experiments" / "e1" / "ratings.json").exists()


def test_a_bad_rating_is_a_problem_details_error(tmp_path: Path) -> None:
    save(tmp_path, "e1", [result("p1", "a", judged(4, 3, 2))])
    c = client(tmp_path)
    for body in (GOOD | {"readability": 6}, GOOD | {"readability": 0}, GOOD | {"extra": 1}, {"problem": "p1"}):
        res = c.post("/api/v1/experiments/e1/ratings", json=body)
        assert res.status_code == 422, body
        assert res.headers["content-type"].startswith(PROBLEM)
        assert res.json()["code"] == "validation_failed"
    for path, body in (("e1", GOOD | {"problem": "nope"}), ("missing", GOOD)):
        res = c.post(f"/api/v1/experiments/{path}/ratings", json=body)
        assert res.status_code == 404
        assert res.json()["code"] == "not_found"
    assert c.get("/api/v1/experiments/missing/ratings").status_code == 404
    # 置き場の外を指す ID は、形で断る
    assert c.get("/api/v1/experiments/..%2Fx/ratings").status_code in (404, 422)
    # 画面（クッキー）からの書き込みは、ほかのサイトからなら断る
    screen = with_cookie(c.app)  # type: ignore[arg-type]
    res = screen.post("/api/v1/experiments/e1/ratings", json=GOOD, headers={"origin": "http://evil.example"})
    assert res.status_code == 403


def test_the_evaluation_says_whether_the_judge_agrees_with_humans(tmp_path: Path) -> None:
    save(tmp_path, "e1", [result(f"p{i}", "a", judged(i, i, i)) for i in range(1, 6)])
    c = client(tmp_path)
    agreement = c.get("/api/v1/products/todo/evaluation").json()["judge_agreement"]
    assert agreement["status"] == "unverified"
    assert agreement["rated"] == 0
    assert (agreement["min_rated"], agreement["min_kappa"]) == (5, 0.6)
    for i in range(1, 6):
        body = GOOD | {"problem": f"p{i}", "requirements_fit": i, "readability": i, "design_consistency": i}
        assert c.post("/api/v1/experiments/e1/ratings", json=body).status_code == 201
    agreement = c.get("/api/v1/products/todo/evaluation").json()["judge_agreement"]
    assert agreement["status"] == "verified"
    assert agreement["kappa"] == 1.0
    assert agreement["within_one"] == 1.0


def test_single_home_has_no_experiments(tmp_path: Path) -> None:
    c = signed_in(create_app(tmp_path / "home"))
    assert c.get("/api/v1/experiments").json() == {"items": [], "next_cursor": None}
