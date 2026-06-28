"""Config loading for the Adaptive Model Router.

Project config (``.claude/model-router.json``) overrides global config
(``~/.claude/model-router.json``), which overrides the built-in defaults below.
Mirrors the example in docs/routing-design-spec.md §5 so the shipped
config/model-router.json drops in unchanged.
"""

from __future__ import annotations

import json
import os
from copy import deepcopy
from typing import Any, Dict, Optional

DEFAULT_CONFIG: Dict[str, Any] = {
    "action": "warn",  # "warn" (default) | "autoswitch"
    "tiers": {
        "haiku": "claude-haiku-4-5",
        "sonnet": "claude-sonnet-4-6",
        "opus": "claude-opus-4-8",
    },
    "thresholds": {
        "haiku_max_word_count": 60,
        "opus_word_count": 200,
        "long_context_tokens": 60000,
        "escalate_after_failures": 2,
    },
    "verifier": {"enabled": True, "model": "claude-haiku-4-5"},
    "bidirectional": True,
    "bypass_prefix": "~",
    "telemetry": {"enabled": True, "path": "~/.claude/router-telemetry.jsonl"},
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge ``override`` onto a copy of ``base``."""
    out = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = deepcopy(value)
    return out


def _read_json(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(os.path.expanduser(path), "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def load_config(
    project_dir: Optional[str] = None,
    global_path: str = "~/.claude/model-router.json",
) -> Dict[str, Any]:
    """Return the effective config: defaults < global < project.

    ``project_dir`` is searched for ``.claude/model-router.json``; pass the
    Claude Code ``cwd`` here. Either layer may be absent.
    """
    config = deepcopy(DEFAULT_CONFIG)

    global_cfg = _read_json(global_path)
    if global_cfg:
        config = _deep_merge(config, global_cfg)

    if project_dir:
        project_cfg = _read_json(os.path.join(project_dir, ".claude", "model-router.json"))
        if project_cfg:
            config = _deep_merge(config, project_cfg)

    return config
