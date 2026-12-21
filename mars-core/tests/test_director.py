"""Director acceptance with scripted models and real project files, no network."""

import copy
import json
from types import SimpleNamespace

import pytest
import yaml
from mars import api
from mars.director import Result, ask, confirm, contract_draft, validate_result
from mars.objectives import validate
from mars.plot_request import interpret
from mars.run import Run
from mars.step2 import Evolver
from mars.store import Store


class Model:
    def __init__(self, results, tier="strong"):
        self.results = list(results)
        self.tier = tier
        self.calls = []

    def profile(self, role):
        return {"tier": self.tier}

    def structured(self, role, messages, schema, *, tag):
        self.calls.append((tag, messages))
        return schema.model_validate(self.results.pop(0))


@pytest.fixture
def project(tmp_path):
    (tmp_path / '.mars').mkdir()
    (tmp_path / '.mars/project.yaml').write_text(
        yaml.safe_dump(
            {
                "schema_version": 2,
                "metrics": {"fields": {"score": {"better": "higher"}, "size": {"better": "lower"}}},
                "checks": {"shape": {"command": "project check"}},
            }
        )
    )
    return tmp_path


@pytest.mark.parametrize(
    "text,gates",
    [
        (
            "把规模降下来，质量不能下降",
            [{"metric": "size", "max_worse": -5}, {"metric": "score", "max_worse": 0, "goal": False}],
        ),
        (
            "规模保持不变，优先提高质量",
            [{"metric": "score", "max_worse": -2}, {"metric": "size", "max_worse": 0, "goal": False}],
        ),
        (
            "规模可以增加，质量要尽可能提高",
            [{"metric": "score", "max_worse": -3}, {"metric": "size", "max_worse": 4, "goal": False}],
        ),
    ],
)
def test_three_goal_phrasings_produce_expected_editable_contracts_and_defaults(project, text, gates):
    original = copy.deepcopy(gates)
    model = Model([{"action": "research", "args": {"objective": text, "targets": {"gates": gates}}}])
    result = ask(project, text, {"page": "new-research"}, llm=model)
    contract = result["args"]
    assert contract["targets"]["gates"][0]["acceptable"] == pytest.approx(0.8 * original[0]["max_worse"])
    assert "acceptable" not in contract["targets"]["gates"][1]
    assert contract["budget"]["hours"] == 24 and contract["approval_mode"] == "key_nodes"
    assert contract["targets"]["gates"][0]["direction"] in ("lower", "higher")
    assert not (project / 'tasks').exists()  # asking does not confirm or consume compute
    edited = {
        **contract,
        "title": "Edited title",
        "budget": {**contract["budget"], "hours": 2},
        "approval_mode": "ai_takeover",
    }
    saved = confirm(project, "confirmed", edited)
    path = project / 'tasks/confirmed.yaml'
    assert saved["path"] == str(path)
    on_disk = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert on_disk["title"] == "Edited title" and not on_disk["human_approval"]
    assert "acceptable" not in on_disk["targets"]["gates"][1]
    history = json.loads((project / 'runs/director.jsonl').read_text(encoding="utf-8"))
    assert history["text"] == text and history["context"]["page"] == "new-research"


def test_explicit_limits_absolute_check_fields_and_acceptable_are_preserved(project):
    args = {
        "objective": "reduce a measured check",
        "targets": {"gates": [{"check": "shape", "field": "arbitrary.nested.field", "max": 5, "baseline": 10}]},
        "budget": {"tokens": 1234},
    }
    draft = contract_draft(project, args)
    assert draft["targets"]["gates"][0]["acceptable"] == 6
    assert draft["budget"]["tokens"] == 1234 and "hours" not in draft["budget"]
    args["targets"]["gates"][0]["acceptable"] = 7
    assert contract_draft(project, args)["targets"]["gates"][0]["acceptable"] == 7
    del args["targets"]["gates"][0]["baseline"]
    del args["targets"]["gates"][0]["acceptable"]
    with pytest.raises(ValueError, match="基线"):
        contract_draft(project, args)


def test_director_normalizes_model_gate_aliases_before_schema_validation(project):
    gates = [
        {
            "metric": "size",
            "operator": "<=",
            "threshold": 8,
            "unit": "KiB",
            "label": "Size",
            "note": "Keep small",
            "description": "Upper bound",
            "type": "absolute",
            "baseline": None,
        },
        {"metric": "score", "limit": 0.92, "direction": "higher", "acceptable": None, "stop": True},
        {"metric": "score", "operator": ">=", "threshold": 0.95, "baseline": 0.85},
        {"metric": "size", "max": 10, "max_worse": -0.2, "relative": True, "acceptable": ""},
        {"metric": "score", "min": 0.85, "max_worse": 0, "goal": False},
    ]
    args = {"objective": "reduce size", "targets": {"gates": gates}}
    original = copy.deepcopy(args)
    model = Model([{"action": "research", "args": args}])
    result = ask(project, "reduce size", llm=model)
    assert len(model.calls) == 1 and args == original
    targets = result["args"]["targets"]
    assert targets["gates"] == [
        {"metric": "size", "max": 8, "direction": "lower"},
        {"metric": "score", "min": 0.92, "direction": "higher", "stop": True},
        {"metric": "score", "min": 0.95, "direction": "higher", "baseline": 0.85, "acceptable": pytest.approx(0.93)},
        {
            "metric": "size",
            "max_worse": -0.2,
            "relative": True,
            "direction": "lower",
            "acceptable": pytest.approx(-0.16),
        },
        {"metric": "score", "max_worse": 0, "direction": "higher"},
    ]
    validate(targets, {"metrics": {"primary": "score", "fields": {"score": {}, "size": {}}}})


@pytest.mark.parametrize(
    "gate",
    [
        {"metric": "size", "max": 8, "baseline": 6},
        {"metric": "score", "min": 8, "baseline": 10},
    ],
)
def test_generated_acceptable_cannot_be_stricter_than_a_limit_already_met(project, gate):
    args = {"objective": "maintain performance", "targets": {"gates": [gate]}}
    assert contract_draft(project, args)["targets"]["gates"][0]["acceptable"] == 8


@pytest.mark.parametrize(
    "gate,message",
    [
        ({"max": 8, "goal": True}, "基线"),
        ({"max_worse": -0.1, "acceptable": -0.2}, "可接受值不能比期望值更严格"),
        ({"max": 3, "unknown": "typo"}, r"targets.gates.0.*unknown"),
        ({"threshold": 3, "limit": 4}, "边界不明确"),
        ({"min": 5, "threshold": 3}, "冲突"),
    ],
)
def test_gate_normalization_keeps_ambiguous_or_invalid_goals_visible(project, gate, message):
    args = {"objective": "reduce size", "targets": {"gates": [{"metric": "size", **gate}]}}
    with pytest.raises(ValueError, match=message):
        contract_draft(project, args)


@pytest.mark.parametrize("kind", ["research", "verify", "batch", "hpo", "survey", "analyze", "refine", "tool"])
def test_all_eight_task_kinds_are_plans_and_registry_is_injected(project, kind):
    registry = lambda: [
        {
            "name": "project_measure",
            "description": "Declared project function",
            "parameters": {"type": "object"},
            "execute": lambda: None,
        }
    ]
    task = project / 'tasks/selected.yaml'
    task.parent.mkdir()
    task.write_text('objective: selected operation\n')
    cfg = yaml.safe_load((project / '.mars/project.yaml').read_text())
    cfg.update(datasets=[{'name': 'sample'}], editable_config_keys=['rate'])
    (project / '.mars/project.yaml').write_text(yaml.safe_dump(cfg))
    params = {
        'research': {'task': str(task)},
        'verify': {'task': str(task)},
        'survey': {'task': str(task)},
        'refine': {'task': str(task), 'proposal': 'selected change'},
        'batch': {'configs': [{'baseline': True}], 'datasets': ['sample']},
        'hpo': {
            'target': {'kind': 'baseline'},
            'datasets': ['sample'],
            'metric': 'score',
            'params': [{'key': 'rate', 'type': 'float', 'mode': 'range', 'low': 0.01, 'high': 0.1}],
        },
        'analyze': {'name': 'project_measure', 'args': {'value': 2}},
        'tool': {'name': 'project_measure', 'args': {'value': 2}},
    }[kind]
    model = Model([{"action": "task", "args": {"kind": kind, "params": params}}])
    result = ask(project, "run the selected operation", {"selected": ["e1"]}, llm=model, registry=registry)
    assert result["args"]["kind"] == kind
    assert "project_measure" in model.calls[0][1][0]["content"]
    assert not (project / "runs/jobs").exists()


def test_tool_arguments_are_normalized_without_changing_the_model_result(project):
    params = {"name": "experiments", "arguments": {"limit": 3}}
    value = Result(action="task", args={"kind": "tool", "params": params})
    original = value.model_dump()
    registry = [{"name": "experiments", "parameters": {"type": "object", "required": ["limit"]}}]
    result = validate_result(project, value, registry=registry)
    assert result["args"] == {"kind": "tool", "params": {"name": "experiments", "args": {"limit": 3}}}
    assert value.model_dump() == original


@pytest.mark.parametrize(
    "kind, fields",
    [
        ("tool", {"arguments": {}, "unexpected": True}),
        ("tool", {"arguments": {}, "args": {}}),
        ("tool", {"arguments": "invalid"}),
        ("analyze", {"arguments": {}}),
    ],
)
def test_tool_arguments_alias_keeps_strict_task_validation(project, kind, fields):
    value = Result(action="task", args={"kind": kind, "params": {"name": "experiments", **fields}})
    with pytest.raises(ValueError, match="Additional properties"):
        validate_result(project, value, registry=[{"name": "experiments"}])


def test_weak_director_selects_option_then_generates_only_that_action(project):
    model = Model(
        [
            {"option": "answer", "reason": "read only"},
            {"action": "answer", "args": {"text": "No measured results", "experiments": []}},
        ],
        tier="weak",
    )
    result = ask(project, "what do we know", llm=model)
    assert result["action"] == "answer" and [tag for tag, _ in model.calls] == ["director.choice", "director.ask"]
    assert all(action in model.calls[0][1][0]["content"] for action in ("research", "task", "figure", "answer"))


def test_director_exposes_project_code_as_read_only_evidence(toy):
    class SourceModel(Model):
        def structured(self, role, messages, schema, *, tag):
            if tag == "director.ask":
                assert "topic=source" in messages[0]["content"]
                assert "source" in json.dumps(schema.model_json_schema())
            else:
                evidence = self._local.context_request["entries"][-1]
                assert json.loads(evidence.full)["content"] == (toy / "source/model.py").read_text(encoding="utf-8")
            return super().structured(role, messages, schema, tag=tag)

    model = SourceModel(
        [
            {"action": "read", "args": {"topic": "source", "path": "source/model.py"}},
            {"action": "answer", "args": {"text": "Read the source."}},
        ]
    )
    model._local = SimpleNamespace()
    assert ask(toy, "当前模型的架构是什么？", llm=model)["action"] == "answer"
    assert len(model.calls) == 2


@pytest.mark.parametrize(
    "context, text",
    [
        ({}, "请细化两级块蝶形叠加 3M 实乘分解方案"),
        ({"page": "new-research"}, "叠加两条训练曲线"),
        ({"page": "study-draft"}, "画残差随步数变化曲线"),
        ({"page": "discussion"}, "叠图"),
    ],
)
def test_research_discussion_bypasses_plot_routing(project, context, text):
    model = Model([{"action": "answer", "args": {"text": "请选择字段"}}])
    assert interpret(project, text, context, llm=model) is None
    assert not model.calls


@pytest.mark.parametrize(
    "text", ["叠加两条训练曲线", "画残差随步数变化曲线", "将两组频谱叠在一起", "两组散点叠在一起", "叠图"]
)
def test_explicit_plot_requests_reach_plot_model(project, text):
    figure = {"title": text, "type": "line", "series": [{"source": {"table": "score"}}]}
    model = Model([{"action": "figure", "args": figure}])
    assert interpret(project, text, {}, llm=model)["action"] == "figure"
    assert model.calls[0][0] == "director.plot"


@pytest.mark.parametrize("type", ["line", "scatter", "bar", "heatmap", "box", "lineage"])
def test_chart_format_whitelist_and_cited_answers_are_project_scoped(project, type):
    eid = Store(project).record_experiment({"ok": True, "metrics": {"score": 2}})
    figure = {
        "title": "compare",
        "type": type,
        "series": [
            {"source": {"table": "score", "filter": {}}, "transform": [{"op": "smooth", "n": 8}], "label": "measured"}
        ],
        "x": {},
        "y": {},
    }
    result = validate_result(project, Result(action="figure", args=figure))
    assert result["args"] == figure
    answer = validate_result(project, Result(action="answer", args={"text": "Measured", "experiments": [eid]}))
    assert answer["args"]["experiments"] == [eid]
    with pytest.raises(ValueError, match="不存在"):
        validate_result(project, Result(action="answer", args={"text": "Wrong project", "experiments": ["foreign"]}))
    figure["series"][0]["transform"] = [{"op": "execute_python"}]
    with pytest.raises(ValueError, match="白名单"):
        validate_result(project, Result(action="figure", args=figure))


@pytest.mark.parametrize("mutation", ["unknown_field", "nan", "budget", "approval", "acceptable"])
def test_invalid_contracts_are_rejected_without_writing(project, mutation):
    spec = {"objective": "goal", "targets": {"gates": [{"metric": "score", "max_worse": -2}]}}
    if mutation == "unknown_field":
        spec["targets"]["gates"][0]["metric"] = "not-declared"
    if mutation == "nan":
        spec["targets"]["gates"][0]["max_worse"] = float("nan")
    if mutation == "budget":
        spec["budget"] = {"hours": -1}
    if mutation == "approval":
        spec["approval_mode"] = "unrecognized"
    if mutation == "acceptable":
        spec["targets"]["gates"][0]["acceptable"] = -4
    with pytest.raises(ValueError):
        contract_draft(project, spec)
    assert not (project / 'tasks').exists()


def test_confirmation_rejects_path_escape_and_existing_manual_contract(project):
    spec = {"objective": "goal", "targets": {"gates": [{"metric": "score", "max_worse": -2}]}}
    with pytest.raises(ValueError):
        confirm(project, "../escape", spec)
    confirm(project, "saved", spec)
    original = (project / 'tasks/saved.yaml').read_bytes()
    with pytest.raises(FileExistsError):
        confirm(project, "saved", {**spec, "title": "overwrite"})
    assert (project / 'tasks/saved.yaml').read_bytes() == original


def test_unrecognized_chart_column_returns_candidates_instead_of_guessing(project):
    result = validate_result(
        project,
        Result(
            action="figure",
            args={"title": "unknown", "type": "scatter", "series": [{"source": {"table": "misspelled"}}]},
        ),
    )
    assert result["action"] == "answer" and "score" in result["args"]["choices"]


def test_handwritten_legacy_contract_runs_without_acceptable_or_migration(toy):
    original = (toy / 'tasks/research.yaml').read_bytes()
    run = Run.open(toy / 'runs/legacy-contract', toy / 'tasks/research.yaml', project_root=toy)
    assert all('acceptable' not in g for g in run.contract['targets']['gates'])
    result = Evolver(run)._verify(run.kernel.base)
    assert result['passed'] and (toy / 'tasks/research.yaml').read_bytes() == original
    assert api.API_VERSION == 16
