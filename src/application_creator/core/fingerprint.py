"""フィンガープリント（基本設計書 11.2 節）：失敗 1 つを、種類と、正規化した中身のハッシュにする。

同じタスクで同じフィンガープリントが 2 回続いたら、直せていないとみなして止める（人の確認待ち）。
行番号・時刻・一時ファイルのパス・数字は取り除くので、同じ失敗は同じ ID になる。
"""

import hashlib
import re
from dataclasses import dataclass

# GitHub Actions のジョブのログは、行の頭に時刻が付く（2026-11-17T04:30:09.6489905Z ）
LINE_STAMP = re.compile(r"^\ufeff?\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ?", re.M)
EMULATOR = re.compile(r"operation (\w+) is scaffolded but not implemented in this emulator")
PYTEST_FAILED = re.compile(r"^(?:FAILED|ERROR) (\S+)(?: - (\w+(?:\.\w+)*))?", re.M)
RUFF = re.compile(r"^(\S+?\.\w+):\d+:\d+: ([A-Z]+\d+) ", re.M)
MYPY = re.compile(r"^(\S+?\.\w+):\d+: error: .*\[([a-z-]+)\]\s*$", re.M)

NOISE = [
    (re.compile(r"pytest-cache-files-\w+"), "pytest-cache-files-<一時>"),
    (re.compile(r"\btmp[a-z0-9_]{6,}\b"), "<一時>"),
    (re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"), "<ID>"),
    (re.compile(r"/home/runner/work/_temp/\S+"), "<一時>"),
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?Z?"), "<時刻>"),
    (re.compile(r"/(?:tmp|var/folders|private/var)/\S+"), "<一時>"),
    (re.compile(r"0x[0-9a-fA-F]+"), "<番地>"),
    (re.compile(r"\b[0-9a-f]{7,40}\b"), "<ID>"),
    (re.compile(r"\d+"), "<数>"),
]
TAIL_LINES = 20


@dataclass(frozen=True)
class Fingerprint:
    kind: str
    signature: list[str]
    id: str


def _normalise(line: str) -> str:
    for pattern, repl in NOISE:
        line = pattern.sub(repl, line)
    return line.strip()


def _make(kind: str, signature: list[str]) -> Fingerprint:
    digest = hashlib.sha256((kind + "\n" + "\n".join(signature)).encode("utf-8")).hexdigest()[:16]
    return Fingerprint(kind=kind, signature=signature, id=digest)


def slo_fingerprint(slo: str) -> Fingerprint:
    """SLO の予算の知らせは、SLO の名前だけで決める。数値（減る速さ・残り）が違っても同じ失敗として 1 つにまとめる。"""
    return _make("slo", [slo])


def eval_fingerprint(names: list[str]) -> Fingerprint:
    """評価の回帰は、悪くなった項目の名前だけで決める。点が違っても同じ項目なら同じ失敗として 1 つにまとめる。"""
    return _make("eval", sorted(set(names)))


def strip_line_stamps(log: str) -> str:
    """行の頭の時刻を消す（GitHub Actions のログ）。"""
    return LINE_STAMP.sub("", log)


def fingerprint(kind: str, log: str) -> Fingerprint:
    """kind は失敗した場所（ci・agent_error など）。ログから分かればもっと細かい種類にする。"""
    log = strip_line_stamps(log)
    if found := sorted(set(EMULATOR.findall(log))):
        return _make("emulator_unsupported", found)
    if found := sorted({f"{test} {error or ''}".strip() for test, error in PYTEST_FAILED.findall(log)}):
        return _make("test", found)
    if found := sorted({f"{path} {code}" for path, code in MYPY.findall(log)}):
        return _make("type", found)
    if found := sorted({f"{path} {code}" for path, code in RUFF.findall(log)}):
        return _make("lint", found)
    lines = [n for n in (_normalise(line) for line in log.splitlines()) if n]
    return _make(kind, lines[-TAIL_LINES:])
