"""要求定義の対話（M6）：人の発言 → 聞き手（要求書の下書きを直す）→ 必要なら調査役 → 聞き手 → 人の返事待ち。
「この要求書で始める」で、機能の流れ（M5）が始まる。

1 回の発言につき、ランナーが聞き手を 1 回動かす（1 エージェント = 1 タスク）。人の発言は、サーバーが inbox に置き、
ランナーが拾って状態に書く（状態を書くのはランナーだけ）。
"""

import json
import subprocess
from pathlib import Path

from application_creator.adapters.interviews import post
from application_creator.adapters.state import StateStore
from application_creator.core.interview import InboxItem
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, TaskSpec
from application_creator.roles import interview_task
from application_creator.runner.loop import Runner
from tests.helpers import InlineExecutor, make_repo


def out(data: object, until: int | None = None, since: int | None = None) -> FakeAction:
    return FakeAction(
        kind="output", content=json.dumps(data, ensure_ascii=False), until_attempt=until, from_attempt=since
    )


def turn(reply: str, request: str, research: list[str] | None = None, ready: bool = False) -> dict[str, object]:
    return {"reply": reply, "request": request, "research": research or [], "ready": ready}


LISTEN = [
    out(turn("どんなファイルを数えますか？", "# 要求書\n\n下書き 1\n", ["wc の出力の形"]), until=1),
    out(turn("wc と同じ形にします。", "# 要求書\n\n下書き 2\n"), since=2, until=2),
    out(turn("では始めましょう。", "# 要求書\n\n下書き 3\n", ready=True), since=3),
]
RESEARCH = [out({"notes": "wc は 行・単語・バイト の順に出す（https://example.com/wc）"})]


def make_interview(interview_id: str, title: str) -> TaskSpec:
    task = interview_task(interview_id, title)
    scripts = {"listen": LISTEN, "research": RESEARCH}
    nodes = [n.model_copy(update={"fake_script": scripts[n.name]}) for n in task.nodes]
    return task.model_copy(update={"nodes": nodes})


def start_feature(feature_id: str, title: str, request: str) -> TaskSpec:
    role = RoleSpec(name="要件定義役", writable=["docs/baton/*"])
    write = FakeAction(kind="write", path=f"docs/baton/{feature_id}/requirements.md", content="# 要件\n")
    return TaskSpec(
        task_id=feature_id,
        title=title,
        seed={f"docs/baton/{feature_id}/request.md": request},
        nodes=[NodeSpec(name="requirements", role=role, fake_script=[write])],
    )


def runner(tmp_path: Path) -> Runner:
    home = tmp_path / "home"
    return Runner(
        store=StateStore(home / "state.db"),
        repo=make_repo(tmp_path / "repo"),
        home=home,
        executor=InlineExecutor(),
        make_interview=make_interview,
        start_feature=start_feature,
    )


def say(r: Runner, text: str) -> None:
    post(r.home, InboxItem(interview_id="I001", kind="message", text=text, title="数える CLI"))
    r.run()


def test_a_message_is_answered_with_research_and_a_new_draft(tmp_path: Path) -> None:
    r = runner(tmp_path)
    say(r, "テキストの行数を数える道具がほしい")
    talk = r.store.interview_messages("I001")
    assert [(m.speaker, m.text) for m in talk] == [
        ("human", "テキストの行数を数える道具がほしい"),
        ("listener", "どんなファイルを数えますか？"),
        ("researcher", "wc は 行・単語・バイト の順に出す（https://example.com/wc）"),
        ("listener", "wc と同じ形にします。"),
    ]
    assert r.store.task_state("I001").status == "waiting_input"
    folder = r.home / "interviews" / "I001"
    assert (folder / "request.md").read_text(encoding="utf-8") == "# 要求書\n\n下書き 2\n"
    status = subprocess.run(["git", "status", "--porcelain"], cwd=folder, capture_output=True, text=True, check=True)
    assert status.stdout == ""
    # 2 回目の聞き手には、人の発言と調べた結果が渡る
    second = json.loads((r.home / "runs" / "I001-listen-2" / "run.json").read_text(encoding="utf-8"))["prompt"]
    assert "テキストの行数を数える道具がほしい" in second
    assert "wc は 行・単語・バイト の順に出す" in second
    research = json.loads((r.home / "runs" / "I001-research" / "run.json").read_text(encoding="utf-8"))["prompt"]
    assert "wc の出力の形" in research


def test_the_next_message_carries_the_whole_conversation(tmp_path: Path) -> None:
    r = runner(tmp_path)
    say(r, "テキストの行数を数える道具がほしい")
    say(r, "それでいいです")
    talk = r.store.interview_messages("I001")
    assert [m.speaker for m in talk][-2:] == ["human", "listener"]
    assert talk[-1].text == "では始めましょう。"
    third = json.loads((r.home / "runs" / "I001-listen-3" / "run.json").read_text(encoding="utf-8"))["prompt"]
    assert "どんなファイルを数えますか？" in third
    assert "それでいいです" in third
    interview = r.store.interview("I001")
    assert interview is not None
    assert interview.ready is True


def test_start_turns_the_draft_into_a_feature(tmp_path: Path) -> None:
    r = runner(tmp_path)
    say(r, "テキストの行数を数える道具がほしい")
    post(r.home, InboxItem(interview_id="I001", kind="start", title="数える CLI"))
    r.run()
    interview = r.store.interview("I001")
    assert interview is not None
    assert interview.feature_id == "F001"
    assert r.store.task_state("I001").status == "done"
    assert r.store.task_state("F001").status == "done"  # 作り物の機能の流れが動いた
    assert r.store.task_spec("F001").seed["docs/baton/F001/request.md"] == "# 要求書\n\n下書き 2\n"


def test_research_is_limited_per_message(tmp_path: Path) -> None:
    always = [out(turn("もっと調べます", "# 要求書\n", ["また調べる"]))]

    def make(interview_id: str, title: str) -> TaskSpec:
        task = interview_task(interview_id, title)
        scripts = {"listen": always, "research": RESEARCH}
        return task.model_copy(
            update={"nodes": [n.model_copy(update={"fake_script": scripts[n.name]}) for n in task.nodes]}
        )

    home = tmp_path / "home"
    r = Runner(
        store=StateStore(home / "state.db"),
        repo=make_repo(tmp_path / "repo"),
        home=home,
        executor=InlineExecutor(),
        make_interview=make,
        start_feature=start_feature,
    )
    say(r, "調べて")
    speakers = [m.speaker for m in r.store.interview_messages("I001")]
    assert speakers.count("researcher") == 2  # 1 回の発言につき、調べるのは 2 回まで
    assert speakers[-1] == "listener"
    assert r.store.task_state("I001").status == "waiting_input"


def test_interview_roles_only_read_and_answer_in_shape() -> None:
    task = interview_task("I009", "t")
    listen, research = task.nodes
    assert (listen.kind, research.kind) == ("interview", "research")
    assert listen.role is not None
    assert research.role is not None
    assert listen.role.writable == []
    assert research.role.writable == []
    assert listen.role.output_schema is not None
    assert research.role.output_schema is not None
    assert "WebSearch" in research.role.tools
    assert "sonnet" in (research.role.model or "")
    assert "Bash" not in listen.role.tools
