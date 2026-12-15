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

from buildia.core.charter import CHARTER_FILE, RULE_IDS, render_charter, rule
from buildia.core.egress import name_problem, normalize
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


class ProfileDeploy(Model):
    """配達（M23 #251、基本設計書 11.10）：ひな形を、そのまま動かせるイメージにする作り方。"""

    dockerfile: str = Field(
        default="Dockerfile", min_length=1, description="動かすための Dockerfile（ひな形の中。役の道具の層とは別）"
    )
    port: int = Field(ge=1, le=65535, description="アプリがコンテナの中で待ち受けるポート")
    health: str = Field(pattern=r"^/", description="生きているかを見る道（200 を返す）")
    mcp_path: str | None = Field(
        default=None, pattern=r"^/", description="MCP サーバーの型なら、その道（Claude Code からつなぐ 1 行に使う）"
    )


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
    deploy: ProfileDeploy | None = Field(default=None, description="配達の作り方。無ければ配達しない（v3 より前）")

    @property
    def ref(self) -> str:
        return f"{self.name}@v{self.version}"

    @model_validator(mode="after")
    def _charter_is_complete(self) -> "Profile":
        problems = charter_problems(self)
        problems += [
            f"egress の {host!r} は通せない名前（{reason}）"
            for host in self.egress
            if (reason := name_problem(normalize(host)))
        ]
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


def egress_hosts(root: Path = PROFILES_DIR) -> tuple[str, ...]:
    """どの型が要る通信先も、まとめたもの（#240）。本物の役のプロキシに足す。

    プロキシは Mac に 1 つで、プロダクトごとに分けない。型の通信先はパッケージの置き場など、Buildia が
    型に書いたものだけなので、まとめて許してよい。
    """
    return tuple(sorted({normalize(h) for ref in versions(root) for h in load_profile(root, ref).egress}))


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
    if profile.deploy is not None:
        if profile.deploy.dockerfile not in profile.required_files:
            problems.append(f"配達の {profile.deploy.dockerfile} を required_files に入れる（消させない）")
        elif not (template / profile.deploy.dockerfile).is_file():
            problems.append(f"配達の {TEMPLATE_DIR}/{profile.deploy.dockerfile} が無い")
    workflows = sorted((template / ".github" / "workflows").glob("*.y*ml")) if template.is_dir() else []
    if not any(runs_on_every_push(w.read_text(encoding="utf-8")) for w in workflows):
        problems.append(
            "ひな形の CI が、どのブランチの push でも動かない。main とぶつかった PR では pull_request の"
            "ワークフローが動かないので、push をブランチで絞らない（#244）"
        )
    return problems


_INLINE_PUSH = re.compile(r"^on:\s*(\[[^\]]*\bpush\b[^\]]*\]|push)\s*$", re.M)


def runs_on_every_push(workflow: str) -> bool:
    """ワークフローが、ブランチを絞らない push で動くか（`on: [push, …]`・`on: push`・`push:` だけの行）。"""
    if _INLINE_PUSH.search(workflow):
        return True
    lines = workflow.splitlines()
    for i, line in enumerate(lines):
        if line.strip() not in ("push:", "push: {}", "push: null", "push: ~"):
            continue
        indent = len(line) - len(line.lstrip())
        rest = [ln for ln in lines[i + 1 :] if ln.strip() and not ln.strip().startswith("#")]
        nested = rest[0] if rest else ""
        deeper = len(nested) - len(nested.lstrip()) > indent
        if not (deeper and nested.strip().startswith(("branches", "branches-ignore"))):
            return True
    return False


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


# 機能のグラフでの使い方（#239）：基本設計役が選び、ランナーが置き、土台役が型のとおりに埋める

CHOICE_FILE = "profile.json"  # docs/baton/<機能>/profile.json
PRODUCT_PROFILE_DIR = ".baton/profile"  # プロダクトに置く型の写し（profile.json と rules.md）
PRODUCT_DOCKERFILE = ".baton/Dockerfile"


class ProfileChoice(Model):
    """基本設計役が選んだ型（docs/baton/<機能>/profile.json）。"""

    profile: str = Field(
        pattern=r"^$|^[a-z][a-z0-9-]*@v[1-9][0-9]*$",
        description="選んだ型（<名前>@v<版>）。合う型が無ければ空にし、reason にわけを書く（人が型を足すか決める）",
    )
    reason: str = Field(min_length=1, description="この型を選んだ理由。空のときは、合う型が無いわけ")


def choice_problems(choice: ProfileChoice, worktree: Path | None = None, root: Path = PROFILES_DIR) -> list[str]:
    """選びの検査。型の前に作ったプロダクト（project.json があり profile が空）は、選ばないままでよい。"""
    if not choice.profile and worktree is not None and _made_before_profiles(worktree):
        return []
    if not choice.profile:
        return [f"合う型が無い：{choice.reason}。人が型を足すか、要求を変えるかを決める"]
    if choice.profile not in versions(root):
        known = "、".join(p.ref for p in catalog(root))
        return [f"型 {choice.profile} は無い。選べるのは {known}"]
    return []


def _made_before_profiles(worktree: Path) -> bool:
    path = worktree / "docs" / "baton" / "project.json"
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    return isinstance(data, dict) and not data.get("profile")


def materialize(root: Path, ref: str, worktree: Path) -> list[str]:
    """選んだ型をプロダクトに置く。書いたファイル（相対パス）を返す。

    - 憲章 `.baton/charter.md`、型の写し `.baton/profile/`（profile.json・rules.md）、役のイメージの層
      `.baton/Dockerfile` は、型のとおりに置く（前の機能のものがあれば置き直す）
    - ひな形 `template/` のファイルは、まだ無いものだけを置く（前の機能のコードを書き換えない）
    """
    folder = profile_dir(root, ref)
    load_profile(root, ref)
    fixed = {
        CHARTER_FILE: render_charter().encode(),
        f"{PRODUCT_PROFILE_DIR}/{PROFILE_FILE}": (folder / PROFILE_FILE).read_bytes(),
        f"{PRODUCT_PROFILE_DIR}/{RULES_FILE}": (folder / RULES_FILE).read_bytes(),
        PRODUCT_DOCKERFILE: (folder / DOCKERFILE).read_bytes(),
    }
    written = []
    for rel, data in fixed.items():
        target = worktree / rel
        if not target.exists() or target.read_bytes() != data:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            written.append(rel)
    template = folder / TEMPLATE_DIR
    for path in _files(template):
        rel = path.relative_to(template).as_posix()
        target = worktree / rel
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
        written.append(rel)
    return written


def product_profile_problems(worktree: Path, project: object) -> list[str]:
    """土台役が型のとおりに埋めたか（型を置いたプロダクトだけ）。型を置いていなければ何も見ない。"""
    placed = worktree / PRODUCT_PROFILE_DIR / PROFILE_FILE
    if not placed.is_file():
        return []
    profile = Profile.model_validate_json(placed.read_text(encoding="utf-8"))
    data = project if isinstance(project, dict) else {}
    problems = []
    if data.get("profile") != profile.ref:
        problems.append(
            f"profile が {profile.ref} ではない（型の写し {PRODUCT_PROFILE_DIR}/{PROFILE_FILE} と合わせる）"
        )
    c = profile.commands
    wanted = {
        "setup_command": c.setup,
        "test_command": c.test,
        "format_command": c.format,
        "e2e_command": c.e2e,
        "bench_command": c.bench,
        "contract_command": c.contract,
    }
    problems += [
        f"{key} が型のコマンドと違う（型：{value!r}）" for key, value in wanted.items() if data.get(key, "") != value
    ]
    problems += [
        f"{rel} が無い（型 {profile.ref} のひな形にある）"
        for rel in profile.required_files
        if not (worktree / rel).is_file()
    ]
    template_docker = PROFILES_DIR / profile.name / f"v{profile.version}" / DOCKERFILE
    docker = worktree / PRODUCT_DOCKERFILE
    if template_docker.is_file() and (not docker.is_file() or docker.read_bytes() != template_docker.read_bytes()):
        problems.append(f"{PRODUCT_DOCKERFILE} が型のものと違う。型のまま置く（道具を足すなら新しい型の版で）")
    charter = worktree / CHARTER_FILE
    if not charter.is_file() or charter.read_text(encoding="utf-8") != render_charter():
        problems.append(f"{CHARTER_FILE} が憲章と違う。Buildia が置いたまま残す")
    return problems
