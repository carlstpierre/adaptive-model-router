#!/usr/bin/env python3
"""UserPromptSubmit hook — classify the turn, log telemetry, surface the call.

Wire this into Claude Code (or alongside gearbox) as a UserPromptSubmit hook.
Claude Code passes the hook a JSON object on stdin; this script:

  1. reads the prompt + cwd,
  2. loads the merged config (defaults < global < project),
  3. classifies the turn into a tier,
  4. appends one telemetry line (the format scripts/analyze-telemetry.py reads),
  5. in "warn" mode, prints a one-line recommendation that Claude Code injects
     into context; in "autoswitch" mode, emits the same plus a machine-readable
     hint for a routing layer (gearbox) to act on.

Honest scope note: a UserPromptSubmit hook cannot itself force the main model to
switch — that's why the project layers on gearbox's tiered subagents and why the
telemetry records *intended* tier. The billed tier is filled in later by a
completion hook so the analyzer can catch silent inheritance.

Register (in ~/.claude/settings.json):

  {
    "hooks": {
      "UserPromptSubmit": [
        { "hooks": [ { "type": "command",
            "command": "python3 /abs/path/adaptive-model-router/hooks/user-prompt-submit.py" } ] }
      ]
    }
  }
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone

# Make the sibling `router` package importable no matter the CWD Claude runs us in.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from router import classify, load_config  # noqa: E402


def _estimate_context_tokens(payload: dict) -> int:
    """Best-effort live context size from the transcript, ~4 chars/token.

    Returns 0 when the transcript isn't available — the classifier treats 0 as
    "unknown" and simply skips the long-context override.
    """
    path = payload.get("transcript_path")
    if not path or not os.path.exists(path):
        return 0
    try:
        size_bytes = os.path.getsize(path)
    except OSError:
        return 0
    return size_bytes // 4


def _append_telemetry(config: dict, record: dict) -> None:
    tel = config.get("telemetry", {})
    if not tel.get("enabled", True):
        return
    path = os.path.expanduser(tel.get("path", "~/.claude/router-telemetry.jsonl"))
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
    except OSError:
        pass  # never let telemetry failure break the turn


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        payload = {}

    prompt = payload.get("prompt", "")
    cwd = payload.get("cwd") or os.getcwd()

    config = load_config(project_dir=cwd)
    context_tokens = _estimate_context_tokens(payload)
    decision = classify(prompt, config, context_tokens=context_tokens)

    record = decision.to_telemetry(
        ts=datetime.now(timezone.utc).isoformat(),
        action=config.get("action", "warn"),
        session_id=payload.get("session_id"),
        prompt_preview=(prompt or "")[:80],
    )
    _append_telemetry(config, record)

    if decision.bypassed:
        return 0  # user pinned the model; stay silent.

    action = config.get("action", "warn")
    label = f"{decision.t_label}/{decision.tier}"
    line = f"[router] suggest {label} ({decision.model}) — {decision.reason}"

    if action == "autoswitch":
        # Emit a structured hint a routing layer (gearbox) can consume, plus a
        # human line. additionalContext is surfaced to the model as context.
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": line,
            },
            "router": {
                "intended_tier": decision.tier,
                "model": decision.model,
                "signals": decision.signals,
            },
        }))
    else:
        # warn mode: just nudge into context so you can build trust first.
        print(line)

    return 0


if __name__ == "__main__":
    sys.exit(main())
