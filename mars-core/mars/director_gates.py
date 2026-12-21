"""Normalize model-written gate syntax without weakening the contract schema."""

from mars.objectives import numeric

_METADATA = ('unit', 'note', 'description', 'label', 'operator', 'type')
_BOUNDS = ('max_worse', 'max', 'min')


def normalize_gate_args(args: dict, fields: dict) -> dict:
    """Copy only the parts we edit. Leave malformed containers for schema validation."""
    targets = args.get('targets') if isinstance(args, dict) else None
    if not isinstance(targets, dict) or not isinstance(targets.get('gates'), list):
        return args
    gates = [_normalize(gate, fields) if isinstance(gate, dict) else gate for gate in targets['gates']]
    return {**args, 'targets': {**targets, 'gates': gates}}


def _normalize(original: dict, fields: dict) -> dict:
    gate = {key: value for key, value in original.items() if key not in _METADATA}
    for key in (*_BOUNDS, 'baseline', 'acceptable', 'threshold', 'limit'):
        if gate.get(key) in (None, ''):
            gate.pop(key, None)
    aliases = [gate.pop(key) for key in ('threshold', 'limit') if key in gate]
    if numeric(gate.get('max_worse')) or ('max_worse' in gate and gate.get('relative') is True):
        gate.pop('max', None)
        gate.pop('min', None)
    elif aliases:
        bounds = [gate[key] for key in ('max', 'min') if key in gate]
        if bounds:
            if any(value not in bounds for value in aliases):
                raise ValueError('threshold 或 limit 与已指定的 max 或 min 冲突')
            return gate
        name = gate.get('metric')
        field = fields.get(name, {}) if isinstance(name, str) else {}
        direction = gate.get('direction', field.get('better'))
        key = 'max' if direction == 'lower' else 'min' if direction == 'higher' else None
        if not key or any(value != aliases[0] for value in aliases):
            raise ValueError('threshold 或 limit 的边界不明确，请明确指定 max 或 min')
        gate[key] = aliases[0]
    return gate


def apply_goal(gate: dict, key: str, default_goals: bool) -> None:
    """Explicit goals require evidence. Bare metric limits can stand alone as hard constraints."""
    goal = gate.pop('goal', None)
    if 'acceptable' not in gate:
        if goal is False or (goal is None and not default_goals):
            return
        if key == 'max_worse':
            baseline = 0
        elif 'baseline' in gate:
            baseline = gate['baseline']
        elif goal is None and 'metric' in gate:
            return
        else:
            raise ValueError('绝对目标缺少实测基线，无法计算可接受值')
        if not numeric(baseline):
            raise ValueError('实测基线必须是有限数')
        # If the baseline already meets the limit, interpolation would make it stricter.
        expected = gate[key]
        improving = expected > baseline if key == 'min' else expected < baseline
        gate['acceptable'] = baseline + 0.8 * (expected - baseline) if improving else expected
    if not numeric(gate['acceptable']):
        raise ValueError('可接受值必须是有限数')
    if sum(bound in gate for bound in _BOUNDS) != 1:
        raise ValueError('目标需要一个期望边界和有限的 acceptable')
    if (key == 'min' and gate['acceptable'] > gate[key]) or (key != 'min' and gate['acceptable'] < gate[key]):
        raise ValueError('可接受值不能比期望值更严格')
