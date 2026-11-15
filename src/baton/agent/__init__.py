"""エージェントのコンテナの中で動く小さな起動プログラム。

1 つの役の 1 つのタスクだけを Agent SDK で動かし、結果のファイルを残す。
core だけに依存する。GitHub やコンテナを扱う adapters・runner・server は import できない
（コンテナに GitHub の書き込み権限を持たせないため。import-linter で検査する）。
"""
