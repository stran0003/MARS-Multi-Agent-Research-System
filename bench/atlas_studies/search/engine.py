"""One validation-only search loop. A frozen prefix can seed independent branches."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

Features = tuple[str, ...]
Seen = frozenset[frozenset[str]]


@dataclass(frozen=True)
class Proposal:
    features: Features
    alignment: float | None = None
    operation: str = "extend"


@dataclass(frozen=True)
class Fit:
    score: float
    accuracy: float
    weights: np.ndarray
    residual: np.ndarray


@dataclass(frozen=True, eq=False)
class Node:
    id: str
    generation: int
    parent: str | None
    proposal: Proposal
    model: Fit

    @property
    def features(self) -> Features:
        return self.proposal.features

    @property
    def rank(self) -> tuple[float, str]:
        return self.model.score, self.id

    def trace(self) -> dict:
        return {
            "id": self.id,
            "parent": self.parent,
            "generation": self.generation,
            "features": list(self.features),
            "alignment": self.proposal.alignment,
            "validation": self.model.score,
            "validation_accuracy": self.model.accuracy,
        }


Pool = tuple[Node, ...]
Selection = Callable[[Pool], Sequence[Node]]
Generator = Callable[[Node, Seen], Sequence[Proposal]]
Evaluator = Callable[[Features], Fit]


def best_parents(pool: Pool) -> list[Node]:
    return sorted(pool, key=lambda node: node.rank)[:3]


def random_parents(seed: int) -> Selection:
    """Draw without replacement, preserving deterministic expansion order."""
    rng = np.random.default_rng([seed, 7531])

    def select(pool: Pool) -> list[Node]:
        if len(pool) <= 3:
            return best_parents(pool)
        indices = rng.choice(len(pool), 3, replace=False)
        return best_parents(tuple(pool[i] for i in indices))

    return select


def keep_all(pool: Pool) -> Pool:
    return pool


@dataclass(frozen=True)
class SearchPolicy:
    """Promotion filters a generation before the next parent draw."""

    generate: Generator
    select_parents: Selection = best_parents
    promote: Selection = keep_all
    children_per_parent: int = 3


@dataclass(frozen=True)
class Round:
    parents: Pool
    children: Pool
    survivors: Pool
    checks: int


@dataclass(frozen=True)
class SearchResult:
    nodes: Pool
    rounds: tuple[Round, ...]

    @property
    def winner(self) -> Node:
        return min(self.nodes, key=lambda node: node.rank)

    @property
    def checks(self) -> int:
        return sum(step.checks for step in self.rounds)

    def history(self) -> tuple[list[dict], list[dict]]:
        """Record actual parent choices independently of the injected policies."""
        ranks = {self.nodes[0].id: 1}
        rounds = []
        for generation, step in enumerate(self.rounds, 1):
            ordered = sorted(step.children, key=lambda n: n.rank)
            ranks.update({n.id: i for i, n in enumerate(ordered, 1)})
            following = self.rounds[generation].parents if generation < len(self.rounds) else ()
            rounds.append(
                {
                    "generation": generation,
                    "parents": [n.id for n in step.parents],
                    "children": [n.id for n in step.children],
                    "advanced": [n.id for n in following],
                    "best": ordered[0].id,
                }
            )

        advanced = {n.id for step in self.rounds for n in step.parents}
        scores = {n.id: n.model.score for n in self.nodes}
        winner = self.winner
        nodes = []
        for node in self.nodes:
            info = node.trace()
            delta = node.model.score - scores[node.parent] if node.parent else None
            regressed = delta is not None and delta > 0
            status = "advanced" if node.id in advanced else ("regressed" if regressed else "pruned")
            info.update(
                operation=node.proposal.operation,
                score=info.pop("validation"),
                accuracy=info.pop("validation_accuracy"),
                train_score=float(np.mean(node.model.residual**2)),
                delta=delta,
                regressed=regressed,
                rank=ranks[node.id],
                status="winner" if node is winner else status,
            )
            nodes.append(info)
        return nodes, rounds


def _subset(select: Selection, pool: Pool) -> Pool:
    selected = tuple(select(pool))
    if len(set(selected)) != len(selected) or not set(selected).issubset(pool):
        raise ValueError("选择策略必须返回当代节点的无重复子集")
    return selected


def run_search(
    fit: Evaluator,
    policy: SearchPolicy,
    *,
    generations: int = 3,
    initial: Features = ("linear",),
    prefix: SearchResult | None = None,
) -> SearchResult:
    """Expand all first-round rules, then cap each parent's children. Lower validation loss wins.

    A prefix must come from the same split and evaluator. Its nodes count against
    each arm's logical budget but are fitted only once. No holdout enters this API.
    """
    if any(type(count) is not int or count < 1 for count in (generations, policy.children_per_parent)):
        raise ValueError("代数和每个父代的扩展数必须为正整数")
    if not initial or len(set(initial)) != len(initial):
        raise ValueError("基线需要非空且不重复的特征")
    if prefix is None:
        base = Node("N00", 0, None, Proposal(initial, operation="baseline"), fit(initial))
        prefix = SearchResult((base,), ())
    elif len(prefix.rounds) > generations or prefix.nodes[0].features != initial:
        raise ValueError("共享搜索前缀与当前预算或基线不一致")

    nodes, rounds = list(prefix.nodes), list(prefix.rounds)
    seen = {frozenset(n.features) for n in nodes}
    pool = rounds[-1].survivors if rounds else prefix.nodes
    for generation in range(len(rounds) + 1, generations + 1):
        parents = _subset(policy.select_parents, pool)
        children = []
        checks = 0
        for parent in parents:
            choices = policy.generate(parent, frozenset(seen))
            checks += len(choices)
            limit = len(choices) if generation == 1 else policy.children_per_parent
            for proposal in choices[:limit]:
                key = frozenset(proposal.features)
                if not key or len(key) != len(proposal.features) or key in seen:
                    raise ValueError("候选必须是未尝试过的非空特征组合，且不含重复特征")
                model = fit(proposal.features)
                child = Node(f"N{len(nodes):02d}", generation, parent.id, proposal, model)
                seen.add(key)
                children.append(child)
                nodes.append(child)
        if not children:
            break
        pool = _subset(policy.promote, tuple(children))
        rounds.append(Round(parents, tuple(children), pool, checks))
        if not pool:
            break
    return SearchResult(tuple(nodes), tuple(rounds))
