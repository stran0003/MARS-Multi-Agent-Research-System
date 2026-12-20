"""Audit temporary runs without calling a model or accessing a real project."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from types import SimpleNamespace

import pytest
from mars import context, llm, memory_library, predictions
from mars.trace_audit import audit_context, read_trace, single_copy_predictions
from mars.trace_audit.context_audit import reference_proof


@pytest.fixture
def prediction(tmp_path, monkeypatch):
    """Exercise native prepare_call, replacing project materials and the transport client."""
    body = json.dumps({"id": "P00", "title": "不应出现在报告中的提案正文" * 9}, ensure_ascii=False)
    entry = context.Entry("predict:P00", "current_evidence", body, required=True)
    monkeypatch.setattr(context, "collect", lambda *args, **kwargs: [entry])
    monkeypatch.setattr(memory_library, "initialize", lambda *args: {})
    run = SimpleNamespace(
        run_dir=tmp_path / "runs" / "sample", kernel=SimpleNamespace(scope=SimpleNamespace(root=tmp_path))
    )
    run.run_dir.mkdir(parents=True)
    run.llm = SimpleNamespace(
        context_run=run,
        project_root=tmp_path,
        profile=lambda role: {},
        context_budget=lambda role: 32000,
        _local=SimpleNamespace(context_request={"fixed_only": True}),
    )
    history = dict.fromkeys(predictions.PROBABILITIES, 0.5)
    request = [
        {
            "role": "user",
            "content": f"只预测当前一个方案，差值按主指标方向取越大越差；分位数按 10/50/90%。\n{body}\n历史成功率：{history}",
        },
        llm.schema_message(predictions.Prediction),
    ]

    def send(**params):
        messages, ref = context.prepare_call(
            llm=run.llm, role="strong", messages=request, tag="step1.predict", params=params
        )
        path = tmp_path / ref
        receipt = json.loads(path.read_bytes())
        assert messages == receipt["messages"]
        return path, receipt

    return run, send, body


def test_duplicate_layout_is_read_only_and_excludes_payloads(prediction):
    run, send, body = prediction
    prepare = context.prepare_call
    with single_copy_predictions(run):
        assert context.prepare_call is prepare
        path, receipt = send()
    original = deepcopy(receipt)
    report = audit_context(receipt)
    assert receipt == original and not path.name.startswith("atlas-")
    assert "提案正文" not in json.dumps(report, ensure_ascii=False)
    packing, overlap = report["packing"], report["overlap"]
    assert [m["purpose"] for m in packing["messages"]] == ["evidence", "prediction", "schema"]
    assert packing["roles"] == {"user": packing["chars"]}
    assert packing["materials"][0]["body_chars"] == len(body)
    assert packing["duplicates"][0]["source_material"] == 1
    assert packing["duplicate_chars"] == overlap["duplicate_chars"] == len(body)
    assert packing["duplicate_bytes"] == overlap["duplicate_bytes"] == len(body.encode())
    assert packing["chars"] - overlap["after_chars"] == overlap["saved_chars"] > 0
    assert packing["bytes"] - overlap["after_bytes"] == overlap["saved_bytes"] > overlap["saved_chars"]


def test_single_copy_is_scoped_and_verifiable(prediction):
    run, send, body = prediction
    prepare = context.prepare_call
    with pytest.raises(InterruptedError), single_copy_predictions(run, enabled=True):
        with pytest.raises(RuntimeError), single_copy_predictions(run, enabled=True):
            pytest.fail("nested adapter")
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert not pool.submit(send).result()[0].name.startswith("atlas-")
        assert not send(tools=[])[0].name.startswith("atlas-")
        path, reduced = send()
        raise InterruptedError
    assert context.prepare_call is prepare
    assert path.name.startswith("atlas-")
    original = json.loads(path.with_name(path.name.removeprefix("atlas-")).read_bytes())
    assert body in original["messages"][1]["content"] and body not in reduced["messages"][1]["content"]
    assert original["entries"][1:] == reduced["entries"][1:]
    assert reduced["tokens"] == sum(e["tokens"] for e in reduced["entries"]) < original["tokens"]
    assert reduced["reserved_tokens"] == reduced["entries"][0]["tokens"]
    reader = SimpleNamespace(load=lambda name: json.loads((run.run_dir / name).read_bytes()))
    ref = path.relative_to(run.run_dir).as_posix()
    assert reference_proof(reader, ref, reduced) == audit_context(original)["overlap"]
    assert audit_context(reduced)["overlap"] is None
    reduced["tokens"] += 1
    assert reference_proof(reader, ref, reduced) is None


@pytest.mark.parametrize("damage", ["history", "entry", "dropped", "schema", "extra"])
def test_ambiguous_proposals_do_not_get_savings(prediction, damage):
    _, send, _ = prediction
    _, receipt = send()
    if damage == "history":
        receipt["messages"][1]["content"] += "?"
    elif damage == "entry":
        receipt["entries"][1]["source"] = "other"
    elif damage == "dropped":
        receipt["dropped"] = [{"id": "predict:P01"}]
    elif damage == "schema":
        receipt["messages"][-1]["content"] = "{}"
    elif damage == "extra":
        receipt["messages"].append(receipt["messages"][1])
    assert audit_context(receipt)["overlap"] is None


def test_material_and_message_copies_and_tool_protocol():
    secret = "内部文档"
    entries = [context.Entry(k, "project_material", secret, source="private", required=True) for k in ("a", "b")]
    result = context.assemble(entries, 1024)
    messages = [
        {"role": "user", "content": result["text"]},
        {"role": "system", "content": "重复指令"},
        {"role": "system", "content": "重复指令"},
        {"role": "assistant", "content": None, "tool_calls": [{"name": "private"}]},
        {"role": "tool", "content": "private"},
    ]
    manifest = {"messages": messages, "entries": [{"id": "current_call"}, *result["entries"]]}
    report = audit_context(manifest)
    assert "private" not in json.dumps(report)
    packing = report["packing"]
    material, message = packing["duplicates"]
    assert (material["source_material"], material["duplicate_material"]) == (1, 2)
    assert (message["source_message"], message["duplicate_message"]) == (2, 3)
    assert packing["messages"][3]["purpose"] == "action" and packing["messages"][3]["chars"] == 0
    assert packing["roles"]["system"] == 8 and report["overlap"] is None
    messages[0]["content"] += "?"
    assert not audit_context(manifest)["packing"]["materials"]
    messages[1]["content"] = []
    assert audit_context(manifest)["packing"] is None


@pytest.mark.parametrize("outside", [False, True])
def test_single_copy_never_overwrites_or_follows_outside_refs(prediction, monkeypatch, outside):
    run, send, _ = prediction
    path, receipt = send()
    if outside:
        other = run.run_dir.parent / "other" / "context" / path.name
        other.parent.mkdir(parents=True)
        other.write_bytes(path.read_bytes())
        path = other
    target = path.with_name("atlas-" + path.name)
    if not outside:
        target.write_bytes(b"existing")
    native = receipt["messages"], str(path.relative_to(run.llm.project_root))
    monkeypatch.setattr(context, "prepare_call", lambda *args, **kwargs: native)
    with single_copy_predictions(run, enabled=True):
        assert send() == (path, receipt)
    assert not target.exists() if outside else target.read_bytes() == b"existing"


def save(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def append(path, data):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(data, ensure_ascii=False) + "\n")


def activity(root, name, tag, **fields):
    event = {"stage": "activity", "activity_id": f"activity-{name}", "status": "completed", "tag": tag}
    event.update(fields)
    append(root / "events.jsonl", event)


def model(root, name, messages, output, *, tag="coder.gateway", scope="r0", manifest=None):
    ref = f"context/{name}.json"
    usage = {"input_tokens": 200, "output_tokens": 10, "cached_tokens": 4}
    metadata = {"tag": tag, "role": "strong", "model": "demo", **usage}
    if manifest is None:
        save(
            root / ref,
            {
                "tag": tag,
                "role": "strong",
                "messages": messages,
                "entries": [{"id": "current_call", "tokens": 80}],
                "tokens": 80,
                "budget": 800,
            },
        )
    else:
        ref = f"context/{manifest.name}"
    full = f"runs/{root.name}/{ref}".replace("/", "\\")
    inputs = {"context_manifest": full, "messages": messages}
    activity(root, name, **metadata, round=scope, output=output, inputs=inputs)
    call = dict(**metadata, call_id=name, prompt=messages, context_manifest=ref, output=output, ok=True)
    append(root / "llm_calls.jsonl", call)
    return call


def tool_cycle(root, *, mismatch=False):
    prefix = [{"role": "user", "content": "private task"}]
    args = {"questions": [{"options": ["one"]}]}
    fn = {"name": "AskUserQuestion", "arguments": json.dumps(args)}
    declaration = {"role": "assistant", "content": None, "tool_calls": [{"id": "tc", "function": fn}]}
    model(root, "a", prefix, declaration)
    activity(
        root,
        "tool",
        "tool.AskUserQuestion",
        status="failed",
        inputs={} if mismatch else args,
        output={"toolName": "AskUserQuestion", "toolCallId": "tc"},
    )
    issue = {
        "code": "too_small",
        "path": ["questions", 0, "options"],
        "origin": "array",
        "minimum": 2,
        "inclusive": True,
    }
    receipt = {"role": "tool", "tool_call_id": "tc", "content": "validation " + json.dumps([issue])}
    messages = [*prefix, declaration, receipt]
    model(root, "b", messages, "retry")
    model(root, "c", [*messages, {"role": "assistant", "content": "retry"}], "finished")


def test_tool_links_first_receipt_reuse_and_structured_failure(tmp_path):
    append(tmp_path / "llm_calls.jsonl", {"model": "demo", "role": "strong", "context_length": 1000})
    tool_cycle(tmp_path)
    data = read_trace(tmp_path)
    assert "private task" not in json.dumps(data)
    caller, tool, first, reuse = data["items"]
    assert caller["relations"] == [{"kind": "invoked", "event_index": 1}]
    assert first["relations"] == [{"kind": "returned", "event_index": 1}]
    assert tool["relations"] == [{"kind": "request", "event_index": 0}, {"kind": "receipt", "event_index": 2}]
    assert tool["issue"] == {"code": "too_small", "field": "questions[0].options", "minimum": 2, "actual": 1}
    for row, new in ((first, True), (reuse, False)):
        assert row["usage_verified"] and row["budget_ratio"] == 0.1
        assert row["packing"]["tool_links"] == [{"declaration": 2, "response": 3, "event_index": 1, "first": new}]
    assert "relations" not in reuse
    summary = data["summary"]
    assert summary["models"] == 3 and summary["tools"] == summary["tool_failures"] == 1
    assert summary["peak_window_ratio"] == 0.2 and summary["total_tokens"] == 630


@pytest.mark.parametrize("mismatch", [True, False])
def test_ambiguous_or_mismatched_tools_are_never_attributed(tmp_path, mismatch):
    tool_cycle(tmp_path, mismatch=mismatch)
    if not mismatch:
        activity(tmp_path, "other", "tool.AskUserQuestion", tool_call_id="tc", inputs={})
    for item in read_trace(tmp_path)["items"]:
        assert not item.get("relations") and not item.get("issue")
        assert not (item.get("packing") or {}).get("tool_links")


def test_timeline_sorts_without_changing_event_indices(tmp_path):
    (tmp_path / "events.jsonl").write_text("{unfinished\n", encoding="utf-8")
    activity(tmp_path, "m", "step1.propose", started=10, status="running", model="demo")
    activity(
        tmp_path,
        "eval",
        "step2.verify",
        started=6,
        finished=7,
        inputs={"kind": "evaluate", "seed": 0},
        output={"stdout": 'sensitive line\n{"metrics":{"loss":0.2}}'},
    )
    activity(tmp_path, "checks", "step2.checks", started=8)
    save(
        tmp_path / "approvals.json",
        {"proposals": {"created": 1, "answered": 3, "answer": {"approve": True, "_gate_record_id": "done"}}},
    )
    append(tmp_path / "events.jsonl", {"stage": "gate", "actor": "human", "gate_record_id": "done"})
    data = read_trace(tmp_path)
    order = [(x["kind"], x["event_index"]) for x in data["items"]]
    assert order == [("human", None), ("eval", 2), ("check", 3), ("model", 1)]
    assert data["items"][1]["output"] == "loss=0.2"
    assert data["items"][-1]["duration_s"] is None and data["warnings"]


def test_exclusive_proposals_require_exact_round_content_and_unique_call(tmp_path):
    messages = [{"role": "user", "content": "task"}]
    for n in range(2):
        draft = {"id": "P00", "title": f"round {n}", "changes": [{"change": "x"}]}
        other = dict(draft, id="P01")
        folder = tmp_path / f"step1/r{n}"
        save(folder / "proposals.json", [draft, other])
        for k, plan in enumerate([draft, other]):
            model(tmp_path, f"r{n}p{k}", messages, json.dumps(plan), tag="step1.propose", scope=f"r{n}")
    model(tmp_path, "retry", messages, json.dumps(other), tag="step1.propose", scope="r1")
    model(tmp_path, "wrong", messages, json.dumps(draft), tag="step1.propose", scope="r0")
    assert len(read_trace(tmp_path, proposal="P00")["items"]) == 2
    data = read_trace(tmp_path, proposal="P00", round=1)
    assert [x["event_index"] for x in data["items"]] == [2]
    assert data["summary"]["total_tokens"] == 210
    assert not read_trace(tmp_path, proposal="P01", round=1)["items"]
    assert len(read_trace(tmp_path, round=0)["items"]) == 3


@pytest.mark.parametrize("enabled", [True, False])
def test_prediction_trace_binds_the_transmitted_proposal_and_counts_savings_once(prediction, enabled):
    run, send, raw = prediction
    with single_copy_predictions(run, enabled=enabled):
        path, manifest = send()
    root = run.run_dir
    save(root / "step1/r0/judged_proposals.json", [{"proposal": json.loads(raw)}])
    model(
        root,
        "prediction",
        manifest["messages"],
        json.dumps(dict.fromkeys(predictions.PROBABILITIES, 0.5)),
        tag="step1.predict",
        manifest=path,
    )
    data = read_trace(root, proposal="P00", round=0)
    (row,) = data["items"]
    assert row["usage_verified"] and raw not in json.dumps(data, ensure_ascii=False)
    if enabled:
        assert row["packing"]["reference"]["proposal"] == "P00"
        assert data["summary"]["reducible_chars"] == 0
    else:
        assert data["summary"]["duplicate_chars"] == len(raw)
        assert data["summary"]["duplicate_bytes"] == len(raw.encode())
        assert data["summary"]["reducible_bytes"] > data["summary"]["reducible_chars"] > 0


@pytest.mark.parametrize("damage", ["call", "prompt", "duplicate", "role"])
def test_inconsistent_or_private_call_is_not_packed(tmp_path, damage):
    output = {"role": "system", "content": "private answer"} if damage == "role" else "answer"
    call = model(tmp_path, "receipt", [{"role": "user", "content": "private message"}], output)
    if damage == "call":
        append(tmp_path / "llm_calls.jsonl", dict(call, output="conflicting"))
    elif damage == "prompt":
        save(tmp_path / "context/receipt.json", {"messages": [{"role": "user", "content": "unrelated"}]})
    elif damage == "duplicate":
        append(tmp_path / "llm_calls.jsonl", dict(call, call_id="second"))
    data = read_trace(tmp_path)
    assert data["warnings"] and "private message" not in json.dumps(data) and "private answer" not in json.dumps(data)
    assert all(not item.get("packing") for item in data["items"])


def test_model_provider_prefix_and_verified_fallback(tmp_path):
    tmp_path = tmp_path / "run.v2"
    tmp_path.mkdir()
    messages = [{"role": "user", "content": "task"}]
    call = model(tmp_path, "fallback", messages, "answer")
    events = tmp_path / "events.jsonl"
    save(events, dict(json.loads(events.read_bytes()), model="provider/demo"))
    logs = tmp_path / "llm_calls.jsonl"
    logs.write_text("", encoding="utf-8")
    append(logs, {"model": "provider/demo", "role": "strong", "context_length": 4000})
    append(logs, dict(call, model="provider/demo", status="degraded_completed", requested_role="fast"))
    (row,) = read_trace(tmp_path)["items"]
    assert row["usage_verified"] and row["degraded"] and row["requested_role"] == "fast"
    assert row["model"] == "provider/demo" and row["window_ratio"] == 0.05


def test_debate_and_judgment_use_their_own_versions(tmp_path):
    folder = tmp_path / "step1/r0"
    critique = {"issues": [], "verdict": "accept", "proposal_id": "P00"}
    rebuttal = [{"issue": "time", "response": "shorten"}]
    reviewed = {"id": "P00", "title": "short"}
    turn = {
        "proposal_before": {"id": "P00", "title": "original"},
        "rebuttals": rebuttal,
        "critiques": [{**critique, "role": "reviewer"}, {**critique, "role": "peer", "status": "skipped"}],
    }
    save(folder / "debate.json", [{"proposal": reviewed, "debate_rounds": [turn]}])
    save(folder / "judged_proposals.json", [{"proposal": {**reviewed, "title": "later edit"}}])
    for tag, answer in (
        ("critique.reviewer", critique),
        ("critique.peer", critique),
        ("revise.replace", {"fields": {"title": "short"}, "rebuttals": rebuttal}),
    ):
        model(
            tmp_path,
            tag.replace(".", "-"),
            [{"role": "user", "content": "task"}],
            "```json\n" + json.dumps(answer) + "\n```",
            tag="step1." + tag,
        )
    assert [row["tag"] for row in read_trace(tmp_path, proposal="P00")["items"]] == [
        "step1.critique.reviewer",
        "step1.revise.replace",
    ]


def test_edit_exposes_counts_without_file_contents(tmp_path):
    activity(tmp_path, "edit", "tool.Edit", inputs={"old_string": "first fragment", "new_string": "second fragment"})
    (row,) = read_trace(tmp_path)["items"]
    assert "fragment" not in json.dumps(row)
    assert (row["edit_before_chars"], row["edit_after_chars"]) == (14, 15)
