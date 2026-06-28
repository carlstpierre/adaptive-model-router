#!/usr/bin/env python3
"""benchmark-classifier.py — score the classifier against a labeled task set.

Satisfies the scorecard item "routing accuracy measured on a real-task
benchmark (not vibes)" (docs/routing-design-spec.md §8). Reads a JSONL file of
{"prompt": ..., "expected": "haiku|sonnet|opus"} rows, runs the classifier with
the default config, and prints overall accuracy plus a confusion matrix so you
can see *which way* it errs (a step-up miss is cheaper than a step-down miss).

Usage:
    python3 scripts/benchmark-classifier.py [tests/benchmark.jsonl]
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from router import DEFAULT_CONFIG, classify  # noqa: E402

TIERS = ["haiku", "sonnet", "opus"]


def main(path: str) -> int:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
    except FileNotFoundError:
        print(f"No benchmark file at: {path}")
        return 1

    correct = 0
    # confusion[expected][predicted]
    confusion = {a: {b: 0 for b in TIERS} for a in TIERS}
    misses = []

    for row in rows:
        expected = row["expected"]
        decision = classify(row["prompt"], DEFAULT_CONFIG)
        predicted = decision.tier or "haiku"
        confusion[expected][predicted] += 1
        if predicted == expected:
            correct += 1
        else:
            misses.append((row["prompt"], expected, predicted, decision.reason))

    total = len(rows)
    acc = 100 * correct / total if total else 0.0

    print(f"\nClassifier benchmark — {correct}/{total} correct ({acc:.1f}%)")
    print("=" * 52)

    print("\nConfusion matrix (rows = expected, cols = predicted):")
    print(f"  {'':<8}" + "".join(f"{t:>9}" for t in TIERS))
    for exp in TIERS:
        cells = "".join(f"{confusion[exp][pred]:>9}" for pred in TIERS)
        print(f"  {exp:<8}{cells}")

    if misses:
        print(f"\n{len(misses)} miss(es):")
        for prompt, exp, pred, reason in misses:
            arrow = "step-DOWN risk" if TIERS.index(pred) < TIERS.index(exp) else "over-spend"
            print(f"  [{arrow}] expected {exp}, got {pred}")
            print(f"      \"{prompt[:64]}\"")
            print(f"      reason: {reason}")
    else:
        print("\nNo misses.")
    print()

    # Non-zero exit if accuracy regresses below the bar, so CI can gate on it.
    bar = 85.0
    if acc < bar:
        print(f"Accuracy {acc:.1f}% is below the {bar:.0f}% bar.")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    target = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "benchmark.jsonl"
    )
    sys.exit(main(target))
