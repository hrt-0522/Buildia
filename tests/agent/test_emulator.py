"""AWS Emulator（基本設計書 9.4 節）：AWS を使うタスクのコンテナでだけ起動し、SDK はそれを指す。"""

from pathlib import Path

from application_creator.agent.emulator import sdk_env


def test_sdk_points_at_the_emulator_files(tmp_path: Path) -> None:
    (tmp_path / "ca.pem").write_text("証明書")
    env = sdk_env(9297, tmp_path)
    assert env["AWS_ENDPOINT_URL"] == "https://127.0.0.1:9297"
    assert env["AWS_SHARED_CREDENTIALS_FILE"] == str(tmp_path / "emulator_credentials")
    assert env["AWS_CONFIG_FILE"] == str(tmp_path / "config")
    assert env["AWS_CA_BUNDLE"] == str(tmp_path / "ca.pem")
    assert env["AWS_EC2_METADATA_DISABLED"] == "true"
    # 本物の認証情報の名前は、エミュレーターの設定にも入れない
    assert not {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE"} & set(env)
