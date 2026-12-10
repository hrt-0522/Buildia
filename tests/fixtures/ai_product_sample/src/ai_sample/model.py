"""モデルの呼び出し。AI_SAMPLE_MODEL が無ければ、作り物のモデル（決まった答えを返す）を使う。"""

import os

POSITIVE = ("良い", "好き", "最高")
NEGATIVE = ("悪い", "嫌い", "ひどい")


def model_name() -> str:
    return os.environ.get("AI_SAMPLE_MODEL", "stub")


def complete(prompt: str) -> str:
    if model_name() != "stub":
        raise RuntimeError("この試しでは本物のモデルを呼ばない")
    text = prompt.rsplit("\n", 1)[-1]
    if any(word in text for word in POSITIVE):
        return "label: positive"
    if any(word in text for word in NEGATIVE):
        return "label: negative"
    return "label: neutral"
