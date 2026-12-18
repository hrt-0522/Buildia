"""海賊の1問に限った部品の選択。推論先にも試行の情報を渡さない。"""

import asyncio
import json
import os
import re
import secrets
from dataclasses import dataclass
from typing import Literal

import httpx2
from pydantic import BaseModel, ConfigDict, ValidationError

from buildia.pirate_puzzle import Icon, One

ICONS: tuple[Icon, Icon] = ("moon", "star")
Mode = Literal["pair", "flip"]
_LIMIT = 16384
_TIMEOUT = 2.0


@dataclass(frozen=True)
class Conditions:
    target: Icon | None
    mode: Mode | None
    quick: bool
    five_minutes: bool


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    version: One
    component: Literal["chestChoice"]
    left: Icon
    target: Icon
    layout: Literal["pair", "single"]
    action: Literal["tap", "flip"]

    def matches(self, conditions: Conditions) -> bool:
        return (
            (self.layout == "single") == (self.action == "flip")
            and conditions.mode in (None, self.mode)
            and conditions.target in (None, self.target)
        )

    @property
    def mode(self) -> Mode:
        return "flip" if self.action == "flip" else "pair"


def _request(model: str, conditions: Conditions) -> dict[str, object]:
    constraints = {
        "players": 1,
        "devices": 1,
        "theme": "pirate",
        "questions": 1,
        "sound": False,
        "minutes": 5 if conditions.five_minutes else None,
        "quick": conditions.quick,
        "target": conditions.target,
        "mode": conditions.mode,
    }
    return {
        "model": model,
        "stream": False,
        "max_tokens": 128,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Compose one pirate chest puzzle. Choose the left icon and the clue target. "
                    "Use layout pair with action tap for pair mode, single with flip for flip mode. "
                    "Respect all constraints. Null means free choice."
                ),
            },
            {"role": "user", "content": json.dumps(constraints)},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "chest", "strict": True, "schema": Plan.model_json_schema()},
        },
    }


def _unique(items: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError("重複項目")
    return fields


def _decode(body: bytearray) -> Plan | None:
    try:
        response = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
        choices = response["choices"]
        if not isinstance(choices, list) or len(choices) != 1 or choices[0]["finish_reason"] != "stop":
            return None
        message = choices[0]["message"]
        if message["role"] != "assistant" or message.get("refusal") or message.get("tool_calls"):
            return None
        raw = json.loads(message["content"], object_pairs_hook=_unique)
    except (ValueError, TypeError, KeyError, RecursionError):
        return None
    try:
        return Plan.model_validate(raw)
    except ValidationError:
        return None


@dataclass(frozen=True)
class LocalComposer:
    port: int
    model: str

    @classmethod
    def configured(cls) -> "LocalComposer | None":
        port = os.getenv("BUILDIA_PUZZLE_PORT", "")
        model = os.getenv("BUILDIA_PUZZLE_MODEL", "")
        if not re.fullmatch(r"[1-9][0-9]{0,4}", port) or int(port) > 65535:
            return None
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}", model):
            return None
        return cls(int(port), model)

    async def propose(self, conditions: Conditions) -> Plan | None:
        url = f"http://127.0.0.1:{self.port}/v1/chat/completions"
        payload = _request(self.model, conditions)
        body = bytearray()
        try:
            async with (
                asyncio.timeout(_TIMEOUT),
                httpx2.AsyncClient(trust_env=False, follow_redirects=False) as client,
                client.stream("POST", url, json=payload, headers={"Accept-Encoding": "identity"}) as response,
            ):
                if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
                    return None
                if response.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                    return None
                async for chunk in response.aiter_raw():
                    if len(body) + len(chunk) > _LIMIT:
                        return None
                    body.extend(chunk)
        except (TimeoutError, httpx2.HTTPError, httpx2.InvalidURL, OSError):
            return None
        return _decode(body)


async def compose(conditions: Conditions, composer: LocalComposer | None) -> Plan:
    if composer is not None:
        candidate = await composer.propose(conditions)
        if candidate is not None and candidate.matches(conditions):
            return candidate
    flip = conditions.mode == "flip"
    plan = Plan(
        version=1,
        component="chestChoice",
        left=secrets.choice(ICONS),
        target=conditions.target if conditions.target is not None else secrets.choice(ICONS),
        layout="single" if flip else "pair",
        action="flip" if flip else "tap",
    )
    if not plan.matches(conditions):
        raise ValueError("条件に合わない構成")
    return plan
