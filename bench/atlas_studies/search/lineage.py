"""Offline paper retrieval and residual-aligned kernel ridge regression on digits."""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from dataclasses import dataclass
from importlib.metadata import version

import numpy as np

from .engine import Features, Fit, Node, Proposal, SearchPolicy, SearchResult, Seen, run_search

QUERY = "multiple kernel learning image classification gradient descriptors random features alignment"
RIDGE = 0.05
NIPS = "https://papers.nips.cc/paper_files/paper"
PAPERS = (
    (
        "mkl",
        "Multiple Kernel Learning Algorithms",
        2011,
        "JMLR",
        "https://www.jmlr.org/papers/v12/gonen11a.html",
        "多核组合",
        "把像素核和新增的多项式核或高斯核等权平均。",
        "classification polynomial gaussian kernel combination",
    ),
    (
        "fourier",
        "Random Features for Large-Scale Kernel Machines",
        2007,
        "NIPS",
        f"{NIPS}/2007/hash/013a006f03dbc5392effeb8f18fda755-Abstract.html",
        "随机傅里叶特征",
        "固定高斯随机投影，拼接正弦和余弦，近似高斯核。",
        "random fourier features gaussian classification",
    ),
    (
        "gradient",
        "Kernel Descriptors for Visual Recognition",
        2010,
        "NIPS",
        f"{NIPS}/2010/hash/4558dbb6f6f8bb2e16d03b85bde76e2c-Abstract.html",
        "局部梯度描述",
        "借用方向直方图思想，把 8×8 图像分块，比较各块梯度方向。",
        "image classification gradient orientation histograms",
    ),
    (
        "align",
        "On Kernel-Target Alignment",
        2001,
        "NIPS",
        f"{NIPS}/2001/hash/1f71e393b3809197ed66df836fe833e5-Abstract.html",
        "核与目标对齐",
        "改用父代训练残差构造目标核，优先尝试对齐度更高的新增核。",
        "target kernel alignment learning selection classification",
    ),
    (
        "alex",
        "ImageNet Classification with Deep Convolutional Neural Networks",
        2012,
        "NIPS",
        f"{NIPS}/2012/hash/c399862d3b9d6b76c8436e924a68c45b-Abstract.html",
        "深层卷积网络",
        "需要训练深层卷积模型，超出当前固定核分类器的候选范围。",
        "image classification convolution neural network",
    ),
    (
        "resnet",
        "Deep Residual Learning for Image Recognition",
        2016,
        "CVPR",
        "https://openaccess.thecvf.com/content_cvpr_2016/papers/He_Deep_Residual_Learning_CVPR_2016_paper.pdf",
        "深层残差网络",
        "需要重构网络和优化器，超出当前核组合实验范围。",
        "image classification residual learning neural network",
    ),
)
# Rules are keyed to selected references, not inferred from a paper's full text at runtime.
RULES = {
    "poly2": ("mkl", "二阶像素核", "比较两两像素交互，使用归一化内积的平方。"),
    "poly3": ("mkl", "三阶像素核", "比较三元像素交互，使用归一化内积的三次方。"),
    "rbf08": ("mkl", "宽高斯核", "按像素间距离平滑匹配，系数 γ=0.8。"),
    "rbf2": ("mkl", "窄高斯核", "提高近邻权重，检验局部匹配，系数 γ=2。"),
    "rff128": ("fourier", "傅里叶 128 维", "用 64 个高斯方向的正余弦特征近似高斯核。"),
    "rff512": ("fourier", "傅里叶 512 维", "扩展到 256 个高斯方向，降低有限投影的近似误差。"),
    "grad": ("gradient", "梯度方向", "用 16 个小块的方向直方图描述笔画轮廓。"),
    "grad2": ("gradient", "二阶梯度核", "对方向直方图内积取平方，检验不同位置的方向交互。"),
    "grad_rbf": ("gradient", "梯度高斯核", "用高斯核比较梯度直方图，系数 γ=1。"),
}


def rank_papers(query=QUERY):
    """TF–IDF cosine retrieval over titles and manually curated English method terms."""
    from sklearn.feature_extraction.text import TfidfVectorizer

    if not isinstance(query, str) or not re.search("[A-Za-z]", query) or len(query) > 500:
        raise ValueError("请提供 1 至 500 个字符的英文检索词")
    corpus = [f"{p[1]} {p[-1]}" for p in PAPERS]
    index = TfidfVectorizer(stop_words="english", sublinear_tf=True)
    vectors = index.fit_transform(corpus)
    scores = (vectors @ index.transform([query]).T).toarray().ravel()
    papers: list[dict] = []
    for item, score in zip(PAPERS, scores):
        key, title, year, source, url, method, rule, terms = item
        papers.append(
            {
                "id": key,
                "title": title,
                "year": year,
                "source": source,
                "url": url,
                "method": method,
                "rule": rule,
                "terms": terms,
                "score": float(score),
            }
        )
    papers.sort(key=lambda p: (-p["score"], p["id"]))
    for i, p in enumerate(papers, start=1):
        p.update(rank=i, selected=i <= 4 and p["score"] > 0)
    return papers


def _unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)


def _directions(x):
    gy, gx = np.gradient(x.reshape(-1, 8, 8), axis=(1, 2))
    bins = ((np.arctan2(gy, gx) % np.pi) * (4 / np.pi)).astype(int) % 4
    histogram = np.hypot(gy, gx)[..., None] * np.eye(4)[bins]
    # Sixteen 2 x 2 cells, four unsigned orientation bins per cell.
    return _unit(histogram.reshape(-1, 4, 2, 4, 2, 4).sum(axis=(2, 4)).reshape(-1, 64))


def _kernels(x, train, seed, keys):
    """Return only the requested cross-kernels. Normalization is per image."""
    from scipy.spatial.distance import cdist

    x, train = _unit(x), _unit(train)
    result = {"linear": x @ train.T}
    for degree in (2, 3):
        key = f"poly{degree}"
        if key in keys:
            result[key] = result["linear"] ** degree
    for key, gamma in (("rbf08", 0.8), ("rbf2", 2)):
        if key in keys:
            result[key] = np.exp(-gamma * cdist(x, train, metric="sqeuclidean"))
    for size in (128, 512):
        key = f"rff{size}"
        if key in keys:
            rng = np.random.default_rng([seed, size])
            projection = rng.normal(0, np.sqrt(2), size=(x.shape[1], size // 2))
            a, b = x @ projection, train @ projection
            result[key] = (np.sin(a) @ np.sin(b).T + np.cos(a) @ np.cos(b).T) * (2 / size)
    if any(k.startswith("grad") for k in keys):
        a, b = _directions(x), _directions(train)
        if "grad" in keys:
            result["grad"] = a @ b.T
        if "grad2" in keys:
            result["grad2"] = (a @ b.T) ** 2
        if "grad_rbf" in keys:
            result["grad_rbf"] = np.exp(-cdist(a, b, metric="sqeuclidean"))
    return result


def _combine(kernels, features):
    return sum(kernels[k] for k in features) / len(features)


def _measure(predictions, labels):
    return {
        "score": float(np.mean((predictions - labels) ** 2)),
        "accuracy": float(np.mean(predictions.argmax(axis=1) == labels.argmax(axis=1))),
    }


def digest(value) -> str:
    wire = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(wire.encode()).hexdigest()


def data_digest(x, y) -> str:
    return hashlib.sha256(x.astype("<f8").tobytes() + y.astype("<i8").tobytes()).hexdigest()


def environment() -> dict:
    return {name: version(name) for name in ("numpy", "scipy", "scikit-learn")}


def validate_seeds(seeds) -> None:
    if (
        not isinstance(seeds, (list, tuple))
        or not 1 <= len(seeds) <= 24
        or any(type(v) is not int or not 0 <= v <= 65535 for v in seeds)
        or len(set(seeds)) != len(seeds)
    ):
        raise ValueError("需要 1 至 24 个不重复整数种子，范围 0 至 65535")


def selected_rules(papers) -> tuple[str, ...]:
    selected = {p["id"] for p in papers if p["selected"]}
    rules = tuple(key for key, spec in RULES.items() if spec[0] in selected)
    if "align" not in selected or len(rules) != 9:
        raise ValueError("文献检索结果缺少预设的核组合或残差对齐规则")
    return rules


@dataclass(frozen=True)
class Split:
    seed: int
    train: np.ndarray
    validation: np.ndarray
    test: np.ndarray

    @classmethod
    def create(cls, y, seed: int) -> Split:
        from sklearn.model_selection import train_test_split

        tr, rest = train_test_split(np.arange(len(y)), train_size=0.6, random_state=seed, stratify=y)
        va, te = train_test_split(rest, train_size=0.5, random_state=seed + 1000, stratify=y[rest])
        return cls(seed, tr, va, te)

    def describe(self) -> dict:
        indices = np.concatenate([self.train, self.validation, self.test])
        return {
            "name": "手写数字",
            "rows": len(indices),
            "features": 64,
            "classes": 10,
            "train": len(self.train),
            "validation": len(self.validation),
            "test": len(self.test),
            "split_sha256": hashlib.sha256(indices.astype("<i8").tobytes()).hexdigest(),
        }

    def evaluate(self, x, y, models: dict[str, Node]) -> dict:
        keys = {key for node in models.values() for key in node.features}
        test = _kernels(x[self.test], x[self.train], self.seed, keys)
        labels = np.eye(10)[y[self.test]]
        return {
            name: _measure(_combine(test, node.features) @ node.model.weights, labels) for name, node in models.items()
        }


class KernelSearch:
    """Share only training and validation kernels across policies on one split."""

    def __init__(self, x, y, split: Split, rules: tuple[str, ...]):
        tr, va = split.train, split.validation
        self.train, self.validation = np.eye(10)[y[tr]], np.eye(10)[y[va]]
        self.kernels = _kernels(x[np.concatenate([tr, va])], x[tr], split.seed, rules)
        self.norms = {k: float(np.linalg.norm(self.kernels[k][: len(tr)])) for k in rules}
        self.fits = 0

    def fit(self, features: Features) -> Fit:
        from scipy.linalg import solve

        n = len(self.train)
        matrix = _combine(self.kernels, features)
        gram = matrix[:n]
        regularized = gram.copy()
        regularized.flat[:: n + 1] += RIDGE
        weights = solve(regularized, self.train, assume_a="pos")
        residual = self.train - gram @ weights
        metrics = _measure(matrix[n:] @ weights, self.validation)
        self.fits += 1
        return Fit(**metrics, weights=weights, residual=residual)

    def propose(self, parent: Node, seen: Seen) -> list[Proposal]:
        """Normalized Frobenius product <K, RRᵀ> without constructing RRᵀ."""
        residual = parent.model.residual
        denom = max(float(np.linalg.norm(residual.T @ residual)), 1e-16)
        proposals = []
        for key, norm in self.norms.items():
            features = (*parent.features, key)
            if key in parent.features or frozenset(features) in seen:
                continue
            matrix = self.kernels[key][: len(residual)]
            alignment = np.sum(residual * (matrix @ residual)) / (norm * denom)
            proposals.append(Proposal(features, float(alignment)))
        return sorted(proposals, key=lambda p: (-(p.alignment or 0.0), p.features[-1]))

    def replace(self, parent: Node, seen: Seen) -> list[Proposal]:
        choices = self.propose(parent, seen)
        if parent.generation == 0:
            # Reserve exactly the rff128 slot. All other proposals retain their ids.
            alignment = next(p.alignment for p in choices if p.features[-1] == "rbf2")
            slot = next(i for i, p in enumerate(choices) if p.features[-1] == "rff128")
            choices[slot] = Proposal(("rbf2",), alignment, "replace")
        return choices


def _describe(result: SearchResult) -> tuple[list[dict], list[dict]]:
    nodes, rounds = result.history()
    for info in nodes:
        paper, name, desc = RULES.get(info["features"][-1], (None, "线性像素核", "归一化像素内积"))
        if info["operation"] == "replace":
            name, desc = "纯高斯核", "移除线性核，单独使用 γ=2 的高斯核。"
        info.update(
            name=name,
            paper=paper,
            proposal=desc,
            sources=list(dict.fromkeys([paper, "mkl", "align"])) if paper else [],
            reason=f"本代验证 MSE 第 {info['rank']} 名，历代最低者进入持出评估。",
        )
    return nodes, rounds


def run(seed=313, generations=3, *, strategy="standard", on_freeze=None) -> dict:
    """Freeze the whole lineage before evaluating the baseline and winner."""
    validate_seeds([seed])
    if type(generations) is not int or not 3 <= generations <= 5:
        raise ValueError("进化代数应为 3 至 5 的整数")
    if strategy not in ("standard", "replace"):
        raise ValueError("策略应为 standard 或 replace")
    if on_freeze is not None and not callable(on_freeze):
        raise ValueError("冻结回调必须可调用")

    from sklearn.datasets import load_digits
    from threadpoolctl import threadpool_limits

    x, y = load_digits(return_X_y=True)
    papers = rank_papers()
    split = Split.create(y, seed)
    with threadpool_limits(limits=1, user_api="blas"):
        study = KernelSearch(x, y, split, selected_rules(papers))
        policy = SearchPolicy(study.replace if strategy == "replace" else study.propose)
        result = run_search(study.fit, policy, generations=generations)
        nodes, rounds = _describe(result)
        report = {
            "version": "atlas-lineage-2",
            "task": "digits",
            "seed": seed,
            "strategy": strategy,
            "generations": generations,
            "dataset": split.describe(),
            "metric": "MSE",
            "direction": "lower",
            "query": QUERY,
            "papers": papers,
            "nodes": nodes,
            "rounds": rounds,
            "winner": result.winner.id,
            "holdout": None,
            "environment": environment(),
            "protocol": {
                "ridge": RIDGE,
                "beam": 3,
                "children_per_parent": policy.children_per_parent,
                "fits": study.fits,
            },
        }
        report["decision_sha256"] = digest(
            {k: report[k] for k in ("seed", "dataset", "papers", "nodes", "rounds", "winner")}
        )
        if on_freeze is not None:
            on_freeze(deepcopy(report))
        holdout = split.evaluate(x, y, {"baseline": result.nodes[0], "winner": result.winner})
    holdout.update(
        delta=holdout["winner"]["score"] - holdout["baseline"]["score"],
        accuracy_delta=holdout["winner"]["accuracy"] - holdout["baseline"]["accuracy"],
    )
    report.update(holdout=holdout, data_sha256=data_digest(x, y))
    return report
