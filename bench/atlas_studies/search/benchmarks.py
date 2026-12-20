"""Paired digits controls. Freeze all splits before the first holdout prediction."""

from __future__ import annotations

from copy import deepcopy
from statistics import mean

from .engine import Node, Proposal, SearchPolicy, SearchResult, random_parents, run_search
from .lineage import (
    RIDGE,
    KernelSearch,
    Split,
    data_digest,
    digest,
    environment,
    rank_papers,
    selected_rules,
    validate_seeds,
)

SEEDS = tuple(range(701, 713))
REPLACE_SEEDS = tuple(range(801, 813))
TOL = 1e-12
SEARCH_ARMS = {
    "linear": ("线性核", 1),
    "fixed": ("固定组合核", 1),
    "rbf": ("固定纯高斯核", 1),
    "first": ("首代即停", 10),
    "random": ("随机父代", 28),
    "evolved": ("验证择优", 28),
}
REPLACE_ARMS = {"standard": ("保留线性核", 28), "replace": ("首代引入纯高斯核", 28), "fixed": ("固定纯高斯核", 1)}


def _choice(node: Node, checks: int = 0) -> dict:
    return {
        "winner": node.id,
        "features": list(node.features),
        "generation": node.generation,
        "validation": node.model.score,
        "alignments": checks,
    }


def _plan(x, y, seed: int, rules: tuple[str, ...], replacement: bool) -> tuple[dict, Split, dict[str, Node]]:
    split = Split.create(y, seed)
    study = KernelSearch(x, y, split, rules)
    row: dict = {"seed": seed, "split_sha256": split.describe()["split_sha256"], "arms": {}, "paths": {}}
    winners = {}

    def record(name: str, path: SearchResult) -> None:
        if len(path.nodes) != 28 or any(len(step.children) != 9 for step in path.rounds):
            raise RuntimeError("对照实验每组须有一个基线和三代各九个不同的候选")
        row["paths"][name] = [node.trace() for node in path.nodes]
        winners[name] = path.winner
        row["arms"][name] = _choice(path.winner, path.checks)

    standard = SearchPolicy(study.propose)
    if replacement:
        original = run_search(study.fit, standard)
        variant = run_search(study.fit, SearchPolicy(study.replace))
        record("standard", original)
        record("replace", variant)
        changes = [
            (a.features, b.features)
            for a, b in zip(original.nodes[:10], variant.nodes[:10], strict=True)
            if a.features != b.features
        ]
        if changes != [(("linear", "rff128"), ("rbf2",))]:
            raise RuntimeError("首代对照偏离单项替换协议")
        # This counterfactual has a one-fit budget. Reuse the already fitted pure kernel.
        winners["fixed"] = next(n for n in variant.nodes if n.features == ("rbf2",))
        row["fixed"] = _choice(winners["fixed"])
    else:
        first = run_search(study.fit, standard, generations=1)
        fixed = next(n for n in first.nodes if n.features == ("linear", "rbf2"))
        pure = Node("RBF", 0, None, Proposal(("rbf2",), operation="baseline"), study.fit(("rbf2",)))
        winners.update(linear=first.nodes[0], fixed=fixed, rbf=pure, first=first.winner)
        row["arms"].update({name: _choice(n, first.checks if name == "first" else 0) for name, n in winners.items()})
        randomized = SearchPolicy(study.propose, select_parents=random_parents(seed))
        evolved = run_search(study.fit, standard, prefix=first)
        control = run_search(study.fit, randomized, prefix=first)
        record("evolved", evolved)
        record("random", control)
        later = {frozenset(n.features) for n in control.nodes[10:]}
        row["shared_later"] = sum(frozenset(n.features) in later for n in evolved.nodes[10:])
    row["fits"] = study.fits
    return row, split, winners


def _arm(row: dict, name: str) -> dict:
    return row["fixed"] if name == "fixed" and "fixed" in row else row["arms"][name]


def _compare(rows: list[dict], method: str, control: str, extra_fits: int) -> dict:
    def diffs(metric: str) -> list[float]:
        return [_arm(r, method)[metric] - _arm(r, control)[metric] for r in rows]

    d, acc, val = diffs("score"), diffs("accuracy"), diffs("validation")
    return {
        "wins": sum(v < -TOL for v in d),
        "ties": sum(abs(v) <= TOL for v in d),
        "losses": sum(v > TOL for v in d),
        "delta": mean(d),
        "range": [min(d), max(d)],
        "accuracy_delta": mean(acc),
        "accuracy_wins": sum(v > TOL for v in acc),
        "accuracy_losses": sum(v < -TOL for v in acc),
        "validation_delta": mean(val),
        "validation_wins": sum(v < -TOL for v in val),
        "extra_fits": extra_fits,
    }


def _summarize(rows: list[dict], replacement: bool) -> dict:
    arms = REPLACE_ARMS if replacement else SEARCH_ARMS
    method = "replace" if replacement else "evolved"
    summary: dict = {"n": len(rows), "arms": {}, "comparisons": {}, "actual_fits": sum(row["fits"] for row in rows)}
    for key, (label, fits) in arms.items():
        values = [_arm(r, key) for r in rows]
        means = {k: mean(v[k] for v in values) for k in ("score", "accuracy", "validation", "alignments")}
        summary["arms"][key] = dict(
            label=label,
            fits=fits,
            **means,
            later_winners=sum(v["generation"] > 1 for v in values),
            pure_winners=sum(v["features"] == ["rbf2"] for v in values),
        )
        if key != method:
            summary["comparisons"][key] = _compare(rows, method, key, arms[method][1] - fits)
    if replacement:
        summary["fixed"] = summary["arms"].pop("fixed")
    else:
        summary["shared_later"] = mean(row["shared_later"] for row in rows)
    return summary


def _benchmark(seeds, replacement: bool, on_freeze) -> dict:
    validate_seeds(seeds)
    if on_freeze is not None and not callable(on_freeze):
        raise ValueError("冻结回调必须可调用")

    from sklearn.datasets import load_digits
    from threadpoolctl import threadpool_limits

    x, y = load_digits(return_X_y=True)
    rules = selected_rules(rank_papers())
    report: dict = {
        "version": "atlas-replace-2" if replacement else "atlas-search-2",
        "task": "digits",
        "metric": "MSE",
        "direction": "lower",
        "seeds": list(seeds),
        "environment": environment(),
        "protocol": {"ridge": RIDGE, "beam": 3, "generations": 3, "rules": list(rules), "tolerance": TOL},
        "rows": [],
    }
    if replacement:
        report["protocol"].update(removed=["linear", "rff128"], added=["rbf2"], gamma=2)
    else:
        report["protocol"]["random_stream"] = 7531
    with threadpool_limits(limits=1, user_api="blas"):
        pending = [_plan(x, y, seed, rules, replacement) for seed in report["seeds"]]
        report["rows"] = [row for row, _, _ in pending]
        report["decision_sha256"] = digest(report["rows"])
        if on_freeze is not None:
            on_freeze(deepcopy(report))
        for row, split, winners in pending:
            for name, metrics in split.evaluate(x, y, winners).items():
                _arm(row, name).update(metrics)
    report["data_sha256"] = data_digest(x, y)
    report["results_sha256"] = digest(report["rows"])
    report["summary"] = _summarize(report["rows"], replacement)
    return report


def run(seeds=SEEDS, *, on_freeze=None) -> dict:
    """Compare validation-selected parents against randomized parents and fixed controls."""
    return _benchmark(seeds, False, on_freeze)


def benchmark_replacement(seeds=REPLACE_SEEDS, *, on_freeze=None) -> dict:
    """Substitute one first-generation slot and allow its descendants to compete."""
    return _benchmark(seeds, True, on_freeze)
