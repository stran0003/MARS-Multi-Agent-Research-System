"""Fixed-budget softmax trajectories and retrospective early-promotion policies."""

from __future__ import annotations

import hashlib
import json
import math
from importlib.metadata import version
from itertools import product
from pathlib import Path
from platform import python_version

import numpy as np

CHECKPOINTS = (8, 32, 128, 512)
SEEDS = tuple(range(201, 213))
GRID = tuple(product((0.003, 0.03, 0.3, 1.0), (0.0, 0.8, 0.95)))
BATCH = 32


def _checkpoints(values):
    points = list(values)
    if len(points) < 2 or any(type(step) is not int or step < 1 for step in points) or points != sorted(set(points)):
        raise ValueError("expected increasing, positive training checkpoints")
    return points


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def summarize(report: dict, dataset: str, step: int, k: int) -> dict:
    """Replay a policy with validation alone. Deltas are promoted minus full search."""
    checkpoints = _checkpoints(report["checkpoints"])
    ids = {item["id"] for item in report["candidates"]}
    if len(ids) != len(report["candidates"]):
        raise ValueError("duplicate candidate id")
    if dataset not in report["datasets"] or type(step) is not int or step not in checkpoints[:-1]:
        raise ValueError("unknown dataset or screening step")
    if type(k) is not int or not 1 <= k <= len(ids):
        raise ValueError("invalid promotion count")

    def rank(t):
        return t["val"][-1], t["id"]

    index = checkpoints.index(step)
    decisions = []
    for r in report["runs"]:
        if r["dataset"] != dataset:
            continue
        traces = r["traces"]
        if len(traces) != len(ids) or {t["id"] for t in traces} != ids:
            raise ValueError("candidate grid mismatch")
        if any(len(t["val"]) != len(checkpoints) or not all(map(_finite, t["val"])) for t in traces):
            raise ValueError("invalid validation trajectory")
        survivors = sorted(traces, key=lambda t: (t["val"][index], t["id"]))[:k]
        champion = min(traces, key=rank)
        selected = min(survivors, key=rank)
        if any(not _finite(t.get(key)) for t in (champion, selected) for key in ("test_loss", "accuracy")):
            raise ValueError("invalid test metric")
        decisions.append(
            {
                "seed": r["seed"],
                "champion": champion["id"],
                "selected": selected["id"],
                "survivors": [t["id"] for t in survivors],
                "missed": selected["id"] != champion["id"],
                "loss_delta": selected["test_loss"] - champion["test_loss"],
                "accuracy_delta": selected["accuracy"] - champion["accuracy"],
            }
        )
    n = len(decisions)
    observed = {d["seed"] for d in decisions}
    if n == 0 or len(observed) != n or ("seeds" in report and observed != set(report["seeds"])):
        raise ValueError("missing or repeated seed")
    full = n * len(ids) * checkpoints[-1]
    cost = n * (len(ids) * step + k * (checkpoints[-1] - step))
    return {
        "dataset": dataset,
        "step": step,
        "k": k,
        "n": n,
        "misses": sum(d["missed"] for d in decisions),
        "updates": cost,
        "full_updates": full,
        "saved_fraction": (full - cost) / full,
        "loss_delta": math.fsum(d["loss_delta"] for d in decisions) / n,
        "accuracy_delta": math.fsum(d["accuracy_delta"] for d in decisions) / n,
        "decisions": decisions,
    }


def _digest(*arrays) -> str:
    h = hashlib.sha256()
    for array in arrays:
        a = np.asarray(array, dtype="<f8" if array.dtype.kind == "f" else "<i8")
        h.update(f"{a.dtype.str}{a.shape}:".encode("ascii"))
        h.update(a.tobytes(order="C"))
    return h.hexdigest()


def _logits(x, weights):
    # One matrix multiplication for the whole grid. No reductions mix candidates.
    return (x @ weights.reshape(x.shape[1], -1)).reshape(len(x), len(GRID), -1)


def _score(x, y, weights):
    z = _logits(x, weights)
    z -= z.max(axis=-1, keepdims=True)
    true = z[np.arange(len(y)), :, y]
    ce = np.log(np.exp(z).sum(axis=-1)) - true
    accuracy = (z.argmax(axis=-1) == y[:, None]).mean(axis=0)
    return ce.mean(axis=0), accuracy


def _train(x, y, x_val, y_val, classes, seed, checkpoints):
    init_seed, batch_seed = np.random.SeedSequence(seed).spawn(2)
    initial = np.random.default_rng(init_seed).normal(0, 0.01, (x.shape[1], classes))
    rng = np.random.default_rng(batch_seed)
    batches = np.stack([rng.choice(len(y), BATCH, replace=False) for _ in range(checkpoints[-1])])
    weights = np.repeat(initial[:, None, :], len(GRID), axis=1)
    velocity = np.zeros_like(weights)
    lr, momentum = np.asarray(GRID).T[:, None, :, None]
    curves = []
    rows = np.arange(BATCH)
    for step, indices in enumerate(batches, 1):
        xb = x[indices]
        z = _logits(xb, weights)
        z -= z.max(axis=-1, keepdims=True)
        error = np.exp(z)
        error /= error.sum(axis=-1, keepdims=True)
        error[rows, :, y[indices]] -= 1
        grad = xb.T @ error.reshape(BATCH, -1)
        velocity *= momentum
        velocity += grad.reshape(weights.shape) / BATCH
        weights -= lr * velocity
        if step in checkpoints:
            curves.append(_score(x_val, y_val, weights)[0])
    return weights, np.array(curves).T, _digest(initial), _digest(batches)


def run(seeds=SEEDS, *, datasets=("digits", "wine", "iris"), checkpoints=CHECKPOINTS) -> dict:
    """Run the complete predeclared grid. Never skip training based on observed scores."""
    from sklearn.datasets import load_digits, load_iris, load_wine
    from sklearn.model_selection import train_test_split
    from sklearn.preprocessing import StandardScaler
    from threadpoolctl import threadpool_limits

    loaders = {"digits": load_digits, "wine": load_wine, "iris": load_iris}
    seeds, datasets = list(seeds), list(datasets)
    checkpoints = _checkpoints(checkpoints)
    if (
        not seeds
        or len(seeds) != len(set(seeds))
        or any(type(s) is not int or not 0 <= s < 2**32 - 1000 for s in seeds)
    ):
        raise ValueError("expected distinct valid split seeds")
    if not datasets or len(datasets) != len(set(datasets)) or not set(datasets) <= loaders.keys():
        raise ValueError("expected distinct dataset names from digits, wine and iris")

    report: dict = {
        "version": "atlas-promotion-1",
        "datasets": {},
        "runs": [],
        "environment": {"numpy": version("numpy"), "sklearn": version("scikit-learn"), "python": python_version()},
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "checkpoints": checkpoints,
        "seeds": seeds,
        "batch_size": BATCH,
        "candidates": [{"id": i, "lr": lr, "momentum": m} for i, (lr, m) in enumerate(GRID)],
    }
    pending = []
    with threadpool_limits(limits=1, user_api="blas"):
        for name in datasets:
            raw, y = loaders[name](return_X_y=True)
            classes = len(np.unique(y))
            report["datasets"][name] = {
                "name": name,
                "rows": len(y),
                "features": raw.shape[1],
                "classes": classes,
                "sha256": _digest(raw, y),
            }
            for seed in seeds:
                train, other = train_test_split(np.arange(len(y)), train_size=0.6, stratify=y, random_state=seed)
                val, test = train_test_split(other, train_size=0.5, stratify=y[other], random_state=seed + 1000)
                scaler = StandardScaler().fit(raw[train])
                xt = np.column_stack((scaler.transform(raw[train]), np.ones(len(train))))
                xv = np.column_stack((scaler.transform(raw[val]), np.ones(len(val))))
                w, curves, initial_hash, batch_hash = _train(xt, y[train], xv, y[val], classes, seed, checkpoints)
                entry: dict = {
                    "dataset": name,
                    "seed": seed,
                    "split_sha256": _digest(train, val, test),
                    "init_sha256": initial_hash,
                    "batch_sha256": batch_hash,
                    "sizes": {"train": len(train), "validation": len(val), "test": len(test)},
                    "traces": [{"id": i, "val": curve.tolist()} for i, curve in enumerate(curves)],
                }
                report["runs"].append(entry)
                pending.append((entry, scaler, raw, y, test, w))

        # The whole training phase is complete before evaluating any test prediction.
        for entry, scaler, raw, y, test, w in pending:
            x_test = np.column_stack((scaler.transform(raw[test]), np.ones(len(test))))
            losses, accuracies = _score(x_test, y[test], w)
            for trace, loss, acc in zip(entry["traces"], losses, accuracies):
                trace.update(test_loss=float(loss), accuracy=float(acc))

    report["summaries"] = []
    for name, step, k in product(report["datasets"], checkpoints[:-1], range(1, len(GRID) + 1)):
        result = summarize(report, name, step, k)
        del result["decisions"]
        report["summaries"].append(result)
    wire = json.dumps(report["runs"], sort_keys=True, allow_nan=False, separators=(",", ":"))
    report["runs_sha256"] = hashlib.sha256(wire.encode()).hexdigest()
    return report
