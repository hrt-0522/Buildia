"""層をまたいで使う例外。"""


class MergeRefusedError(RuntimeError):
    """マージの関門が断った（CI が合格していない、または PR の先端が確かめたコミットと違う）。

    通信の失敗とは違い、CI のノードに戻って見直す。
    """
