"""In-memory numeric CSV regression, using the paired search protocol."""

from __future__ import annotations

import csv
import hashlib
import io
import math
import re
import unicodedata

import numpy as np

from ..common import Samples, Task, compare, rmse

_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def _number(value: str, line: int, column: int) -> float:
    value = value.strip()
    if len(value) > 100 or not _NUMBER.fullmatch(value):
        raise ValueError(f"CSV 第 {line} 行第 {column} 列需要十进制数")
    x = float(value)
    if not math.isfinite(x) or abs(x) > 1e30 or 0 < abs(x) < 1e-30:
        raise ValueError(f"CSV 第 {line} 行第 {column} 列数值超出范围")
    if x == 0.0 and re.search("[1-9]", value.lower().split("e")[0]):
        raise ValueError(f"CSV 第 {line} 行第 {column} 列数值下溢")
    return x


def _parse(payload: bytes, target: str) -> tuple[np.ndarray, np.ndarray, int, int]:
    if not isinstance(payload, bytes) or not payload or len(payload) > 2 * 1024 * 1024:
        raise ValueError("CSV 必须非空且不超过 2 MiB")
    try:
        reader = csv.reader(io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True)
        names = next(reader, [])
        if not 2 <= len(names) <= 13:
            raise ValueError("CSV 应包含 1 到 12 个数值特征和一个目标列")
        if any(not k or len(k) > 100 or not k.isprintable() or k.strip() != k for k in names):
            raise ValueError("列名应为 1 至 100 个可打印字符，首尾无空白")
        if len({unicodedata.normalize("NFKC", k).casefold() for k in names}) != len(names):
            raise ValueError("CSV 列名重复")
        if not isinstance(target, str) or target not in names:
            raise ValueError("指定的目标列不在 CSV 表头中")
        column = names.index(target)
        rows = []
        for fields in reader:
            if len(rows) >= 10000:
                raise ValueError("CSV 数据行不能超过 10000 行")
            if len(fields) != len(names):
                raise ValueError(f"CSV 第 {reader.line_num} 行列数不正确")
            rows.append([_number(v, reader.line_num, i) for i, v in enumerate(fields, 1)])
    except (csv.Error, UnicodeError):
        raise ValueError("CSV 编码或引用格式错误，请使用 UTF-8 逗号分隔文件") from None
    if len(rows) < 120:
        raise ValueError("CSV 至少需要 120 个数据行")
    matrix = np.asarray(rows, dtype=np.float64)
    for i, values in enumerate(matrix.T):
        if any(np.array_equal(values, other) for other in matrix.T[:i]):
            raise ValueError("CSV 含同值列，请检查重复特征和目标泄漏")
    _, keep = np.unique(matrix, axis=0, return_index=True)
    repeated = len(matrix) - len(keep)
    if repeated:
        if len(keep) < 120:
            raise ValueError("CSV 至少需要 120 个不重复的数据行")
        # Keep the first occurrence in source order. Multiplying identical
        # observations must not change the train/validation/holdout splits.
        matrix = matrix[np.sort(keep)]
    return np.delete(matrix, column, axis=1), matrix[:, column], column, repeated


def _basis(x: np.ndarray) -> dict[str, np.ndarray]:
    candidates = {}
    for i, z in enumerate(x.T, 1):
        name = f"x{i}"
        candidates[name + "²"] = z * z
        candidates[name + "³"] = z**3
        candidates[f"tanh({name})"] = np.tanh(z)
        candidates[f"sin({name})"] = np.sin(z)
        if x.shape[1] == 1:
            candidates["|x1|"] = abs(z)
            candidates["cos(x1)"] = np.cos(z)
            candidates["exp(−x1²)"] = np.exp(-z * z)
            candidates["x1⁴"] = z**4
        for j in range(i + 1, x.shape[1] + 1):
            candidates[f"{name}·x{j}"] = z * x[:, j - 1]
    return candidates


def run_csv(payload: bytes, target: str, seeds: list[int], budget: int) -> dict:
    """Evaluate a numeric target on paired, disjoint, randomly permuted row splits.

    Supply a UTF-8 CSV with 1–12 features, one target and at least 120 distinct
    observations. Reports expose column positions and generated term names only.
    """
    x, y, target_index, repeated = _parse(payload, target)
    n = len(y)

    def split(rng, _valid_rng, _test_rng, _shifted):
        order = rng.permutation(n)
        fit, valid, test = np.split(order, [3 * n // 5, 4 * n // 5])
        center = np.mean(x[fit], axis=0)
        scale = np.std(x[fit], axis=0)
        if np.any(scale <= 1e-12 * np.max(abs(x[fit]), axis=0)) or np.ptp(y[fit]) == 0:
            raise ValueError("训练段包含恒定的目标列或近乎恒定的特征列，请检查数据")

        # Subtract an observed training value before fitting the intercept.
        # This keeps losses in the user's units even with a large DC offset.
        anchor = y[fit[0]]
        tolerance = float(1e-12 * np.std(y[fit] - anchor))

        # Center derived terms as well. Otherwise a large DC component in, e.g.,
        # a squared feature can dominate the norm used in the correlation diagnostic.
        fit_z = (x[fit] - center) / scale
        fit_basis = _basis(fit_z)
        offsets = {name: np.mean(values) for name, values in fit_basis.items()}

        def block(indices, z=None, basis=None):
            if z is None:
                z = (x[indices] - center) / scale
                if np.max(abs(z)) > 1e6:
                    raise ValueError("验证或持出段包含极端异常值，请检查数据尺度")
            if basis is None:
                basis = _basis(z)
            centered = {name: values - offsets[name] for name, values in basis.items()}
            values = y[indices] - anchor
            return Samples(np.column_stack([np.ones(len(z)), z]), centered, values, tolerance)

        return block(fit, fit_z, fit_basis), block(valid), lambda: block(test)

    spec = Task(split, "RMSE", "", rmse)
    result = compare("tabular", spec, seeds, budget)
    # The same rows can appear in multiple folds. Do not report an independent-pairs p-value.
    result["summary"]["sign_test_p"] = None
    result["protocol"].update(
        target_index=target_index,
        duplicate_rows=repeated,
        input_sha256=hashlib.sha256(payload).hexdigest(),
        rows=n + repeated,
        feature_count=x.shape[1],
        scaling="train-only mean and population SD",
        version="atlas-tabular-2",
        distinct_rows=n,
        split="distinct observations in first occurrence order, permuted 60/20/20",
        selection="validation loss reduction > 1e-12 * training target population SD",
        tolerance="training target population SD * 1e-12 per split",
        target_offset="first training target, original RMSE units",
    )
    return result
