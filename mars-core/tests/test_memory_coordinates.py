"""Regression cases for literal condition checks, before retrieval and ranking."""

import pytest
from mars.memory_conditions.coordinates import check_conditions, criterion_signature, extract_coordinates


def test_bilingual_coordinates_preserve_surface_forms():
    query = "Candidate B45 split 10, seed 3, 300 steps, top two, validation MSE"
    row = {"body": "候选 B45 在切分 10，种子 3，第 300 步保留两个模型。验证均方误差 0.041。"}
    requested = extract_coordinates(query)
    assert requested == {
        "candidate": {"B45"},
        "split": {"10"},
        "seed": {"3"},
        "step": {"300"},
        "keep": {"2"},
        "metric": {"MSE"},
    }
    reason, matches, gaps = check_conditions(query, row, requested=requested)
    assert not reason and not gaps
    assert set(matches) == {"B45", "切分 10", "种子 3", "第 300 步", "保留两", "均方误差"}


@pytest.mark.parametrize(
    ("query", "wrong", "wanted"),
    [
        ("candidate alpha", "候选 beta", "ALPHA"),
        ("split 12", "切分 123", "split 12"),
        ("validation MSE", "root mean squared error 0.041", "MSE"),
        ("RMSE", "MSE 0.01", "RMSE"),
        ("含噪", "clean", "noisy"),
        ("step 11 and step 21", "第 11 步，第 22 步", "step 21"),
        ("top 1", "保留两个配置", "top 1"),
        ("越小越好", "higher is better", "min"),
    ],
)
def test_explicit_mismatch_cannot_be_repaired_by_a_source_or_tag(query, wrong, wanted):
    row = {"body": wrong, "source": query, "tags": [query]}
    reason, _, gaps = check_conditions(query, row)
    assert reason == "condition_mismatch"
    assert gaps == [wanted]


def test_structured_candidate_id_and_seed_group():
    row = {"candidate_id": "alpha", "body": "种子 2、3、4 上的准确率均值为 0.89。"}
    assert not check_conditions("候选 alpha seeds 4,3,2 accuracy", row)[0]
    assert check_conditions("candidate beta accuracy", row)[0] == "condition_mismatch"
    assert check_conditions("candidate alpha seed 3", row)[0] == "insufficient_evidence"


def test_split_aliases_and_incidental_words():
    assert extract_coordinates("进一步筛选，请说明 split details") == {}
    query = "X1 split validation 12 steps"
    assert not check_conditions(query, {"body": "候选 X1 切分为验证集，训练 12 步。"})[0]
    assert check_conditions(query, {"body": "X1 切分为测试集，训练 12 步。"})[0] == "condition_mismatch"
    assert not extract_coordinates("x² + x³")


def test_metadata_revision_is_distinct_from_a_software_version():
    row = {"version": "v3", "body": "读取接口 API v16 提供 R² 结果。"}
    assert not check_conditions("第 3 版记录 API v16 R-squared", row)[0]
    reason, matches, missing = check_conditions("API v16 R² note version 2", row)
    assert (reason, missing) == ("version_conflict", ["v2"])
    assert "R²" in matches
    assert check_conditions("API v3", row)[0] == "version_conflict"


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("严格大于 0.3 dB", "严格小于 0.3 dB"),
        ("<0.3 dB", "≤0.3 dB"),
        ("不得超过 0.3 dB", "大于 0.3 dB"),
        ("greater than 0.3 dB", "less than 0.3 dB"),
        ("高于 0.3 dB", "高于 0.5 dB"),
        ("严格大于阈值", "strictly less than the threshold"),
        ("≤ 3 mW", "≤ 3 MW"),
        (">2.4e-3", ">2.4e+3"),
    ],
)
def test_opposite_or_distinct_criteria_share_only_a_review_group(left, right):
    a, b = (criterion_signature("验收误差" + criterion + "。") for criterion in (left, right))
    assert a[0] == b[0] and a[1] != b[1]
    assert check_conditions(left, {"body": right})[0] == "condition_mismatch"


def test_unit_and_scientific_notation_equivalence_preserves_direction():
    row = {"body": "误差不得高于 0.000214 dB。"}
    assert not check_conditions("at most 2.14 × 10⁻⁴ dB", row)[0]
    assert check_conditions("less than 2.14e-4 dB", row)[0] == "condition_mismatch"
    assert not check_conditions("MSE 低于 2.14e-4 能通过吗？", {"body": "MSE 要求小于 0.005"})[0]


def test_numeric_lookup_and_question_require_measured_values():
    row = {"title": "A10 第 5 步 seed 4", "body": "均方误差待核验。"}
    assert check_conditions("A10 的 MSE 为多少？", row)[0] == "insufficient_evidence"
    row["body"] = "Validation MSE was 0.000214."
    assert not check_conditions("反查 MSE 为 2.14 × 10⁻⁴", row)[0]
    assert check_conditions("反查 MSE 为 2.14e+4", row)[0] == "condition_mismatch"
