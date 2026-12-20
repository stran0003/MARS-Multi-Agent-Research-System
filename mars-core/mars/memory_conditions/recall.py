"""Bilingual hints aid review, but only literal evidence or precise coordinates auto-select."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

from .coordinates import check_conditions, criterion_signature, extract_coordinates

_HINTS = (
    ('学习率', '步长', 'learning rate', 'step size'),
    ('正则化', 'regularization', 'regularisation'),
    ('梯度', 'gradient'),
    ('漂移', '分布变化', 'drift', 'distribution shift'),
    ('时钟', '时间偏移', 'clock', 'time shift'),
    ('滞后', '时延', 'lag', 'lagged', 'delay'),
    ('时序', '序列', 'time series'),
    ('预测', 'forecast', 'forecasting', 'prediction'),
    ('误差', 'error', 'residual', '残差'),
    ('交叉熵', 'cross entropy'),
    ('多项式', 'polynomial'),
    ('三次', '三阶', 'cubic'),
    ('二次', '二阶', 'quadratic'),
    ('拟合', '回归', 'fit', 'fitting', 'regression'),
    ('核函数', 'kernel', 'kernels'),
    ('特征', 'feature', 'features'),
    ('退化', '变差', '失败', '恶化', 'worse', 'failure', 'regressed'),
    ('改善', '提升', '改进', 'improvement', 'improved'),
    ('早筛', '淘汰', '筛选', 'early stopping', 'pruning', 'screening'),
    ('验证', 'validation'),
    ('配置', '参数组合', 'configuration', 'config'),
    ('验收', '阈值', '门限', '达标', '判据', 'threshold', 'acceptance'),
    ('基线', '基准模型', 'baseline'),
    ('消融', 'ablation'),
    ('收敛', 'convergence'),
    ('过拟合', 'overfitting'),
    ('批大小', '批量大小', 'batch size'),
    ('优化器', 'optimizer', 'optimiser'),
    ('损失', 'loss'),
)
_ALIASES = {alias: family[0] for family in _HINTS for alias in family}
_HINT = re.compile(
    '|'.join(
        rf'(?<![a-z]){re.escape(term)}(?![a-z])' if term.isascii() else re.escape(term)
        for term in sorted(_ALIASES, key=len, reverse=True)
    )
)
_STOP = {
    '方法',
    '哪些',
    '怎么',
    '什么',
    '如何',
    '可以',
    '记录',
    '项目',
    '研究',
    '是否',
    '多少',
    '的',
    '在',
    '为',
    '和',
    'the',
    'for',
    'how',
    'what',
    'is',
    'and',
    'with',
    'was',
    'were',
    'on',
    'in',
    'to',
    'of',
    'do',
    'does',
    'are',
    'can',
    'should',
    'from',
    'after',
    'before',
    'which',
    'an',
    'this',
    'that',
    'at',
    'or',
}


def _words(text: str) -> set[str]:
    tokens = re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+', unicodedata.normalize('NFKC', text).casefold())
    return {
        word
        for token in tokens
        for word in ([token] if token.isascii() else [token[i : i + 2] for i in range(len(token) - 1)])
        if not word.isnumeric() and len(word) > 1
    } - _STOP


def _concepts(text: str) -> dict[str, str]:
    return {_ALIASES[m[0]]: m[0] for m in _HINT.finditer(text.casefold().replace('-', ' '))}


def evidence_scope(row: dict) -> tuple:
    """Two candidates can report the same measurement without being duplicate evidence."""
    candidate = row.get('candidate_id') or tuple(sorted(extract_coordinates(row['title']).get('candidate', ())))
    return candidate, str(row.get('version') or '').lower().removeprefix('v')


def _conflicts(rows: list[dict], match_version: bool) -> dict[str, list[str]]:
    """Check all variants before ranking. A short budget must never decide a disputed rule."""
    groups = {}
    for row in rows:
        signature, criteria = criterion_signature(row['body'])
        if not signature.strip():
            continue
        candidate, version = evidence_scope(row)
        scope = candidate, version if match_version else '', signature
        groups.setdefault(scope, {}).setdefault((criteria, row.get('outcome')), set()).add(row['id'])
    conflicts = {}
    for variants in groups.values():
        if len(variants) > 1:
            group = sorted(set.union(*variants.values()))
            conflicts.update(dict.fromkeys(group, group))
    return conflicts


def _precise(fields: dict) -> bool:
    return bool(
        ('candidate' in fields and {'split', 'seed', 'metric', 'step'} & fields.keys())
        or {'step', 'keep'} <= fields.keys()
        or {'metric', 'value'} <= fields.keys()
    )


def rank_evidence(query: str, rows: list[dict], included: set[str]) -> tuple[list, list, list]:
    """Return ranked direct hits, manual suggestions and rejected rows with provenance."""
    requested = extract_coordinates(query)
    terms, concepts = _words(query), _concepts(query)
    conflicts = _conflicts(rows, 'version' in requested)
    documents, counts = [], Counter()
    for row in rows:
        title = row['title'] + ' ' + ' '.join(row.get('tags', []))
        header = _words(title) & terms
        hits = header | (_words(row['body']) & terms)
        documents.append((row, title, header, hits))
        counts.update(hits)

    weights = {w: 1 + math.log((len(rows) + 1) / (counts[w] + 1)) for w in terms}

    def weight(words):
        return math.fsum(weights[w] for w in sorted(words))

    total = weight(terms) or 1
    direct, hints, skipped = [], [], []
    for row, title, header, hits in documents:
        reason, fragments, gaps = check_conditions(query, row, requested=requested)
        matched = sorted(set(fragments) | hits)
        item = dict(row, matched=matched, gaps=gaps)
        if row['id'] in conflicts:
            item['conflict_ids'] = conflicts[row['id']]
        if reason:
            skipped.append(dict(item, reason=reason))
            continue

        coverage = weight(hits) / total
        exact = _precise(requested) or (not terms and bool(fragments))
        literal = hits and (hits == terms or (len(hits) >= 2 and coverage >= 0.35))
        title_concepts = _concepts(title)
        found = title_concepts | _concepts(row['body'])
        shared = concepts.keys() & found.keys()
        # A single accidental bigram or generic task word cannot answer a long question.
        alias = any(found[key] != concepts[key] for key in shared - {'验证', '误差', '改善', '退化'})
        related = (shared or fragments or header or len(hits) >= 2) and (alias or len(terms) <= 3 or len(hits) >= 2)
        if not (literal or exact or related):
            skipped.append(dict(item, reason='insufficient_evidence' if matched else 'irrelevant'))
        elif row['id'] in conflicts and included.intersection(item['conflict_ids']) != {row['id']}:
            skipped.append(dict(item, reason='criterion_conflict'))
        elif exact or literal:
            score = coverage + 0.35 * weight(header) / total + int(exact)
            direct.append((score, dict(item, reason='matched')))
        else:
            score = 3 * len(shared) + len(fragments) + len(shared & title_concepts.keys()) + len(hits) + len(header)
            item['matched'] = sorted(set(matched) | {found[key] for key in shared})
            hints.append((score, dict(item, reason='alternative')))

    direct.sort(key=lambda pair: (-pair[0], pair[1]['id']))
    hints.sort(key=lambda pair: (-pair[0], pair[1]['id']))
    alternatives = []
    for score, item in hints:
        if not direct and len(alternatives) < 2 and score >= 0.5 * hints[0][0]:
            alternatives.append(item)
        else:
            skipped.append(dict(item, reason='insufficient_evidence'))
    return [row for _, row in direct], alternatives, skipped
