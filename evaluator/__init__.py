"""Shared, task-independent evaluation runtime for ResearchFlow-Eval."""

from .aggregation import aggregate_stage, aggregate_workflow
from .runner import EvaluationRunner

__all__ = ["EvaluationRunner", "aggregate_stage", "aggregate_workflow"]
