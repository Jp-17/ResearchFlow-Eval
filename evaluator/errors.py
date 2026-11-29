"""Evaluator failures must not become zero scientific scores for the research agent."""


class EvaluationError(RuntimeError):
    """Evaluator infrastructure or contract failure."""


class ContractError(EvaluationError):
    """Invalid task package, profile, or rubric contract."""


class JudgeError(EvaluationError):
    """Invalid judge call or structured response."""


class CheckerError(EvaluationError):
    """A required checker could not produce valid facts."""
