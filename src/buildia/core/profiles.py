"""型（プロファイル、M20 #238、ADR 0065）：種類と言語ごとの作り方の 1 組。

型は `buildia/profiles/<名前>/v<版>/` に置く。中身は次のとおり。

- `profile.json`：型の情報（Profile）。いつ選ぶか・コマンド・通信先・憲章の確かめ方
- `rules.md`：その言語・種類に特有の規則（役が読む）
- `Dockerfile`：役のコンテナに、この型の道具を入れる層（`ARG BASE` / `FROM ${BASE}` … `USER agent`）。
  プロダクトの `.baton/Dockerfile` にそのまま写す
- `template/`：土台役が写すひな形のファイル

一度使った版は書き換えない（評価の問題のセットと同じ。ADR 0049）。直すなら新しい版を作り、
`tools/lock_profile.py <名前>@v<版>` で台帳（`profiles.lock.json`）に足す。
"""

import hashlib
import json
import re
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from buildia.core.charter import RULE_IDS, rule
from buildia.core.models import Model

PROFILES_DIR = Path(__file__).resolve().parents[1] / "profiles"
LOCK_FILE = "profiles.lock.json"
PROFILE_FILE = "profile.json"
RULES_FILE = "rules.md"
DOCKERFILE = "Dockerfile"
TEMPLATE_DIR = "template"
REF_PATTERN = r"^[a-z][a-z0-9-]*@v[1-9][0-9]*$"
_REF = re.compile(r"^(?P<name>[a-z][a-z0-9-]*)@v(?P<version>[1-9][0-9]*)$")
IGNORED = {"__pycache__", ".DS_Store", ".pytest_cache", ".venv", ".mypy_cache", ".ruff_cache"}

Kind = Literal["service", "web", "mcp", "mobile", "desktop", "cli"]


class ProfileError(ValueError):
    pass


class CharterCheck(Model):
    how: Literal["buildia", "command", "not_applicable"]
    command: str = Field(default="", description="how が command のとき、プロダクトの根で動かすコマンド")
    reason: str = Field(default="", description="how が not_applicable のときの理由（ほかのときは補足）")


class ProfileCommands(Model):
    """`docs/baton/project.json` の同じ名前の項目に、土台役がそのまま書くコマンド。"""

    setup: str = ""
    test: str = Field(min_length=1)
    format: str = Field(min_length=1)
    e2e: str = Field(min_length=1)
    bench: str = Field(min_length=1)
    contract: str = Field(min_length=1)


class Profile(Model):
    name: str = Field(pattern=r"^[a-z][a-z0-9-]*$")
    version: int = Field(ge=1)
    kind: Kind
    summary: str = Field(min_length=1, description="何を作る型か（1 行）")
    use_when: str = Field(min_length=1, description="基本設計役がこの型を選ぶとき")
    languages: list[str] = Field(min_length=1)
    has_ui: bool = Field(description="画面があるか（無ければ憲章の C7 を対象外にできる）")
    exposes_api: bool = Field(
        description="外に約束（HTTP の API・MCP の道具）を出すか（無ければ C1・C4 を対象外にできる）"
    )
    commands: ProfileCommands
    egress: list[str] = Field(default_factory=list, description="役のコンテナに足す通信先（パッケージの置き場など）")
    required_files: list[str] = Field(
        default_factory=list, description="プロダクトに無ければならないファイル（template/ にあるもの）"
    )
    charter: dict[str, CharterCheck] = Field(description="憲章の約束ごとの確かめ方。すべての約束を書く")

    @property
    def ref(self) -> str:
        return f"{self.name}@v{self.version}"

    @model_validator(mode="after")
    def _charter_is_complete(self) -> "Profile":
        problems = charter_problems(self)
        if problems:
            raise ValueError("；".join(problems))
        return self


def charter_problems(profile: Profile) -> list[str]:
    problems = []
    if lacking := [i for i in RULE_IDS if i not in profile.charter]:
        problems.append(f"憲章の確かめ方が無い約束：{', '.join(lacking)}")
    if unknown := sorted(set(profile.charter) - set(RULE_IDS)):
        problems.append(f"憲章に無い約束：{', '.join(unknown)}")
    for rule_id, check in profile.charter.items():
        if rule_id not in RULE_IDS:
            continue
        r = rule(rule_id)
        if check.how == "command" and not check.command.strip():
            problems.append(f"{rule_id}：command なのにコマンドが空")
        if check.how == "not_applicable":
            allowed = (r.ui_only and not profile.has_ui) or (r.api_only and not profile.exposes_api)
            if not allowed:
                problems.append(
                    f"{rule_id}：この型では対象外にできない（画面の無い型の C7、約束を出さない型の C1・C4 だけ）"
                )
            elif not check.reason.strip():
                problems.append(f"{rule_id}：対象外の理由が空")
        if check.how == "buildia" and r.check != "buildia":
            problems.append(f"{rule_id}：Buildia の関門では確かめない約束。型のコマンドを決める")
    return problems


def parse_profile_ref(ref: str) -> tuple[str, int]:
    m = _REF.match(ref)
    if not m:
        raise ProfileError(f"型は <名前>@v<版> で書く（{ref}）")
    return m.group("name"), int(m.group("version"))


def profile_dir(root: Path, ref: str) -> Path:
    name, version = parse_profile_ref(ref)
    return root / name / f"v{version}"


def load_profile(root: Path, ref: str) -> Profile:
    path = profile_dir(root, ref) / PROFILE_FILE
    if not path.is_file():
        raise ProfileError(f"型 {ref} が無い")
    return Profile.model_validate_json(path.read_text(encoding="utf-8"))


def versions(root: Path) -> list[str]:
    if not root.is_dir():
        return []
    return sorted(
        f"{p.name}@{v.name}"
        for p in root.iterdir()
        if p.is_dir() and not p.name.startswith(("_", "."))
        for v in p.iterdir()
        if v.is_dir() and v.name.startswith("v") and v.name[1:].isdigit()
    )


def catalog(root: Path = PROFILES_DIR) -> list[Profile]:
    """選べる型の一覧（名前ごとに新しい版だけ）。"""
    latest: dict[str, Profile] = {}
    for ref in versions(root):
        p = load_profile(root, ref)
        if p.name not in latest or p.version > latest[p.name].version:
            latest[p.name] = p
    return [latest[n] for n in sorted(latest)]


def render_catalog(root: Path = PROFILES_DIR) -> str:
    """基本設計役に見せる型の一覧（md の表）。"""
    lines = ["| 型 | 作るもの | 言語 | 選ぶとき |", "|---|---|---|---|"]
    lines += [f"| `{p.ref}` | {p.summary} | {'・'.join(p.languages)} | {p.use_when} |" for p in catalog(root)]
    return "\n".join(lines)


def check_profile(folder: Path) -> list[str]:
    """型のフォルダの形。問題の一覧を返す（無ければ空）。"""
    path = folder / PROFILE_FILE
    if not path.is_file():
        return [f"{folder.name}：{PROFILE_FILE} が無い"]
    try:
        profile = Profile.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        return [f"{PROFILE_FILE}：{'.'.join(str(p) for p in e['loc']) or '全体'}：{e['msg']}" for e in exc.errors()]
    problems = []
    if (folder.parent.name, folder.name) != (profile.name, f"v{profile.version}"):
        problems.append(f"フォルダ {folder.parent.name}/{folder.name} が {profile.ref} と合わない")
    if not (folder / RULES_FILE).is_file():
        problems.append(f"{RULES_FILE} が無い")
    problems += dockerfile_problems(folder / DOCKERFILE)
    template = folder / TEMPLATE_DIR
    if not template.is_dir():
        problems.append(f"{TEMPLATE_DIR}/ が無い")
    problems += [f"{TEMPLATE_DIR}/{rel} が無い" for rel in profile.required_files if not (template / rel).is_file()]
    return problems


def dockerfile_problems(path: Path) -> list[str]:
    if not path.is_file():
        return [f"{DOCKERFILE} が無い"]
    text = path.read_text(encoding="utf-8")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    problems = []
    if "ARG BASE" not in lines or not any(ln.startswith("FROM ${BASE}") or ln.startswith("FROM $BASE") for ln in lines):
        problems.append(f"{DOCKERFILE} は ARG BASE と FROM ${{BASE}} で始める（役の土台のイメージに重ねる）")
    if not lines or lines[-1] != "USER agent":
        problems.append(f"{DOCKERFILE} の最後は USER agent にする（役はふつうのユーザーで動く）")
    return problems


def _files(folder: Path) -> list[Path]:
    return sorted(
        p
        for p in folder.rglob("*")
        if p.is_file() and not (IGNORED & set(p.relative_to(folder).parts)) and p.suffix != ".pyc"
    )


def digest(folder: Path) -> str:
    outer = hashlib.sha256()
    for path in _files(folder):
        rel = path.relative_to(folder).as_posix()
        outer.update(f"{rel}\0{hashlib.sha256(path.read_bytes()).hexdigest()}\n".encode())
    return outer.hexdigest()


def read_lock(root: Path) -> dict[str, str]:
    path = root / LOCK_FILE
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(k): str(v) for k, v in data.get("profiles", {}).items()}


def check_lock(root: Path) -> list[str]:
    """台帳と合わないもの。どの版も台帳にあり、中身が変わっていない。台帳の版が消えていない。"""
    lock = read_lock(root)
    found = versions(root)
    problems = [f"{ref} が台帳に無い。tools/lock_profile.py {ref} で足す" for ref in found if ref not in lock]
    problems += [
        f"{ref} の中身が台帳と違う。使った版は書き換えない。新しい版を作る"
        for ref in found
        if ref in lock and digest(profile_dir(root, ref)) != lock[ref]
    ]
    problems += [f"{ref} が台帳にあるのに無い" for ref in lock if ref not in found]
    return problems


def add_to_lock(root: Path, ref: str) -> str:
    folder = profile_dir(root, ref)
    if problems := check_profile(folder):
        raise ProfileError(f"{ref} の形が正しくない：" + "；".join(problems))
    lock = read_lock(root)
    found = digest(folder)
    if ref in lock and lock[ref] != found:
        raise ProfileError(f"{ref} はもう台帳にあり、中身が違う。新しい版を作る")
    lock[ref] = found
    text = json.dumps({"profiles": dict(sorted(lock.items()))}, ensure_ascii=False, indent=2) + "\n"
    (root / LOCK_FILE).write_text(text, encoding="utf-8")
    return found
