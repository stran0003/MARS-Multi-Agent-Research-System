"""Compare a two-feature prior with memory-free diagnostics on two paired holdouts.

The default pair reproduces the historical curve experiment's feature mapping.
Only feature names enter the experiment. No memory store, code or run files are loaded.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from copy import deepcopy
from dataclasses import dataclass
from statistics import median

import numpy as np

from ..common import TASKS, Model, Samples, Task, correlation, fit, search, split, validate_seeds

SEEDS = tuple(range(16001, 16065))
PRIOR = ("x²", "x³")
ARMS = ("guided", "locked", "first", "random_pair", "partial")
COMPARISONS = {
    "primary": ("first", "guided"),
    "release": ("first", "locked"),
    "placebo": ("first", "random_pair"),
    "diagnosis": ("partial", "guided"),
}
SCENES = ("standard", "shift")
BUDGET = 2
REPEATS = 10_000
BOOT_SEED = 16100
TOL = 1e-12


def _projected(train: Samples, model: Model, options: tuple[str, ...]) -> np.ndarray:
    """Remove the current design span from all columns with one SVD per step."""
    design = train.design(model.features)
    u, singular, _ = np.linalg.svd(design, full_matrices=False)
    tol = np.finfo(singular.dtype).eps * max(design.shape)
    span = u[:, singular > tol * singular[0]]
    columns = np.column_stack([train.candidates[k] for k in options])
    remainder = columns - span @ (span.conj().T @ columns)
    # Avoid ranking rounding noise when a feature is already in the span.
    tiny = np.linalg.norm(remainder, axis=0) <= tol * np.linalg.norm(columns, axis=0)
    remainder[:, tiny] = 0
    return correlation(remainder, model.residual(train))


def _policy(arm: str, train: Samples, prior: Sequence[str], pair: list[str]):
    def select(step: int, model: Model, options: tuple[str, ...], corr: np.ndarray) -> tuple[int, dict]:
        rule = "residual"
        priority = corr
        eligible: Sequence[int] = range(len(options))
        if arm == "partial":
            rule = "projected"
            priority = _projected(train, model, options)
        elif arm == "locked" or (step == 1 and arm in ("first", "random_pair")):
            rule = "random_pair" if arm == "random_pair" else "history"
            allowed = pair if arm == "random_pair" else prior
            eligible = [i for i, key in enumerate(options) if key in allowed]
        # Break ties in candidate pool order, independent of the order of the prior.
        index = max(eligible, key=lambda i: priority[i])
        return index, {"rule": rule, "available": len(eligible), "priority": float(priority[index])}

    return select


@dataclass
class _Plan:
    row: dict
    models: dict[str, Model]
    holdout: Callable[[], Samples]
    pool: list[str]
    sizes: dict[str, int]


def _plan(task: Task, seed: int, prior: Sequence[str]) -> _Plan:
    train, valid, rng, holdout = split(task, seed, False)
    pool = list(train.candidates)
    if any(name not in train.candidates for name in prior):
        raise ValueError("历史特征必须来自曲线任务的候选库")
    indices = np.random.default_rng([seed, 706]).choice(len(pool), size=BUDGET, replace=False)
    pair = [pool[i] for i in sorted(indices)]
    baseline = fit(train, ())
    models = {"baseline": baseline}
    arms = {}
    for arm in ARMS:
        select = _policy(arm, train, prior, pair)
        model, steps = search(task, train, valid, baseline, seed, BUDGET, arm, rng, select=select)
        arms[arm] = {"steps": steps, "features": list(model.features), "validation": steps[-1]["best"]}
        models[arm] = model
    row = {
        "seed": seed,
        "random_pair": pair,
        "arms": arms,
        "baseline": {"validation": task.loss(baseline.residual(valid), valid.target)},
    }
    sizes = {"train": len(train.target), "validation": len(valid.target)}
    return _Plan(row, models, holdout, pool, sizes)


def _draws(n: int) -> np.ndarray:
    return np.random.default_rng(BOOT_SEED).integers(n, size=(REPEATS, n))


def compare(rows: list[dict], method: str, control: str, scene: str, *, draws: np.ndarray | None = None) -> dict:
    """Bootstrap seed-paired differences. Positive RMSE reductions favor the method."""
    gains = []
    examples = {"win": None, "tie": None, "loss": None}
    changed_first = changed_final = 0
    for row in sorted(rows, key=lambda r: r["seed"]):
        a, b = row["arms"][method], row["arms"][control]
        delta = b["scores"][scene] - a["scores"][scene]
        gains.append(delta)
        kind = "win" if delta > TOL else "loss" if delta < -TOL else "tie"
        if examples[kind] is None:
            examples[kind] = row["seed"]
        changed_first += int(a["steps"][0]["feature"] != b["steps"][0]["feature"])
        changed_final += int(set(a["features"]) != set(b["features"]))
    d = np.asarray(gains)
    draws = _draws(len(rows)) if draws is None else draws
    interval = np.quantile(d[draws].mean(axis=1), [0.025, 0.975])
    return {
        "method": method,
        "control": control,
        "examples": examples,
        "wins": int(np.sum(d > TOL)),
        "ties": int(np.sum(abs(d) <= TOL)),
        "losses": int(np.sum(d < -TOL)),
        "mean": float(np.mean(d)),
        "median": float(np.median(d)),
        "interval": interval.tolist(),
        "changed_first": changed_first,
        "changed_final": changed_final,
    }


def run(
    seeds: Sequence[int] = SEEDS,
    *,
    prior: Sequence[str] = PRIOR,
    on_freeze: Callable[[list[dict]], None] | None = None,
) -> dict:
    """Freeze all decisions before drawing either test regime for any seed."""
    ordered = sorted(validate_seeds(seeds, limit=128))
    if on_freeze is not None and not callable(on_freeze):
        raise ValueError("冻结回调必须可调用")
    if (
        not isinstance(prior, (list, tuple))
        or len(prior) != BUDGET
        or not all(isinstance(name, str) for name in prior)
        or len(set(prior)) != BUDGET
    ):
        raise ValueError("请提供两个不同的历史特征名")
    features = list(prior)
    task = TASKS["curve"]
    plans = [_plan(task, seed, features) for seed in ordered]
    pool = plans[0].pool
    if any(plan.pool != pool for plan in plans):
        raise ValueError("曲线任务各个种子的候选库不一致")
    rows = [plan.row for plan in plans]
    if on_freeze is not None:
        on_freeze(deepcopy(rows))

    # Replay the same seed stream, changing only the test curvature. No refits.
    for plan in plans:
        shifted = split(task, plan.row["seed"], True)[3]
        for scene, generate in zip(SCENES, (plan.holdout, shifted), strict=True):
            test = generate()
            plan.sizes["test"] = len(test.target)
            for name, model in plan.models.items():
                entry = plan.row["baseline"] if name == "baseline" else plan.row["arms"][name]
                entry.setdefault("scores", {})[scene] = task.loss(model.residual(test), test.target)

    draws = _draws(len(rows))
    scenes = {}
    for scene in SCENES:
        scores = {a: median(r["arms"][a]["scores"][scene] for r in rows) for a in ARMS}
        scores["baseline"] = median(r["baseline"]["scores"][scene] for r in rows)
        scenes[scene] = {
            "medians": scores,
            "comparisons": {k: compare(rows, *pair, scene, draws=draws) for k, pair in COMPARISONS.items()},
        }
    protocol = {
        "samples": plans[0].sizes,
        "pool": pool,
        "projections": {"per_seed": BUDGET, "columns_per_seed": 2 * len(pool) - 1},
        "fits": {"shared_baseline": 1, "per_arm": BUDGET, "total": len(rows) * (1 + BUDGET * len(ARMS))},
        "metric": task.metric,
        "primary": "standard",
        "bootstrap": {"seed": BOOT_SEED, "repeats": REPEATS},
        "tolerance": TOL,
    }
    source = {"origin": "fixed_feature_prior", "features": features}
    return {
        "version": "atlas-curve-transfer-2",
        "seeds": ordered,
        "source": source,
        "protocol": protocol,
        "scenes": scenes,
        "rows": rows,
    }
