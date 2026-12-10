"""役のコンテナの Claude Code に渡す観測の設定（観測の設計の全体の形、#113）。"""

from application_creator.core.env import forbidden_keys
from application_creator.core.telemetry import agent_env


def test_claude_code_sends_traces_metrics_and_logs_to_the_collector() -> None:
    env = agent_env("http://collector:4318")
    assert env["CLAUDE_CODE_ENABLE_TELEMETRY"] == "1"
    assert env["CLAUDE_CODE_ENHANCED_TELEMETRY_BETA"] == "1"
    for signal in ("TRACES", "METRICS", "LOGS"):
        assert env[f"OTEL_{signal}_EXPORTER"] == "otlp"
    assert env["OTEL_EXPORTER_OTLP_ENDPOINT"] == "http://collector:4318"
    assert env["OTEL_EXPORTER_OTLP_PROTOCOL"] == "http/protobuf"
    assert env["OTEL_SERVICE_NAME"] == "application-creator-agent"


def test_no_content_and_no_credentials_go_into_the_records() -> None:
    env = agent_env("http://collector:4318")
    for key in ("OTEL_LOG_USER_PROMPTS", "OTEL_LOG_TOOL_DETAILS", "OTEL_LOG_TOOL_CONTENT", "OTEL_LOG_RAW_API_BODIES"):
        assert key not in env
    assert "OTEL_EXPORTER_OTLP_HEADERS" not in env
    assert forbidden_keys(env) == []
