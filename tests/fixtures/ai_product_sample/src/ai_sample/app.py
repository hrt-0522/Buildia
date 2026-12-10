"""文の気持ちを、モデルに分けさせる。"""

from ai_sample.model import complete

LABELS = ("positive", "negative", "neutral")
PROMPT = "次の文の気持ちを positive・negative・neutral のどれかで答える。形は「label: <答え>」。\n"


def classify(text: str) -> str:
    answer = complete(PROMPT + text.replace("\n", " "))
    label = answer.removeprefix("label:").strip()
    return label if label in LABELS else "neutral"
