#!/usr/bin/env python3
"""Hermes adapter — route a turn to a Nous Research Hermes 4 size.

Hermes 4 ships as a size family (14B / 70B / 405B), which is the same
cheap→mid→expensive spectrum as Haiku/Sonnet/Opus — so the router's tiers map
straight onto it. `hermes-agent` already lets you switch the active model
(`hermes model <name>` / `/model <name>`) but only *manually*; this adapter
supplies the missing automatic decision. Wire it in by shelling out per turn:

    hermes model "$(python3 -m router.adapters.hermes "$PROMPT")"

Why this saves you money/compute: on a metered API (Nous Portal, OpenRouter) the
405B costs many× more per token than the 14B, so sending mechanical turns to the
small model is a direct bill cut; self-hosted, it's a GPU-time/latency cut.
Audit it the same way as the Anthropic path — log intended vs. actually-served
model and run scripts/analyze-telemetry.py.

Override the size map per project via config:

    { "adapters": { "hermes": { "tiers": {
        "haiku":  "Hermes-4-14B",
        "sonnet": "Hermes-4-70B",
        "opus":   "Hermes-4-405B"
    } } } }
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict, Optional

# Default tier → Hermes 4 model. Names follow the Hugging Face / Nous Portal
# identifiers; swap for your provider's exact ids via config if they differ.
DEFAULT_HERMES_TIERS: Dict[str, str] = {
    "haiku": "Hermes-4-14B",   # T0 — mechanical / narrow
    "sonnet": "Hermes-4-70B",  # T1 — standard work
    "opus": "Hermes-4-405B",   # T2 — deep reasoning / long context
}


def hermes_model_for_tier(tier: Optional[str], config: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Map an abstract tier to a Hermes model id (None on bypass)."""
    if not tier:
        return None
    table = dict(DEFAULT_HERMES_TIERS)
    if config:
        override = (config.get("adapters", {}).get("hermes", {}) or {}).get("tiers", {})
        table.update(override)
    return table.get(tier)


def route(prompt: str, config: Optional[Dict[str, Any]] = None, context_tokens: int = 0):
    """Classify ``prompt`` and resolve it to a Hermes model. Returns the Decision
    with its ``.model`` field set to the Hermes id (instead of the Anthropic one).
    """
    # Imported lazily so `from router.adapters import hermes` stays cheap.
    from router import classify, load_config

    cfg = config if config is not None else load_config()
    decision = classify(prompt, cfg, context_tokens=context_tokens)
    decision.model = hermes_model_for_tier(decision.tier, cfg)
    return decision


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m router.adapters.hermes",
        description="Route a prompt to a Nous Hermes 4 model size.",
    )
    parser.add_argument("prompt", help="the turn/task text to route")
    parser.add_argument("--tier", action="store_true", help="print the tier instead of the model id")
    parser.add_argument("--json", action="store_true", help="print the full decision as JSON")
    parser.add_argument("--context-tokens", type=int, default=0)
    parser.add_argument("--project-dir", default=None)
    args = parser.parse_args(argv)

    from router import load_config
    cfg = load_config(project_dir=args.project_dir)
    decision = route(args.prompt, cfg, context_tokens=args.context_tokens)

    if args.json:
        print(json.dumps(decision.to_telemetry()))
    elif args.tier:
        print(decision.tier or "bypass")
    else:
        # Default: emit just the model id, ready to feed `hermes model`.
        print(decision.model or "")

    return 2 if decision.bypassed else 0


if __name__ == "__main__":
    sys.exit(main())
