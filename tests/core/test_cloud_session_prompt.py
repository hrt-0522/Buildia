"""クラウドの予定タスクに置く指示（M19 #197、基本設計書 9.5）。指示書の項目と食い違わないこと。"""

import re

from buildia.core.cloud_task import RESULT_FILE, TASK_FILE, CloudResult, CloudTask
from buildia.roles import UNTRUSTED_INPUT_RULE, cloud_session_prompt


def test_the_prompt_reads_both_branches_from_the_payload() -> None:
    prompt = cloud_session_prompt()
    assert "task_branch: <名前>" in prompt
    assert "result_branch: <名前>" in prompt
    assert TASK_FILE in prompt
    assert RESULT_FILE.split("/")[-1] in prompt


def test_every_field_the_prompt_names_exists_in_the_task_or_result() -> None:
    named = set(re.findall(r"`([a-z_]+)`", cloud_session_prompt()))
    known = set(CloudTask.model_fields) | set(CloudResult.model_fields) | {"task_branch", "completed", "error"}
    known |= {"rate_limited", "true"}
    assert named <= known, named - known
    for field in ("prompt", "writable", "protected", "output_schema", "result_schema", "time_limit_min", "aws"):
        assert field in named


def test_the_prompt_ends_with_the_untrusted_input_rule() -> None:
    assert cloud_session_prompt().rstrip().endswith(UNTRUSTED_INPUT_RULE.rstrip())


def test_the_prompt_names_no_repository() -> None:
    # 予定タスクはリポジトリの名前が変わっても使えるように、「このセッションのリポジトリ」とだけ書く
    assert "hrt-0522" not in cloud_session_prompt()
