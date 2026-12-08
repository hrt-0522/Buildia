"""コンテナの中の決まった場所。ランナーとコンテナの中の起動プログラムが同じものを見る。"""

WORK = "/work"
"""作業ツリー（書き込みあり。守るフォルダだけ読み取り専用で重ねる）"""

INPUT = "/application-creator/input"
"""ランナーからの指示（読み取り専用）。run.json を置く"""

OUTPUT = "/application-creator/output"
"""起動プログラムが残すもの（書き込みあり）。result.json と messages.jsonl"""

RUN_FILE = "run.json"
RESULT_FILE = "result.json"
MESSAGES_FILE = "messages.jsonl"
