from app import domain


def test_health_is_ok() -> None:
    assert domain.health().status == "ok"
