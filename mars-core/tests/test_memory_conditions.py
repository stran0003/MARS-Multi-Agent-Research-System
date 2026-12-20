"""Counterexamples for condition gates, conservative recall and stage assembly."""

import pytest
from mars.memory_conditions import build_stage_package, extract_coordinates, find_alternatives, screen_memory


def card(key, body, title="验证实验", **fields):
    return dict(id=key, title=title, body=body, source="lab/log", **fields)


def reasons(preview):
    return {row["id"]: row["reason"] for row in preview["skipped"]}


def ids(rows):
    return [row["id"] for row in rows]


@pytest.mark.parametrize(
    "fragment",
    ["B46", "split 32", "MAE", "301 steps", "top 3", "seed 6", "noisy"],
)
def test_wrong_coordinate_never_returns_even_by_manual_selection(fragment):
    row = card("a", "候选 B45 切分 31，无噪声，种子 5，300 步，保留 2 个，均方误差 0.1")
    result = screen_memory(f"验证实验 {fragment}", [row], include_ids=["a"])
    assert not result["text"] and not result["alternatives"]
    assert reasons(result) == {"a": "condition_mismatch"}
    assert result["skipped"][0]["gaps"]


def test_specific_cross_language_coordinates_can_supply_a_direct_answer():
    good = card("a", "候选 B45，切分 411，验证均方误差为 0.041")
    bad = card("b", "候选 B45，切分 412，验证均方误差为 0.026")
    query = "Which validation MSE was reported for B45 on split 411?"
    result = screen_memory(query, [bad, good])
    assert extract_coordinates(query)["split"] == {"411"}
    assert ids(result["selected"]) == ["a"]
    assert "均方误差" in result["selected"][0]["matched"]
    assert reasons(result) == {"b": "condition_mismatch"}
    assert "0.026" not in result["text"]


@pytest.mark.parametrize("query", ["验收判据", "验收判据 误差严格小于 0.3 dB"])
def test_opposite_bounds_are_resolved_before_ranking_or_budget(query):
    rows = [card(sign, f"误差严格{sign} 0.3 dB", "验收判据") for sign in ("大于", "小于")]
    result = screen_memory(query, rows, budget=46)
    assert not result["text"] and not result["alternatives"]
    assert reasons(result)["小于"] == "criterion_conflict"
    assert "duplicate" not in reasons(result).values()
    approved = screen_memory(query, rows, include_ids=["小于"])
    assert ids(approved["selected"]) == ["小于"] and "大于" not in approved["text"]
    assert not screen_memory(query, rows, include_ids=["大于", "小于"])["text"]


def test_wrong_direction_and_version_do_not_reenter_as_alternatives():
    rows = [card("a", "误差 > 0.3 dB", version=2), card("b", "误差 < 0.3 dB", version=1)]
    preview = screen_memory("验证实验 v2 误差严格小于 0.3 dB", rows, include_ids=["a", "b"])
    assert reasons(preview) == {"a": "condition_mismatch", "b": "version_conflict"}
    assert not preview["text"] and not preview["alternatives"]
    assert not find_alternatives("validation v3", rows)


@pytest.mark.parametrize("query", ["水下声呐分类的采样方法", "候选 B45 的均方误差是多少？", "置信区间是多少"])
def test_insufficient_evidence_cannot_be_supplied_by_tags_or_sources(query):
    row = card("a", "只验证过图像分类", title="图像分类", tags=["B45", "均方误差"])
    row["source"] = "B45 MSE 0.01 置信区间 95%"
    preview = screen_memory(query, [row], include_ids=["a"])
    assert not preview["text"] and not preview["alternatives"]
    assert preview["package"]["references"] == []


def test_suggestions_require_opt_in_and_do_not_displace_direct_hits():
    rows = [card(str(i), f"调整学习率时复核正则化强度，方案 {i}") for i in range(4)]
    query = "How should I retune regularization after changing the learning rate?"
    preview = screen_memory(query, rows)
    assert not preview["text"] and preview["used"] == 0
    assert len(preview["alternatives"]) == 2
    assert preview["alternatives"] == find_alternatives(query, rows)
    assert len(preview["skipped"]) == 2
    chosen = preview["alternatives"][0]["id"]
    reviewed = screen_memory(query, rows, include_ids=[chosen])
    assert ids(reviewed["selected"]) == [chosen] and reviewed["selected"][0]["reason"] == "manual"
    assert chosen not in ids(reviewed["alternatives"])
    assert reasons(screen_memory(query, rows, include_ids=[chosen], budget=5))[chosen] == "over_budget"
    english = card("e", "Retune regularization after changing the learning rate.")
    assert not screen_memory(query, [*rows, english])["alternatives"]
    assert ids(find_alternatives("学习率", [english])) == ["e"]


def test_manual_removal_budget_and_reference_offsets_are_exact():
    rows = [card("a", "重复核对验证结果 🧪"), card("b", "核对第二次实验"), card("c", "核对第二次实验。")]
    preview = screen_memory("验证实验", rows, stage="summary")
    assert reasons(preview) == {"c": "duplicate"}
    package = preview["package"]
    assert package["model_calls"] == 0 and package["stage"] == "summary"
    assert package["chars"] == preview["used"] == len(preview["text"])
    for ref, row in zip(package["references"], preview["selected"], strict=True):
        block = package["text"][ref["start"] : ref["end"]]
        assert row["body"] in block and row["source"] in block and row["id"] in ref["objects"]
    trimmed = screen_memory("验证实验", rows[:2], budget=preview["used"] - 1)
    assert reasons(trimmed) == {"b": "over_budget"} and trimmed["text"] == preview["text"].split("\n\n")[0]
    removed = screen_memory("验证实验", rows[:2], exclude_ids=["a"])
    assert reasons(removed) == {"a": "excluded"} and ids(removed["selected"]) == ["b"]
    assert build_stage_package("screening", rows[:2], budget=1)["text"] == ""


def test_stage_boundaries_are_not_bypassed_by_selection():
    rows = [card("p", "验证实验只供提案", stages=["proposal"])]
    assert screen_memory("验证实验", rows, stage="proposal")["text"]
    for stage in ("coding", "screening", "validation", "summary"):
        preview = screen_memory("验证实验", rows, stage=stage, include_ids=["p"])
        assert not preview["text"] and not preview["alternatives"]
        assert reasons(preview) == {"p": "condition_mismatch"}
        assert not build_stage_package(stage, rows)["text"]


def test_removing_the_only_literal_hit_never_backfills_with_a_hint():
    rows = [card("direct", "learning rate"), card("hint", "记录学习率")]
    preview = screen_memory("learning rate", rows, exclude_ids=["direct"])
    assert reasons(preview)["direct"] == "excluded"
    assert not preview["text"] and not preview["alternatives"]


def test_identical_results_for_distinct_candidates_are_independent_evidence():
    rows = [card(name, "切分 12，验证 MSE 0.02", title=name) for name in ["A01", "A02", "A03"]]
    preview = screen_memory("切分 12 上比较 A01 与 A02 的 MSE", rows)
    assert ids(preview["selected"]) == ["A01", "A02"]
    assert reasons(preview) == {"A03": "condition_mismatch"}


def test_superseded_rule_cannot_block_a_requested_revision():
    rows = [card("old", "误差须大于 0.3 dB", version=1), card("new", "误差须小于 0.3 dB", version=2)]
    preview = screen_memory("验证实验 v2", rows, include_ids=["old"])
    assert ids(preview["selected"]) == ["new"]
    assert reasons(preview)["old"] == "version_conflict"
    assert not screen_memory("验证实验", rows)["text"]


def test_metric_alias_is_reviewable_but_a_generic_word_is_not_enough():
    rows = [card("a", "均方误差为 0.03")]
    assert ids(find_alternatives("MSE", rows)) == ["a"]
    assert not find_alternatives("ocean current migration validation reports", rows)
