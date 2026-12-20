"""Small, offline promotion replays and synthetic PIMC evidence."""

import json

import pytest
import yaml
from openpyxl import Workbook

from bench.atlas_studies.budget import assess, audit, run_promotion, summarize


@pytest.fixture
def report():
    return {
        "checkpoints": [2, 10],
        "datasets": {"toy": {}},
        "seeds": [4],
        "candidates": [{"id": i} for i in range(3)],
        "runs": [
            {
                "dataset": "toy",
                "seed": 4,
                "traces": [
                    {"id": 2, "val": [5, 1], "test_loss": 0.01, "accuracy": 1},
                    {"id": 1, "val": [2, 1], "test_loss": 0.5, "accuracy": 0.8},
                    {"id": 0, "val": [2, 3], "test_loss": 0.6, "accuracy": 0.7},
                ],
            }
        ],
    }


def test_replay_breaks_both_ties_by_id_and_reuses_training(report):
    result = summarize(report, "toy", 2, 1)
    assert result["full_updates"] == 30
    assert result["updates"] == 3 * 2 + 8
    assert result["misses"] == 1
    assert result["loss_delta"] == pytest.approx(0.1)
    assert result["accuracy_delta"] == pytest.approx(-0.1)
    assert result["decisions"][0]["champion"] == 1
    assert result["decisions"][0]["selected"] == 0
    report["runs"][0]["traces"][1]["test_loss"] = 1000
    result = summarize(report, "toy", 2, 2)
    assert result["decisions"][0]["survivors"] == [0, 1]
    assert result["decisions"][0]["selected"] == 1
    assert result["misses"] == result["loss_delta"] == 0


@pytest.mark.parametrize(("step", "k"), [(2, True), (2, 4), (0, 1), (10, 1)])
def test_invalid_screening_policy(report, step, k):
    with pytest.raises(ValueError):
        summarize(report, "toy", step, k)


def test_replay_validates_grid_trajectory_and_seed_coverage(report):
    traces = report["runs"][0]["traces"]
    traces[0]["val"][0] = float("nan")
    with pytest.raises(ValueError, match="trajectory"):
        summarize(report, "toy", 2, 1)
    traces.pop(0)
    with pytest.raises(ValueError, match="grid"):
        summarize(report, "toy", 2, 1)
    report["runs"].clear()
    with pytest.raises(ValueError, match="seed"):
        summarize(report, "toy", 2, 1)


def test_trajectory_hash_and_summaries_are_reproducible():
    options = {"datasets": ["wine"], "checkpoints": [1, 3, 5]}
    first = run_promotion([8], **options)
    assert first["runs_sha256"] == run_promotion([8], **options)["runs_sha256"]
    assert len(first["summaries"]) == 24
    assert all(len(t["val"]) == 3 for t in first["runs"][0]["traces"])
    assert first["summaries"][-1]["saved_fraction"] == 0
    with pytest.raises(ValueError, match="seed"):
        run_promotion([8, 8], **options)
    with pytest.raises(ValueError, match="checkpoints"):
        run_promotion([8], datasets=["wine"], checkpoints=[5, 1])


@pytest.mark.parametrize(
    ("candidate", "updates", "status"),
    [
        ("1.49999999999", 1, "pass"),
        ("1.5", 1, "fail"),
        ("NaN", 1, "unknown"),
        ("1.2", True, "unknown"),
        ("1.2", 2, "unknown"),
    ],
)
def test_review_threshold_and_training_budget(candidate, updates, status):
    assert assess("1.2", candidate, 1, updates)["status"] == status


def test_unknowns_preserve_baseline_and_isolate_duplicate_evidence(tmp_path):
    baseline, candidate = tmp_path / "ref.csv", tmp_path / "test.csv"
    header = "case,rx,window,RES mean,updates\n"
    first, second = "x,a,focus,0.5,3\n", "x,b,focus,0.5,3\n"
    baseline.write_text(header + first + second)
    candidate.write_text(header + first + first + second)
    result = audit(baseline, candidate)
    assert result["errors"] and result["summary"]["status"] == "unknown"
    assert [row["status"] for row in result["rows"]] == ["unknown", "pass"]
    broken = tmp_path / "broken.xlsx"
    broken.write_bytes(b"invalid")
    result = audit(baseline, broken)
    assert result["errors"] and result["summary"]["unknown"] == 2


@pytest.fixture
def archive(tmp_path):
    baseline, workbook = tmp_path / "ref.csv", tmp_path / "test.xlsx"
    case = "tf3_160_000001_7air"
    baseline.write_text(
        "case,rx,window,RES mean,updates,PIM mean,PIM max,focus_window_rx_rank\n"
        + "".join(f"{case},{rx},{window},1,6,3,4,2\n" for rx in ("rxa", "rxb") for window in ("focus", "full_band"))
    )
    metadata = {
        "data_name": "PIM_TDD32_FDD32_000001_32L_160M_7AIR20dB_round0",
        "model": "spot",
        "spot_terms": 3,
        "auto_pp": True,
        "exp_name": "synthetic",
    }
    config = {
        **metadata,
        "rx_keys": ["rxa", "rxb"],
        "nrx": 32,
        "fs_mhz": 245.76,
        "focus_width_mhz": 5,
        "train_span": [20480, 184320],
        "val_span": [184320, 225280],
        "eval_trim": 256,
        "seed": 20260903,
        "optimizer": "adam",
        "weight_decay": 0,
        "psd": {"segment": 1024, "overlap": 256, "nfft": 2048, "beta": 10},
        "batch_size": 64,
        "batch_shift": 1,
        "max_batches": 3,
        "epochs": 2,
        "final_pp_spec": [{"target": "x", "expression": "y"}],
    }
    timestamp = "20000101_000000"
    folder = tmp_path / "details" / f"{timestamp}_{metadata['data_name']}_spot3_autoPP"
    folder.mkdir(parents=True)
    (folder / "config_used.yaml").write_text(yaml.safe_dump(config))
    (folder / "metrics_detail.csv").write_text(
        "rx,region,rank,PIM_mean,PIM_max,RES_mean,RES_max\n"
        + "".join(f"{rx},focus,2,3,4,1.124,2\n{rx},full_band,2,3,4,1.4,2\n" for rx in ("rxa", "rxb"))
    )
    record = {**metadata, "timestamp": timestamp, "run_dir": folder.name, "n_pp": 1, "pp_list": "x:y"}
    for rx in ("rxa", "rxb"):
        metrics = {"rank": 2, "pim_mean": 3, "pim_max": 4, "res_mean": 1.12, "res_max": 2, "full_res": 1.4}
        record.update({f"{rx}_{key}": value for key, value in metrics.items()})
    book = Workbook()
    sheet = book.active
    sheet.title = "Summary"
    sheet.append(list(record))
    sheet.append(list(record.values()))
    book.save(workbook)
    book.close()
    return baseline, workbook, folder


def test_archived_metrics_require_matched_configuration_and_detail_rows(archive):
    baseline, workbook, folder = archive
    result = audit(baseline, workbook, details_root=folder.parent)
    json.dumps(result, allow_nan=False)
    assert not result["errors"] and result["summary"]["pass"] == 2
    assert len(result["sources"]) == 4
    assert result["rows"][0]["candidate_updates"] == 6
    assert result["rows"][0]["delta"] == pytest.approx(0.124)
    assert result["rows"][0]["full_delta"] == pytest.approx(0.4)
    assert result["warnings"]

    details = folder / "metrics_detail.csv"
    details.write_text(details.read_text().replace("1.124", "1.105", 1))
    result = audit(baseline, workbook, details_root=folder.parent)
    assert [r["status"] for r in result["rows"]] == ["unknown", "pass"]

    config = folder / "config_used.yaml"
    config.write_text(config.read_text().replace("eval_trim: 256", "eval_trim: 0"))
    result = audit(baseline, workbook, details_root=folder.parent)
    assert result["errors"] and result["summary"]["unknown"] == 2
