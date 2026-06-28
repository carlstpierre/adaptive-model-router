"""Adaptive Model Router — reference classifier and telemetry contract.

This package is the runnable core the design spec (docs/routing-design-spec.md)
describes: a turn classifier implementing the §4 rubric, plus a telemetry line
format that scripts/analyze-telemetry.py reads back. gearbox remains the runtime
base; this is the tuned policy made testable.
"""

from .classifier import Decision, classify
from .config import DEFAULT_CONFIG, load_config

__all__ = ["Decision", "classify", "DEFAULT_CONFIG", "load_config"]
