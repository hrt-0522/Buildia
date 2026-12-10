"""問題のセットと比べる設定を読む。版ごとの中身のハッシュを台帳（evals/suites.lock.json）と照らす。"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from application_creator.core.evaluation import SUITE_REF, EvalConfig, Problem

LOCK_FILE = "suites.lock.json"
IGNORED = {"__pycache__", ".DS_Store", ".pytest_cache"}
DEFAULT_EVALS = Path(__file__).resolve().parents[3] / "evals"  # リポジトリの evals/（src の形で動かすとき）


class SuiteError(ValueError):
    pass


@dataclass(frozen=True)
class SuiteProblem:
    problem: Problem
    folder: Path

    @property
    def prompt(self) -> str:
        """役に見せるもの：要求書か Issue の本文。"""
        name = "request.md" if self.problem.kind == "request" else "issue.md"
        return (self.folder / name).read_text(encoding="utf-8")


def parse_ref(ref: str) -> tuple[str, int]:
    match = SUITE_REF.match(ref)
    if not match:
        raise SuiteError(f"問題のセットは <名前>@v<版> で書く（{ref}）")
    return match.group("name"), int(match.group("version"))


def suite_dir(evals: Path, ref: str) -> Path:
    name, version = parse_ref(ref)
    return evals / "suites" / name / f"v{version}"


def _files(folder: Path) -> list[Path]:
    return sorted(
        p
        for p in folder.rglob("*")
        if p.is_file() and not (IGNORED & set(p.relative_to(folder).parts)) and p.suffix != ".pyc"
    )


def digest(folder: Path) -> str:
    """フォルダの中身の SHA-256（相対パスと中身の SHA-256 を、パスの順に並べたもの）。"""
    outer = hashlib.sha256()
    for path in _files(folder):
        rel = path.relative_to(folder).as_posix()
        outer.update(f"{rel}\0{hashlib.sha256(path.read_bytes()).hexdigest()}\n".encode())
    return outer.hexdigest()


def read_lock(evals: Path) -> dict[str, str]:
    path = evals / LOCK_FILE
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(k): str(v) for k, v in data.get("suites", {}).items()}


def _write_lock(evals: Path, lock: dict[str, str]) -> None:
    text = json.dumps({"suites": dict(sorted(lock.items()))}, ensure_ascii=False, indent=2) + "\n"
    (evals / LOCK_FILE).write_text(text, encoding="utf-8")


def versions(evals: Path) -> list[str]:
    """evals/suites/ にある版（<名前>@v<版>）。"""
    root = evals / "suites"
    if not root.is_dir():
        return []
    return sorted(
        f"{s.name}@{v.name}"
        for s in root.iterdir()
        if s.is_dir()
        for v in s.iterdir()
        if v.is_dir() and v.name.startswith("v") and v.name[1:].isdigit()
    )


def check_lock(evals: Path) -> list[str]:
    """台帳と合わないもの。どの版も台帳にあり、中身が変わっていないこと。台帳の版が消えていないこと。"""
    lock = read_lock(evals)
    problems = []
    for ref in versions(evals):
        if ref not in lock:
            problems.append(f"{ref} が台帳に無い。tools/lock_suite.py {ref} で足す")
        elif digest(suite_dir(evals, ref)) != lock[ref]:
            problems.append(f"{ref} の中身が変わった。一度使った版は書き換えない。直すなら新しい版を作る")
    problems += [f"台帳の {ref} のフォルダが無い" for ref in lock if not suite_dir(evals, ref).is_dir()]
    return problems


def add_to_lock(evals: Path, ref: str) -> str:
    """新しい版を台帳に足す。もう台帳にあって中身が違えば断る（書き換えを見逃さない）。"""
    folder = suite_dir(evals, ref)
    if not folder.is_dir():
        raise SuiteError(f"{folder} が無い")
    load_problems(evals, ref, locked=False)  # 形の検査を通ったものだけを足す
    lock = read_lock(evals)
    found = digest(folder)
    if ref in lock and lock[ref] != found:
        raise SuiteError(f"{ref} はもう台帳にあり、中身が違う。一度使った版は書き換えず、新しい版を作る")
    lock[ref] = found
    _write_lock(evals, lock)
    return found


def _problem(folder: Path) -> Problem:
    try:
        problem = Problem.model_validate_json((folder / "problem.json").read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        raise SuiteError(f"{folder}/problem.json を読めない：{exc}") from exc
    if problem.name != folder.name:
        raise SuiteError(f"{folder}/problem.json の name（{problem.name}）がフォルダの名前と違う")
    need = ["request.md"] if problem.kind == "request" else ["issue.md", "seed"]
    if missing := [n for n in need if not (folder / n).exists()]:
        raise SuiteError(f"{folder} に {', '.join(missing)} が無い")
    if not (folder / "hidden").is_dir() or not _files(folder / "hidden"):
        raise SuiteError(f"{folder}/hidden に受け入れテストが無い")
    return problem


def load_problems(evals: Path, ref: str, *, locked: bool = True) -> list[SuiteProblem]:
    """問題のセットの版を読む。locked なら、台帳にあって中身が同じ版だけを読む。"""
    folder = suite_dir(evals, ref)
    if not folder.is_dir():
        raise SuiteError(f"問題のセット {ref} が無い（{folder}）")
    if locked:
        lock = read_lock(evals)
        if ref not in lock:
            raise SuiteError(f"{ref} が台帳に無い。tools/lock_suite.py {ref} で足してから使う")
        if digest(folder) != lock[ref]:
            raise SuiteError(f"{ref} の中身が台帳と違う。一度使った版は書き換えない")
    found = [SuiteProblem(_problem(p), p) for p in sorted(folder.iterdir()) if p.is_dir()]
    if not found:
        raise SuiteError(f"{ref} に問題が無い")
    return found


def load_config(evals: Path, name: str) -> EvalConfig:
    path = evals / "configs" / f"{name}.json"
    try:
        config = EvalConfig.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        raise SuiteError(f"設定 {name} を読めない（{path}）：{exc}") from exc
    if config.name != name:
        raise SuiteError(f"{path} の name（{config.name}）がファイルの名前と違う")
    return config
