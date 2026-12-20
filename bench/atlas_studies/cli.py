"""Run from the repository root with python -m bench.atlas_studies.cli --help."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import (
    audit,
    benchmark,
    benchmark_replacement,
    run_csv,
    run_lineage,
    run_promotion,
    run_synthetic,
    run_transfer,
    summarize,
)
from .common import TASKS

DEFAULT_OUT = Path("runs/atlas_studies")


def _parser() -> argparse.ArgumentParser:
    output = argparse.ArgumentParser(add_help=False)
    output.add_argument(
        "--out", type=Path, default=argparse.SUPPRESS, help="报告目录，默认 runs/atlas_studies/，文件名为子命令名.json"
    )
    parser = argparse.ArgumentParser(description="Atlas 离线配对实验与历史指标审计", parents=[output])
    commands = parser.add_subparsers(dest="study", required=True)

    def command(name: str, help_text: str, *, seeded: bool = False):
        sub = commands.add_parser(name, parents=[output], help=help_text, description=help_text)
        if seeded:
            sub.add_argument("--seeds", type=int, nargs="+", default=argparse.SUPPRESS, help="空格分隔的不同整数种子")
        return sub

    synthetic = command("synthetic", "合成任务的残差诊断与随机对照", seeded=True)
    synthetic.add_argument("--task", choices=sorted(TASKS), default="curve")
    synthetic.add_argument("--challenge", choices=("standard", "shift"), default="standard")
    tabular = command("csv", "自有 UTF-8 数值 CSV 回归，至少 120 条不同观测", seeded=True)
    tabular.add_argument("--input", type=Path, required=True)
    tabular.add_argument("--target", required=True)
    for sub in (synthetic, tabular):
        sub.add_argument("--budget", type=int, default=2, help="每组新增特征拟合次数，1 至 8")
        sub.set_defaults(seeds=[1])

    lineage = command("lineage", "手写数字文献规则与多代搜索")
    lineage.add_argument("--strategy", choices=("standard", "replace"), default="standard")
    lineage.add_argument("--seed", type=int, default=313)
    lineage.add_argument("--generations", type=int, choices=(3, 4, 5), default=3)
    command("search", "同预算随机父代、首代即停和固定核对照", seeded=True)
    command("replace", "首代开放纯高斯核替换与保留线性核对照", seeded=True)
    transfer = command("transfer", "同分布和曲率漂移下的配对迁移", seeded=True)
    transfer.add_argument("--prior", nargs=2, default=argparse.SUPPRESS, help="历史候选特征对，默认 x² x³")

    promotion = command("promotion", "实测固定候选网格，离线校准早筛预算", seeded=True)
    promotion.add_argument("--datasets", choices=("digits", "wine", "iris"), nargs="+", default=argparse.SUPPRESS)
    promotion.add_argument("--checkpoints", type=int, nargs="+", default=argparse.SUPPRESS)
    replay = command("replay", "用已有 promotion.json 回放早筛策略")
    replay.add_argument("--input", type=Path, required=True)
    replay.add_argument("--dataset", required=True)
    replay.add_argument("--step", type=int, required=True)
    replay.add_argument("--k", type=int, required=True, help="保留的候选数")
    pimc = command("pimc-audit", "核对 PIMC 基线 CSV 与候选工作簿 Summary 或 CSV")
    pimc.add_argument("--baseline-csv", type=Path, required=True)
    pimc.add_argument("--workbook", type=Path, required=True)
    pimc.add_argument("--details-root", type=Path, help="归档明细目录，默认使用工作簿所在目录")
    return parser


def _run(study: str, kwargs: dict) -> dict:
    if study == "csv":
        return run_csv(kwargs.pop("input").read_bytes(), **kwargs)
    if study == "replay":
        report = json.loads(kwargs.pop("input").read_text(encoding="utf-8"))
        return summarize(report, **kwargs)
    functions = {
        "synthetic": run_synthetic,
        "lineage": run_lineage,
        "search": benchmark,
        "replace": benchmark_replacement,
        "transfer": run_transfer,
        "promotion": run_promotion,
        "pimc-audit": audit,
    }
    return functions[study](**kwargs)


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    options = vars(parser.parse_args(argv))
    study = options.pop("study")
    path = options.pop("out", DEFAULT_OUT) / f"{study}.json"
    try:
        if any(path.resolve() == value.resolve() for value in options.values() if isinstance(value, Path)):
            raise ValueError("报告路径与输入路径重合")
        report = _run(study, options)
        payload = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
