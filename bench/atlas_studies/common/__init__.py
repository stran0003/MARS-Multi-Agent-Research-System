"""Shared contracts for residual-guided studies."""

from .protocol import (
    TASKS,
    Model,
    Samples,
    Task,
    compare,
    correlation,
    diagnostics,
    fit,
    rmse,
    run,
    search,
    split,
    validate_seeds,
)

__all__ = [
    "TASKS",
    "Model",
    "Samples",
    "Task",
    "compare",
    "correlation",
    "diagnostics",
    "fit",
    "rmse",
    "run",
    "search",
    "split",
    "validate_seeds",
]
