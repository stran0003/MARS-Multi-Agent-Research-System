"""Exercise Step 1 provenance and pretrain versions at the public, read-only boundary."""

import json
from copy import deepcopy

import pytest
from mars_app.replay.traceability import build_traceability


def _save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _proposal(root, n=0, ref="ref-A"):
    folder = root / f"step1/r{n}"
    draft = {
        "id": "P00",
        "title": "Draft",
        "implementation_spec": "two terms",
        "changes": [{"change": "use two terms"}],
        "evidence": [{"id": "K1", "how_used": "base"}],
    }
    proposal = {
        "id": "P00",
        "title": "Revised",
        "implementation_spec": "four terms",
        "changes": [{"change": "add two more terms"}],
        "evidence": [{"id": "E00", "how_used": "scaling"}, {"id": "E01"}, {"id": "E02"}],
    }
    hand = {"id": "P00", "round": n, "proposal": proposal, "proposal_ref": {"id": "P00", "reference": ref}}
    _save(folder / "proposals.json", [{"proposal": draft}])
    _save(folder / "judged_proposals.json", [{"proposal": proposal}])
    _save(folder / "handoff.json", [hand])
    _save(folder / "sources.json", [{"id": "S1", "title": f"Paper {n}"}])
    _save(
        folder / "cards.json",
        [
            {"id": "E00", "source_id": "S1", "verified": True},
            {"id": "E01", "source_id": "S1", "verified": True},
            {"id": "E02", "source_id": "S1", "verified": False},
        ],
    )
    _save(
        folder / "kb_cited.json",
        [
            {
                "id": "K1",
                "kind": "baseline_code",
                "source": r"C:\private\model.py",
                "title": "def f",
                "text": "hidden contents",
            }
        ],
    )
    return hand


def _implementation(root, hand):
    folder = root / "step2/F2_P00/i1"
    record = {
        "branch": "cand/c1-repair1",
        "commit": "b" * 40,
        "iteration": 1,
        "task": {"implementation_spec": "restore fourth term"},
        "pretrain": {"repairs": 1, "passed": True},
        "finalized": True,
    }
    attempt = {
        "candidate": "c1",
        "failed": "consistency",
        "repair_from": "a" * 40,
        "task": {"implementation_spec": "four terms"},
        "report": {"consistency": {"mismatches": [{"field": "params", "declared": 4, "measured": [3]}]}},
    }
    _save(folder / "record.json", record)
    _save(folder / "pretrain.json", {"attempts": [attempt]})
    route = {"id": "F2_P00", "proposal": hand["proposal"], "proposal_ref": hand["proposal_ref"], "history": [record]}
    _save(root / "step2/families.json", [route])
    return deepcopy(route), attempt


def test_repair_and_actual_measurement_belong_to_the_right_handoff(tmp_path):
    _proposal(tmp_path)
    _implementation(tmp_path, _proposal(tmp_path, 2, "ref-B"))
    result = build_traceability(tmp_path)
    other, plan = result["proposals"]
    assert other["implementations"] == []
    assert plan["selected"] and plan["reviewed"]
    assert plan["implementations"] == ["c1-repair1"]
    assert plan["original_title"] == "Draft" and plan["title"] == "Revised"
    assert plan["original_changes"] == ["use two terms"]
    assert plan["changes"] == ["add two more terms"]
    assert plan["draft_citations"] == [{"id": "K1", "kind": "local", "source": "K1", "use": "base"}]
    assert [c["kind"] for c in plan["citations"]] == ["paper", "paper", "unresolved"]
    assert [(p["round"], p["cards"]) for p in result["papers"]] == [(0, ["E00", "E01"]), (2, ["E00", "E01"])]
    assert result["materials"][1]["file"] == "model.py"
    assert all(fragment not in json.dumps(result) for fragment in ("private", "hidden contents", "ref-B"))
    (candidate,) = result["candidates"]
    assert candidate["origin"] == {"id": "P00", "round": 2}
    assert candidate["spec_change"] == "changed"
    assert candidate["commit"] == "b" * 40
    (failed,) = candidate["attempts"]
    assert failed["candidate"] == "c1" and failed["commit"] == "a" * 40
    assert failed["check"] == "consistency" and failed["spec_change"] == "same"
    assert failed["mismatches"] == [{"name": "params", "declared": 4, "measured": [3]}]


@pytest.mark.parametrize("damage", ["wrong_candidate", "same_commit", "invalid_hash", "missing_attempt", "wrong_check"])
def test_bad_pretrain_history_cannot_relabel_the_final_commit(tmp_path, damage):
    _, attempt = _implementation(tmp_path, _proposal(tmp_path))
    if damage == "wrong_candidate":
        attempt["candidate"] = "c2"
    if damage == "same_commit":
        attempt["repair_from"] = "b" * 40
    if damage == "invalid_hash":
        attempt["repair_from"] = "not-a-revision"
    if damage == "wrong_check":
        attempt["failed"] = "description"
    _save(tmp_path / "step2/F2_P00/i1/pretrain.json", {"attempts": [] if damage == "missing_attempt" else [attempt]})
    (candidate,) = build_traceability(tmp_path)["candidates"]
    assert candidate["attempts"] == []
    assert candidate["commit"] == "b" * 40 and candidate["origin"]["round"] == 0


@pytest.mark.parametrize("damage", ["ambiguous", "route", "commit", "reference", "handoff", "empty_final", "no_review"])
def test_same_id_is_insufficient_for_an_origin(tmp_path, damage):
    hand = _proposal(tmp_path)
    route, _ = _implementation(tmp_path, hand)
    if damage == "ambiguous":
        _proposal(tmp_path, 1)
    if damage == "route":
        route["proposal"]["implementation_spec"] = "different"
    if damage == "commit":
        route["history"][0]["commit"] = "a" * 40
    if damage == "reference":
        route["proposal_ref"]["reference"] = "ref-B"
    if damage == "handoff":
        _save(tmp_path / "step1/r0/handoff.json", [hand, hand])
    if damage == "no_review":
        _save(tmp_path / "step1/r0/judged_proposals.json", [])
    _save(tmp_path / "step2/routes_final.json", [] if damage == "empty_final" else [route])
    result = build_traceability(tmp_path)
    (candidate,) = result["candidates"]
    assert candidate["origin"] is None and candidate["spec_change"] == "unknown"
    assert all(not plan["implementations"] for plan in result["proposals"])


@pytest.mark.parametrize("damage", ["duplicate", "local_only", "carried", "mismatched_title"])
def test_card_requires_unambiguous_evidence_from_this_round(tmp_path, damage):
    hand = _proposal(tmp_path)
    folder = tmp_path / "step1/r0"
    if damage == "duplicate":
        _save(folder / "sources.json", [{"id": "S1", "title": "A"}, {"id": "S1", "title": "B"}])
    if damage == "local_only":
        _save(folder / "research_status.json", {"local_only": True})
    if damage == "carried":
        _save(folder / "judged_proposals.json", [{"proposal": hand["proposal"], "carried_from": "r2"}])
    if damage == "mismatched_title":
        _save(folder / "cards.json", [{"id": "E00", "source_id": "S1", "title": "other", "verified": True}])
    (plan,) = build_traceability(tmp_path)["proposals"]
    assert {item["kind"] for item in plan["citations"]} == {"unresolved"}


def test_reviewed_content_is_not_mislabeled_as_a_different_handoff(tmp_path):
    hand = _proposal(tmp_path)
    hand["proposal"]["implementation_spec"] = "unrelated handoff"
    _save(tmp_path / "step1/r0/handoff.json", [hand])
    _implementation(tmp_path, hand)
    result = build_traceability(tmp_path)
    (plan,) = result["proposals"]
    assert plan["reviewed"] and not plan["selected"] and not plan["implementations"]
    assert plan["spec"] == "four terms"
    assert result["candidates"][0]["origin"] is None


def test_missing_draft_does_not_reuse_the_handoff_as_original(tmp_path):
    _proposal(tmp_path)
    _save(tmp_path / "step1/r0/proposals.json", [])
    (plan,) = build_traceability(tmp_path)["proposals"]
    assert plan["selected"] and plan["changes"]
    assert not any(plan[key] for key in ("original_title", "original_spec", "original_changes", "draft_citations"))


def test_multiple_returns_preserve_the_order_and_absence_of_a_commit(tmp_path):
    route, attempt = _implementation(tmp_path, _proposal(tmp_path))
    record = route["history"][0]
    record["branch"] = "cand/c1-repair2"
    record["pretrain"]["repairs"] = 2
    folder = tmp_path / "step2/F2_P00/i1"
    _save(folder / "record.json", record)
    _save(tmp_path / "step2/routes_final.json", [route])
    first = {"candidate": "c1", "failed": "description"}
    attempt["candidate"] = "c1-repair1"
    _save(folder / "pretrain.json", {"attempts": [first, attempt]})
    (candidate,) = build_traceability(tmp_path)["candidates"]
    assert candidate["origin"] == {"id": "P00", "round": 0}
    assert [(a["candidate"], a["commit"]) for a in candidate["attempts"]] == [("c1", ""), ("c1-repair1", "a" * 40)]
    assert candidate["commit"] == "b" * 40
