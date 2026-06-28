#!/usr/bin/env python3
"""Generic route CLI — classify a prompt from the command line.

The portable way to *use* this router from anything that isn't Claude Code: any
agent or script that can pick a model per task can shell out here and read back
the tier (and the configured model id for that tier).

Examples:
    python3 -m router "grep for TODO across the repo"
        haiku

    python3 -m router "design the architecture for a billing system" --model
        claude-opus-4-8

    python3 -m router "refactor this function" --json
        {"tier": "sonnet", "model": "claude-sonnet-4-6", "reason": "...", ...}

Exit code is 0 on a routed turn, 2 on a `~`-bypassed turn (so a caller can tell
"use my pinned model" apart from a real decision). Reads the same merged config
as the hook (defaults < global < project); pass --config to point elsewhere.
"""

from __future__ import annotations

import argparse
import json
import sys

from .classifier import classify
from .config import DEFAULT_CONFIG, load_config


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m router",
        description="Classify a prompt into a model tier (haiku/sonnet/opus).",
    )
    parser.add_argument("prompt", help="the turn/task text to classify")
    parser.add_argument("--model", action="store_true",
                        help="print the configured model id instead of the tier name")
    parser.add_argument("--json", action="store_true",
                        help="print the full decision as JSON")
    parser.add_argument("--context-tokens", type=int, default=0,
                        help="live context size, to trigger the long-context override")
    parser.add_argument("--project-dir", default=None,
                        help="project dir to look for .claude/model-router.json")
    parser.add_argument("--no-config", action="store_true",
                        help="ignore config files; use built-in defaults only")
    args = parser.parse_args(argv)

    config = DEFAULT_CONFIG if args.no_config else load_config(project_dir=args.project_dir)
    decision = classify(args.prompt, config, context_tokens=args.context_tokens)

    if args.json:
        print(json.dumps(decision.to_telemetry()))
    elif args.model:
        # On bypass there's no model; print nothing and let the exit code signal it.
        print(decision.model or "")
    else:
        print(decision.tier or "bypass")

    return 2 if decision.bypassed else 0


if __name__ == "__main__":
    sys.exit(main())
