"""評価の実験の結果から、設定の直しの案を出す（docs/evaluation.md の「設定の直しの案と採用」、M17・#119）。

案にするかはプログラムが機械の採点だけで決める（core.proposals.judge）。案は <root>/proposals/ に置くだけで、
本番の設定（<root>/config/active.json）には触れない。本番を変えるのは、人が画面か API で採用したときだけ。
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from application_creator.adapters import proposals as store
from application_creator.core.config_diff import apply_diff
from application_creator.core.evaluation import ExperimentResults
from application_creator.core.proposals import (
    DEFAULT_POLICY,
    Judgement,
    Proposal,
    ProposalPolicy,
    judge,
    production_version,
    proposal_id,
)
from application_creator.core.telemetry import config_version
from application_creator.evaluation.suites import SuiteError, load_config
from application_creator.roles import config_snapshot

log = logging.getLogger("application_creator.evaluation")


@dataclass(frozen=True)
class Considered:
    """案の候補 1 つ：決めた結果と、案にしたなら置いた案（もうあったら saved は False）。"""

    candidate: str
    judgement: Judgement
    proposal: Proposal | None
    saved: bool


def load_results(root: Path, experiment_id: str) -> ExperimentResults:
    path = root / "experiments" / experiment_id / "results.json"
    try:
        return ExperimentResults.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SuiteError(f"実験 {experiment_id} の結果を読めない（{path}）") from exc


def propose(
    *,
    root: Path,
    evals: Path,
    experiment_id: str,
    baseline: str = "baseline",
    policy: ProposalPolicy = DEFAULT_POLICY,
    now: Callable[[], float] = time.time,
) -> list[Considered]:
    """実験の中の、基準でない設定を 1 つずつ基準と比べ、決まりを満たすものを案として置く。

    設定の JSON（evals/configs/）かコードが実験のときと変わっていれば（設定のバージョンが合わなければ）、
    案にしない。差分を当てた本番の設定が基準と同じものも、案にしない。
    """
    root = root.resolve()
    results = load_results(root, experiment_id)
    if baseline not in results.configs:
        raise SuiteError(f"実験 {experiment_id} に基準の設定 {baseline} が無い")
    snapshot = config_snapshot()
    configs = {name: load_config(evals, name) for name in results.configs}
    for name, config in configs.items():
        version = config_version(apply_diff(snapshot, config.diff, config.fake if results.fake else None))[0]
        if version != results.configs[name]:
            raise SuiteError(f"設定 {name} の中身が実験のときと違う（設定の JSON かコードが変わった）。実験をやり直す")
    base_version = production_version(snapshot, configs[baseline].diff)
    out = []
    for name, config in configs.items():
        if name == baseline:
            continue
        judgement = judge(results, baseline, name, policy)
        after = production_version(snapshot, config.diff)
        if judgement.proposable and after == base_version:
            judgement = judgement.model_copy(
                update={
                    "proposable": False,
                    "reasons": ["本番に当てると基準と同じ設定になる（作り物の台本だけが違う）"],
                }
            )
        if not judgement.proposable or judgement.evidence is None:
            log.info("%s は案にしない：%s", name, "／".join(judgement.reasons))
            out.append(Considered(name, judgement, None, False))
            continue
        proposal = Proposal(
            id=proposal_id(experiment_id, name),
            experiment_id=experiment_id,
            suite=results.suite,
            fake=results.fake,
            created_at=now(),
            policy=policy,
            baseline=baseline,
            baseline_version=base_version,
            candidate=name,
            candidate_description=config.description,
            diff=config.diff,
            candidate_version=after,
            experiment_versions={baseline: results.configs[baseline], name: results.configs[name]},
            evidence=judgement.evidence,
        )
        saved = store.save_new(root, proposal)
        log.info("%s を案にした（%s）%s", name, proposal.id, "" if saved else "。もうあったので置き直さない")
        out.append(Considered(name, judgement, proposal, saved))
    return out
