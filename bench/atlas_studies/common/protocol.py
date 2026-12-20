"""CPU benchmark for residual-guided forward selection on synthetic tasks.

Both policies submit one new basis function and fit one model per step.
The holdout data is generated only after both policies have finished.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Samples:
    """One split with fixed columns, a named pool of optional terms, and targets."""

    base: np.ndarray
    candidates: dict[str, np.ndarray]
    target: np.ndarray
    loss_tolerance: float | None = None

    def fingerprint(self) -> str:
        digest = hashlib.sha256()
        digest.update(repr(tuple(self.candidates)).encode())
        for values in (self.base, *self.candidates.values(), self.target):
            digest.update(repr((values.shape, values.dtype.str)).encode())
            digest.update(values.tobytes())
        return digest.hexdigest()

    def design(self, columns: tuple[str, ...]) -> np.ndarray:
        return np.column_stack([self.base, *(self.candidates[c] for c in columns)])


def _curve(rng: np.random.Generator, n: int, offset: int, shifted: bool) -> Samples:
    x = rng.uniform(-1, 1, n)
    curvature = 0.4 if shifted else 1.2
    y = 0.5 + 0.7 * x + curvature * x * x + 0.4 * np.sin(1.8 * np.pi * x) + 0.25 * np.exp(-12 * (x - 0.3) ** 2)
    y += rng.normal(scale=0.08, size=n)
    basis = {"x²": x * x, "x³": x**3, "x⁴": x**4, "|x|": abs(x), "tanh(2x)": np.tanh(2 * x)}
    for k in (1, 2, 3, 4):
        basis[f"sin({k}πx)"] = np.sin(k * np.pi * x)
        basis[f"cos({k}πx)"] = np.cos(k * np.pi * x)
    for c in (-0.5, 0, 0.5):
        basis[f"RBF({c})"] = np.exp(-10 * (x - c) ** 2)
    return Samples(np.column_stack([np.ones(n), x]), basis, y)


def _forecast(rng: np.random.Generator, n: int, offset: int, shifted: bool) -> Samples:
    # Each block has its own 4-day warm-up. One-step forecasts may use observed
    # earlier values in the same block, never the current or later response.
    warm = 96
    t = np.arange(offset - warm, offset + n)
    daily = 2 * np.pi * (t + (4 if shifted else 0)) / 24
    u = 0.56 * np.cos(daily) + 0.24 * np.sin(2 * daily) + rng.normal(scale=0.32, size=n + warm)
    y = np.zeros(n + warm)
    for i in range(24, len(y)):
        y[i] = u[i] + 0.34 * y[i - 1] - 0.25 * y[i - 6] + 0.35 * y[i - 24] + 0.09 * np.tanh(y[i - 2] * y[i - 3])
    basis = {f"lag({k})": y[warm - k : warm - k + n] for k in (2, 3, 4, 6, 7, 8, 12, 18, 23, 24, 25, 48)}
    for period in (12, 24):
        phase = 2 * np.pi * t[warm:] / period
        basis[f"cos({period}h)"] = np.cos(phase)
        basis[f"sin({period}h)"] = np.sin(phase)
    return Samples(np.column_stack([np.ones(n), y[warm - 1 : -1]]), basis, y[warm:])


def _pimc(rng: np.random.Generator, n: int, offset: int, shifted: bool) -> Samples:
    # Illustrative center frequencies in MHz. 2*1840 - 1940 = 3580 - 1840 = 1740.
    # Independent guard samples supply real past inputs, never future wraparound.
    guard = 8
    a, b, c = (rng.normal(size=(3, n + guard)) + 1j * rng.normal(size=(3, n + guard))) / np.sqrt(2)

    def lag(x: np.ndarray, k: int) -> np.ndarray:
        return x[guard - k : guard - k + n]

    def paths(k: int) -> np.ndarray:
        a_rx = lag(a, k) + 0.23j * lag(a, k + 2)
        b_rx = lag(b, k) - 0.16 * lag(b, k + 1)
        c_rx = lag(c, k) + 0.22 * lag(c, k + 3)
        odd = a_rx**2 * b_rx.conj()
        even = c_rx * a_rx.conj()
        # Amplitude compression and analog multipath are not exactly in the feature bank.
        return (odd + 1.1j * even) / (1 + 0.06 * abs(a_rx) ** 2)

    echo = (-0.25 + 0.12j) if shifted else (0.25 - 0.12j)
    y = paths(0) + echo * paths(1)
    y += 0.045 * (rng.normal(size=n) + 1j * rng.normal(size=n))
    odd = a**2 * b.conj()
    even = a.conj() * c
    basis = {"A*·C": lag(even, 0)}
    for k in (1, 2, 3, 4):
        basis[f"(A²·B*)[−{k}]"] = lag(odd, k)
        basis[f"(A*·C)[−{k}]"] = lag(even, k)
        basis[f"A·A[−{k}]·B*"] = lag(a, 0) * lag(a, k) * lag(b, 0).conj()
        basis[f"A²·B*[−{k}]"] = lag(a, 0) ** 2 * lag(b, k).conj()
        basis[f"A*·C[−{k}]"] = lag(a, 0).conj() * lag(c, k)
    basis["|A|²·A²·B*"] = lag(abs(a) ** 2 * odd, 0)
    return Samples(lag(odd, 0)[:, None], basis, y)


def _nmse(residual: np.ndarray, target: np.ndarray) -> float:
    ratio = np.mean(abs(residual) ** 2) / np.mean(abs(target) ** 2)
    return float(10 * np.log10(max(ratio, np.finfo(float).tiny)))


def rmse(residual: np.ndarray, target: np.ndarray) -> float:
    return float(np.sqrt(np.mean(abs(residual) ** 2)))


@dataclass(frozen=True)
class Task:
    """A split factory with a deferred holdout and a lower-is-better loss."""

    split: Callable[
        [np.random.Generator, np.random.Generator, np.random.Generator, bool],
        tuple[Samples, Samples, Callable[[], Samples]],
    ]
    metric: str
    unit: str
    loss: Callable[[np.ndarray, np.ndarray], float]


def _synthetic(generate, metric="RMSE", unit="", loss=rmse) -> Task:
    def split(fit_rng, val_rng, test_rng, shifted):
        train = generate(fit_rng, 480, 0, False)
        valid = generate(val_rng, 240, 480, False)
        return train, valid, lambda: generate(test_rng, 480, 720, shifted)

    return Task(split, metric, unit, loss)


TASKS = {
    "forecast": _synthetic(_forecast),
    "curve": _synthetic(_curve),
    "pimc": _synthetic(_pimc, "NMSE", "dB", _nmse),
}


@dataclass(frozen=True)
class Model:
    features: tuple[str, ...]
    coefficients: np.ndarray

    def residual(self, data: Samples) -> np.ndarray:
        design = data.design(self.features)
        return data.target - np.einsum("ij,j->i", design, self.coefficients)


def fit(data: Samples, features: tuple[str, ...]) -> Model:
    """Fit the fixed columns and the selected candidate terms by least squares."""
    weights, *_ = np.linalg.lstsq(data.design(features), data.target, rcond=None)
    return Model(features, weights)


def diagnostics(data: Samples, incumbent: Model, options: Sequence[str]) -> np.ndarray:
    """Compute candidate priorities from training residuals only."""
    residual = incumbent.residual(data)
    candidates = np.column_stack([data.candidates[c] for c in options])
    return correlation(candidates, residual)


def correlation(candidates: np.ndarray, residual: np.ndarray) -> np.ndarray:
    """Absolute normalized inner products. A zero vector has priority zero."""
    norm = np.linalg.norm(candidates, axis=0) * np.linalg.norm(residual)
    cross = abs(np.einsum("ij,i->j", candidates.conj(), residual))
    return np.minimum(1.0, np.divide(cross, norm, out=np.zeros_like(norm), where=norm > 0))


def search(
    task: Task,
    train: Samples,
    valid: Samples,
    baseline: Model,
    seed: int,
    budget: int,
    strategy: str,
    rng: np.random.Generator,
    *,
    select: Callable[[int, Model, tuple[str, ...], np.ndarray], tuple[int, dict]] | None = None,
) -> tuple[Model, list[dict]]:
    """Fit one new term per step, accepting only validation improvements.

    A custom selector sees the step, incumbent, remaining terms and training
    diagnostics. It returns the index to try and extra fields for the trace.
    """
    options = list(train.candidates)
    if type(budget) is not int or not 1 <= budget <= len(options):
        raise ValueError("budget 必须是正整数且不超过候选项数量")
    if select is None and strategy not in ("guided", "random"):
        raise ValueError("自定义 strategy 需要提供 select")
    incumbent = baseline
    initial = best = task.loss(baseline.residual(valid), valid.target)
    trials = []
    for step in range(1, budget + 1):
        corr = diagnostics(train, incumbent, options)
        details = {}
        if select is None:
            index = int(np.argmax(corr) if strategy == "guided" else rng.integers(len(options)))
        else:
            # A policy sees training diagnostics only. Fit, validation and acceptance remain identical.
            index, details = select(step, incumbent, tuple(options), corr.copy())
        if not 0 <= index < len(options):
            raise ValueError("select 返回的候选项索引越界")
        feature = options.pop(index)
        proposal = fit(train, (*incumbent.features, feature))
        score = task.loss(proposal.residual(valid), valid.target)
        accepted = score < best - (train.loss_tolerance or 0.0)
        if accepted:
            incumbent, best = proposal, score
        trials.append(
            {
                **details,
                "seed": seed,
                "strategy": strategy,
                "step": step,
                "feature": feature,
                "baseline": initial,
                "score": score,
                "best": best,
                "accepted": accepted,
                "diagnostic": float(corr[index]),
                "peak_diagnostic": float(np.max(corr)),
                "train_score": task.loss(proposal.residual(train), train.target),
                "proposal_features": list(proposal.features),
            }
        )
    return incumbent, trials


def _paired_summary(scores: list[dict]) -> dict:
    gains = [r["random"] - r["guided"] for r in scores]
    tolerances = [r.get("loss_tolerance", 1e-12) for r in scores]
    wins = sum(d > tol for d, tol in zip(gains, tolerances))
    losses = sum(d < -tol for d, tol in zip(gains, tolerances))
    n = wins + losses
    # Exact two-sided sign test of non-tied paired differences. No distributional
    # assumptions on the magnitude, no claim that the task generators are representative.
    tail = sum(math.comb(n, k) for k in range(min(wins, losses) + 1))
    return {
        "wins": wins,
        "losses": losses,
        "ties": len(scores) - n,
        "paired_gain": float(np.median(gains)),
        "guided_regressions": sum(r["guided"] > r["baseline"] + tol for r, tol in zip(scores, tolerances)),
        "random_regressions": sum(r["random"] > r["baseline"] + tol for r, tol in zip(scores, tolerances)),
        "sign_test_p": min(1.0, 2 * tail / 2**n) if n else None,
    }


def validate_seeds(seeds: Sequence[int], *, limit: int = 12) -> list[int]:
    """Return a snapshot of distinct, reproducible 32-bit seed values."""
    if (
        not isinstance(seeds, (list, tuple))
        or not 1 <= len(seeds) <= limit
        or any(type(s) is not int or not 0 <= s < 2**32 for s in seeds)
        or len(set(seeds)) != len(seeds)
    ):
        raise ValueError(f"seeds 必须包含 1 到 {limit} 个不同的 32 位无符号整数")
    return list(seeds)


def split(task: Task, seed: int, shifted: bool) -> tuple[Samples, Samples, np.random.Generator, Callable[[], Samples]]:
    """Isolate training, validation, proposal selection and holdout random streams."""
    fit_rng, val_rng, pick_rng, test_rng = (
        np.random.default_rng(stream) for stream in np.random.SeedSequence(seed).spawn(4)
    )
    train, valid, holdout = task.split(fit_rng, val_rng, test_rng, shifted)
    return train, valid, pick_rng, holdout


def run(task: str, seeds: Sequence[int], budget: int, *, challenge: str = "standard") -> dict:
    """Return paired validation traces and final holdout scores for each seed."""
    if not isinstance(task, str) or task not in TASKS:
        raise ValueError("task 必须是 pimc、curve 或 forecast")
    return compare(task, TASKS[task], seeds, budget, challenge, synthetic=True)


def compare(
    task: str, spec: Task, seeds: Sequence[int], budget: int, challenge: str = "standard", *, synthetic: bool = False
) -> dict:
    """Compare paired policies on identical splits, scoring holdouts after both searches."""
    if not isinstance(challenge, str) or challenge not in ("standard", "shift"):
        raise ValueError("challenge 必须是 standard 或 shift")
    if type(budget) is not int or not 1 <= budget <= 8:
        raise ValueError("budget 必须是 1 到 8 的整数")
    seeds = validate_seeds(seeds)
    scores, trials = [], []
    for seed in seeds:
        train, valid, pick_rng, holdout = split(spec, seed, challenge == "shift")
        models = {"baseline": fit(train, ())}
        for strategy in ("guided", "random"):
            selected, trace = search(spec, train, valid, models["baseline"], seed, budget, strategy, pick_rng)
            models[strategy] = selected
            trials.extend(trace)
        test = holdout()
        train_id, valid_id, test_id = (data.fingerprint() for data in (train, valid, test))
        row = {
            "seed": seed,
            "train_hash": train_id,
            "validation_hash": valid_id,
            "holdout_hash": test_id,
            "split_hash": hashlib.sha256((train_id + valid_id + test_id).encode()).hexdigest(),
        }
        if train.loss_tolerance is not None:
            row["loss_tolerance"] = train.loss_tolerance
        for name, model in models.items():
            row[name] = spec.loss(model.residual(test), test.target)
            row[name + "_features"] = list(model.features)
        scores.append(row)
    return {
        "task": task,
        "seeds": seeds,
        "budget": budget,
        "metric": spec.metric,
        "challenge": challenge,
        "summary": _paired_summary(scores),
        "protocol": {
            "version": "atlas-synthetic-1" if synthetic else "atlas-paired-1",
            "synthetic": synthetic,
            "samples": {
                "train": len(train.target),
                "validation": len(valid.target),
                "holdout": len(test.target),
            },
            "pool": list(train.candidates),
            "fixed_columns": train.base.shape[1],
            "fits": {"baseline": len(scores), "guided": len(scores) * budget, "random": len(scores) * budget},
            "holdout_evaluations": 3 * len(scores),
            "aggregation": "median",
            "selection": "strictly lower validation loss",
            "diagnostic": "absolute normalized training residual correlation",
        },
        "unit": spec.unit,
        "direction": "lower",
        "trials": trials,
        "scores": scores,
        **{k: float(np.median([r[k] for r in scores])) for k in ("baseline", "guided", "random")},
    }
