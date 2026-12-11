"""本物の役のコンテナの通信先が絞られる（#145 の完了の条件）。Docker が要る。

内側のネットワーク（internal）に入れたコンテナから、次のことを確かめる。
- 外へは直接つながらない
- 許した名前（Anthropic の API・パッケージの置き場）には、プロキシを通ればつながる
- ほかの名前は、プロキシが断る（Web の口は 443 の公開の名前だけ）

本物の常駐のプロキシと名前がぶつからないように、試しごとに別の名前とネットワークで起こす。
"""

import uuid

import pytest
from try_egress import judge, look

from application_creator.adapters import egress


@pytest.fixture
def inside(agent_image: str):  # type: ignore[no-untyped-def]
    suffix = uuid.uuid4().hex[:8]
    name, network = f"{egress.NAME}-test-{suffix}", f"{egress.NETWORK}-test-{suffix}"
    try:
        yield egress.ensure(agent_image, name=name, network=network)
    finally:
        egress.stop(name=name, network=network)


def test_a_container_inside_reaches_only_the_allowed_hosts(agent_image: str, inside: str) -> None:
    seen = look(agent_image, inside)
    failed = [label for label, ok in judge(seen).items() if not ok]
    assert failed == [], seen
