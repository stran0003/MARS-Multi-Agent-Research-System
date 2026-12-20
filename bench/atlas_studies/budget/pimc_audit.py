"""Read-only PIMC audit. No code or waveforms from the measured system are loaded."""

from __future__ import annotations

import csv
import hashlib
import re
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import openpyxl
import yaml
from openpyxl.utils.exceptions import InvalidFileException

LIMIT = Decimal("0.3")
DATASET = re.compile(r"PIM_TDD32_FDD32_(\d{6})_32L_(160|200)M_(\d+)AIR20dB_round0")

PARSE_ERRORS = (
    OSError,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
    StopIteration,
    csv.Error,
    yaml.YAMLError,
    BadZipFile,
    InvalidFileException,
    ParseError,
)


def _number(value):
    """Require a finite dB value, preserving decimal strings at the gate."""
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and -1000 < number < 1000 else None


def assess(baseline, candidate, baseline_updates, candidate_updates) -> dict:
    """Judge one matched RX band, using candidate RES mean minus reference."""
    before, after = _number(baseline), _number(candidate)
    if before is None or after is None:
        return {"status": "unknown", "delta": None, "reason": "缺少有效的重点窗 RES mean"}
    if (
        type(baseline_updates) is not int
        or type(candidate_updates) is not int
        or baseline_updates < 1
        or baseline_updates != candidate_updates
    ):
        return {"status": "unknown", "delta": None, "reason": "训练更新次数缺失或不一致"}
    delta = after - before
    return {"status": "pass" if delta < LIMIT else "fail", "delta": float(delta), "reason": ""}


def _value(x):
    value = _number(x)
    return None if value is None else float(value)


def _integer(value):
    if type(value) is int:
        return value
    if isinstance(value, str) and len(value) <= 20 and value.isascii() and value.isdigit():
        return int(value)
    return None


def _matches(a, b, tolerance):
    a, b = _number(a), _number(b)
    return a is not None and b is not None and abs(a - b) <= Decimal(tolerance)


def _table(rows):
    header = next(rows)
    if not header or len(set(header)) != len(header):
        raise ValueError("无效或重复的表头")
    return [
        dict(zip(header, row, strict=True), line=i)
        for i, row in enumerate(rows, start=2)
        if any(x is not None and x != "" for x in row)
    ]


def _csv(payload):
    return _table(csv.reader(StringIO(payload.decode("utf-8-sig")), strict=True))


def _summary(payload):
    book = openpyxl.load_workbook(BytesIO(payload), read_only=True, data_only=True)
    try:
        return _table(iter(book["Summary"].values))
    finally:
        book.close()


def _protocol_error(data, cfg):
    # Protocol of the historical three-term release, used only for its wide archive format.
    shared = {
        "exp_name": data["exp_name"],
        "model": "spot",
        "spot_terms": 3,
        "auto_pp": True,
        "data_name": data["data_name"],
    }
    expected = dict(
        **shared,
        rx_keys=["rxa", "rxb"],
        nrx=32,
        fs_mhz=245.76,
        focus_width_mhz=5,
        train_span=[20480, 184320],
        val_span=[184320, 225280],
        eval_trim=256,
        seed=20260903,
        optimizer="adam",
        weight_decay=0,
        psd={"segment": 1024, "overlap": 256, "nfft": 2048, "beta": 10},
    )
    for record, spec in ((data, shared), (cfg, expected)):
        for key, required in spec.items():
            if record.get(key) != required:
                return f"发布包口径不一致 · {key}"
    for key in ("batch_size", "batch_shift", "max_batches", "epochs"):
        if type(cfg.get(key)) is not int or not 1 <= cfg[key] <= 200000:
            return f"批次配置无效 · {key}"
    pp = cfg["final_pp_spec"]
    if data.get("n_pp") != len(pp) or data.get("pp_list") != "; ".join(f"{p['target']}:{p['expression']}" for p in pp):
        return "工作簿与配置中的最终配方不一致"
    return ""


def _updates(cfg):
    """Reconstruct the train loop count from the archived release's main.py."""
    start, end = cfg["train_span"]
    size, shift, limit = cfg["batch_size"], cfg["batch_shift"], cfg["max_batches"]
    return sum(min(limit, max(0, (end - start - (shift * ep) % size) // size)) for ep in range(1, cfg["epochs"] + 1))


def _archive_case(data):
    match = DATASET.fullmatch(str(data["data_name"]))
    if not match:
        raise ValueError("无效场景名")
    date, width, air = match.groups()
    return f"tf3_{width}_{date}_{air}air"


def _details(data, root, read):
    """Validate one archived run and normalize the detailed CSV to baseline column names."""
    folder = data["run_dir"]
    timestamp = str(data["timestamp"])
    if not re.fullmatch(r"[0-9]{8}_[0-9]{6}", timestamp) or folder != f"{timestamp}_{data['data_name']}_spot3_autoPP":
        raise ValueError("实验目录与场景不符")

    def load(name):
        path = (root / folder / name).resolve()
        if not path.is_relative_to(root):
            raise ValueError("审计文件越界")
        return read(path, f"{folder}/{name}")

    config = yaml.safe_load(load("config_used.yaml"))
    if problem := _protocol_error(data, config):
        raise ValueError(problem)
    updates = _updates(config)
    results = []
    for item in _csv(load("metrics_detail.csv")):
        rx, window = item["rx"], item["region"]
        if rx not in config["rx_keys"] or window not in ("focus", "full_band"):
            continue
        if window == "focus":
            # Detailed CSV and workbook are rounded to 0.001 and 0.01 dB, respectively.
            rank = _integer(item.get("rank"))
            matched = (
                rank is not None
                and rank == data.get(f"{rx}_rank")
                and all(
                    _matches(item.get(key), data.get(f"{rx}_{key.lower()}"), "0.0055")
                    for key in ("PIM_mean", "PIM_max", "RES_mean", "RES_max")
                )
            )
        else:
            matched = _matches(item.get("RES_mean"), data.get(f"{rx}_full_res"), "0.0055")
        results.append(
            {
                "rx": rx,
                "window": window,
                "rank": item.get("rank"),
                "updates": updates,
                "RES mean": item.get("RES_mean"),
                "PIM mean": item.get("PIM_mean"),
                "PIM max": item.get("PIM_max"),
                "line": data["line"],
                "detail_line": item["line"],
                "folder": folder,
                "pp_count": data["n_pp"],
                "verified": matched,
            }
        )
    return results


def _archive(rows, root, read, errors):
    cases = {}
    for row in rows:
        try:
            case = _archive_case(row)
            if case in cases:
                cases[case] = []
                raise ValueError("重复场景")
            cases[case] = []
            cases[case] = _details(row, root, read)
        except PARSE_ERRORS as exc:
            reason = str(exc) if type(exc) is ValueError else type(exc).__name__
            errors.append(f"Summary 第 {row['line']} 行 · 配置或明细无效 · {reason}")
    return [dict(item, case=case) for case, details in cases.items() for item in details], cases.keys()


def _index(rows, errors):
    bands = {}
    for row in rows:
        case, rx, window = row.get("case"), row.get("rx"), row.get("window")
        if not all(isinstance(v, str) and v.strip() for v in (case, rx, window)):
            errors.append(f"第 {row['line']} 行 · 场景、频段或窗口缺失")
            continue
        band = bands.setdefault((case, rx), {})
        if window in band:
            errors.append(f"{case} {rx} {window} · 记录重复")
            band[window] = {}
        else:
            band[window] = row
    return bands


def _same_window(reference, candidate):
    return all(
        _matches(reference.get(key), candidate.get(key), "0.0005")
        for key in ("PIM mean", "PIM max")
        if key in reference or key in candidate
    )


def _review(case, rx, reference, candidate):
    base, trial = reference.get("focus", {}), candidate.get("focus", {})
    full_base, full_trial = reference.get("full_band", {}), candidate.get("full_band", {})
    row = {
        "case": case,
        "rx": rx,
        "status": "unknown",
        "delta": None,
        "baseline": _value(base.get("RES mean")),
        "candidate": _value(trial.get("RES mean")),
        "baseline_updates": _integer(base.get("updates")),
        "candidate_updates": _integer(trial.get("updates")),
        "baseline_rank": _integer(base.get("focus_window_rx_rank")),
        "rank": _integer(trial.get("rank")),
        "full_baseline": _value(full_base.get("RES mean")),
        "full_candidate": _value(full_trial.get("RES mean")),
        "full_delta": None,
        "source": {
            "baseline_row": base.get("line"),
            "baseline_full_row": full_base.get("line"),
            "workbook_row": trial.get("line"),
        },
    }
    if "folder" in trial:
        row.update(pp_count=trial["pp_count"])
        row["source"].update(
            detail_row=trial["detail_line"],
            full_detail_row=full_trial.get("detail_line"),
            detail=f"{trial['folder']}/metrics_detail.csv",
            config=f"{trial['folder']}/config_used.yaml",
        )
    if not base or not trial:
        row.update(reason="缺少基线或候选重点窗结果")
    elif not trial.get("verified", True):
        row.update(reason="工作簿与重点窗明细不一致")
    elif not _same_window(base, trial):
        row.update(reason="对消前 PIM 与基线不一致，无法确认同一数据及窗口")
    else:
        row.update(
            assess(base.get("RES mean"), trial.get("RES mean"), row["baseline_updates"], row["candidate_updates"])
        )
    if (
        row["status"] != "unknown"
        and full_trial.get("verified", True)
        and _same_window(full_base, full_trial)
        and _integer(full_base.get("updates", row["baseline_updates"])) == row["baseline_updates"]
        and _integer(full_trial.get("updates", row["candidate_updates"])) == row["candidate_updates"]
        and None not in (row["full_baseline"], row["full_candidate"])
    ):
        row["full_delta"] = float(_number(full_trial["RES mean"]) - _number(full_base["RES mean"]))
    return row


def audit(baseline_csv: Path, workbook: Path, *, details_root: Path | None = None) -> dict:
    """Compare CSV with a Summary worksheet or CSV of matching receiver measurements.

    Both tables use case, rx, window (focus or full_band), RES mean and updates.
    Optional PIM mean/max must agree if present. For archived wide Summary sheets
    with run_dir, verify config_used.yaml and metrics_detail.csv under details_root
    (defaults to the workbook's parent) and reconstruct the actual update budget.
    """
    sources, errors, warnings = [], [], []
    baseline_csv, workbook = Path(baseline_csv), Path(workbook)

    def read(path, label):
        payload = path.read_bytes()
        sources.append({"path": label, "sha256": hashlib.sha256(payload).hexdigest()})
        return payload

    references, candidates, expected = {}, {}, set()
    try:
        references = _index(_csv(read(baseline_csv, baseline_csv.name)), errors)
    except PARSE_ERRORS as exc:
        errors.append(f"无法解析基线 · {type(exc).__name__}")
    try:
        payload = read(workbook, workbook.name)
        records = _csv(payload) if workbook.suffix.lower() == ".csv" else _summary(payload)
        if records and "run_dir" in records[0]:
            root = Path(details_root if details_root is not None else workbook.parent).resolve()
            records, cases = _archive(records, root, read, errors)
            expected = {(case, rx) for case in cases for rx in ("rxa", "rxb")}
        else:
            # Only the detail verifier may supply archive evidence.
            for record in records:
                record.pop("folder", None)
                record.pop("verified", None)
        candidates = _index(records, errors)
    except PARSE_ERRORS as exc:
        errors.append(f"无法解析候选结果 · {type(exc).__name__}")
    rows = []
    for key in sorted(expected | references.keys() | candidates.keys()):
        case, rx = key
        row = _review(case, rx, references.get(key, {}), candidates.get(key, {}))
        rows.append(row)
        if row["status"] == "unknown" and (key in expected or key in candidates or not references[key].get("focus")):
            errors.append(f"{case} {rx} · {row['reason']}")
        if row["full_delta"] is not None and row["full_delta"] >= float(LIMIT):
            warnings.append(f"{case} {rx} · 全带 RES 退化 {row['full_delta']:.3f} dB，重点窗结论不能外推")
        if row["status"] != "unknown" and row["full_delta"] is None:
            warnings.append(f"{case} {rx} · 全带明细缺失或口径不一致")
    if any(r["rank"] is not None and r["rank"] != r["baseline_rank"] for r in rows):
        warnings.append("基线表的接收秩与候选验证秩不同，两者分列，不能用于推断秩的变化。")
    counts = {k: sum(row["status"] == k for row in rows) for k in ("pass", "fail", "unknown")}
    summary = dict(
        total=len(rows),
        scenes=len({r["case"] for r in rows}),
        **counts,
        comparable=counts["pass"] + counts["fail"],
        threshold_db=float(LIMIT),
        worst_delta=max((r["delta"] for r in rows if r["delta"] is not None), default=None),
        status="fail" if counts["fail"] else "unknown" if counts["unknown"] or errors or not rows else "pass",
    )
    return {"rows": rows, "summary": summary, "sources": sources, "errors": errors, "warnings": warnings}
