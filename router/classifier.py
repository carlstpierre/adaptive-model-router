"""Turn classifier — the §4 rubric, made executable.

Given a prompt (and optional live context size), pick the cheapest sufficient
tier: T0/haiku for mechanical work, T1/sonnet for standard implementation,
T2/opus for deep reasoning. The classifier is *bidirectional* (it steps both
down and up), explains every decision via matched signals, and defaults to the
gray-zone tier (sonnet) when nothing decisive fires — cheaper than defaulting
up, per spec §4.

Design constraints:
  * standard library only — this runs inside a hook on every turn,
  * pure and deterministic — same prompt + config + context always yields the
    same Decision, so the benchmark in tests/ is meaningful,
  * transparent — `Decision.signals` lists exactly why a tier was chosen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# --- Signal vocabulary ------------------------------------------------------
# Phrases are matched as whole words/word-runs, case-insensitive. These encode
# the trigger columns of the §4 rubric. Keep them short and high-precision;
# precision beats recall here because a wrong step-down is costlier than a miss.
#
# These are *defaults*. They were tuned for coding-agent prompts; other domains
# (a personal assistant, a research agent) should extend or replace them via
# config — see resolve_signals() below and docs/integrations.md. That keeps the
# vocabulary out of code so you can tune routing without forking the classifier.

DEFAULT_SIGNALS: Dict[str, List[str]] = {
    "haiku": [
        "read the file", "read file", "show me", "cat ", "print the",
        "grep", "ripgrep", "search for", "find the file", "glob", "list files",
        "ls ", "rename", "move the file", "format", "reformat", "prettier",
        "git status", "git log", "git diff", "git add", "git stash",
        "typo", "fix the typo", "lowercase", "uppercase", "indent",
        "bump the version", "update the changelog entry", "add a comment",
        "convert to json", "convert to csv", "convert this", "convert it",
        "to json", "to csv", "to markdown", "summarize",
        "summarise", "tl;dr", "what does this say", "confirm", "yes do it",
        "go ahead", "do it", "looks good",
    ],
    "sonnet": [
        "write a", "write the", "implement", "add a function", "add a method",
        "create a component", "build a", "edit", "modify", "refactor this function",
        "fix the bug", "fix this", "debug", "why is this failing", "make this pass",
        "add a test", "write tests", "unit test", "code review", "review this",
        "proofread", "rename across", "add validation", "handle the error",
        "recommend", "which option", "compare these", "best way to",
        "wire up", "hook up", "add an endpoint", "add a route",
        # explanation / advice — reasoning, but standard-tier, not deep
        "explain", "help me", "how do", "how does", "how to",
        "why does", "why is", "name this", "name the", "what's the difference",
    ],
    "opus": [
        "architect", "architecture", "design the system", "system design",
        "trade-off", "tradeoff", "trade off", "across the codebase",
        "multi-file", "multiple files", "whole codebase", "entire codebase",
        "across modules", "across services", "data model", "schema design",
        "race condition", "deadlock", "memory leak", "subtle bug",
        "intermittent", "heisenbug", "root cause", "root-cause",
        "plan the migration", "migration plan", "rearchitect", "re-architect",
        "scalability", "consistency model", "distributed", "concurrency",
        "rewrite the", "redesign", "end to end", "end-to-end",
    ],
}

# Back-compat aliases for anything importing the old names directly.
HAIKU_SIGNALS = DEFAULT_SIGNALS["haiku"]
SONNET_SIGNALS = DEFAULT_SIGNALS["sonnet"]
OPUS_SIGNALS = DEFAULT_SIGNALS["opus"]

TIER_TO_T = {"haiku": "T0", "sonnet": "T1", "opus": "T2"}
TIER_ORDER = ["haiku", "sonnet", "opus"]


def resolve_signals(config: Dict[str, Any]) -> Dict[str, List[str]]:
    """Merge config-supplied signal words over the built-in defaults.

    Two optional config keys, each a ``{tier: [phrases]}`` map:
      * ``"signals"``       — *replaces* the default list for that tier outright.
      * ``"extra_signals"`` — *appends* to the (possibly replaced) list.

    So the common case — "keep the defaults, add my domain words" — is just
    ``extra_signals``; a full re-tune for a non-coding domain uses ``signals``.
    Phrases are lower-cased here so matching stays case-insensitive.
    """
    override = config.get("signals") or {}
    extra = config.get("extra_signals") or {}
    resolved: Dict[str, List[str]] = {}
    for tier in TIER_ORDER:
        base = list(override.get(tier, DEFAULT_SIGNALS[tier]))
        base.extend(extra.get(tier, []))
        resolved[tier] = [str(p).lower() for p in base]
    return resolved


@dataclass
class Decision:
    """The outcome of classifying one turn."""

    tier: Optional[str]  # "haiku" | "sonnet" | "opus" | None (bypass)
    model: Optional[str]  # resolved model id from config, or None on bypass
    reason: str
    signals: List[str] = field(default_factory=list)
    bypassed: bool = False
    word_count: int = 0
    context_tokens: int = 0

    @property
    def t_label(self) -> Optional[str]:
        return TIER_TO_T.get(self.tier) if self.tier else None

    def to_telemetry(self, **extra: Any) -> Dict[str, Any]:
        """Shape a telemetry record analyze-telemetry.py can read.

        ``billed_tier`` is intentionally absent at submit time — it isn't known
        until the turn completes. A completion/Stop hook fills it later; the
        analyzer flags any intended≠billed mismatch (the silent-inheritance bug).
        """
        record: Dict[str, Any] = {
            "intended_tier": self.tier,
            "model": self.model,
            "bypassed": self.bypassed,
            "tokens": self.context_tokens or None,
            "word_count": self.word_count,
            "reason": self.reason,
            "signals": self.signals,
        }
        record.update(extra)
        return record


def _count_words(text: str) -> int:
    return len(re.findall(r"\S+", text))


def _matched(text_lc: str, vocab: List[str]) -> List[str]:
    return [phrase.strip() for phrase in vocab if phrase in text_lc]


def classify(
    prompt: str,
    config: Dict[str, Any],
    context_tokens: int = 0,
) -> Decision:
    """Classify one turn into a tier given the effective ``config``.

    ``context_tokens`` is the live conversation size if known (0 if not);
    crossing ``long_context_tokens`` forces the high-capacity tier regardless of
    the prompt, per spec §3.
    """
    tiers = config.get("tiers", {})
    thresholds = config.get("thresholds", {})
    bidirectional = config.get("bidirectional", True)
    bypass_prefix = config.get("bypass_prefix", "~")

    raw = prompt or ""
    stripped = raw.lstrip()

    # 1) Explicit bypass — user already knows the model they want.
    if bypass_prefix and stripped.startswith(bypass_prefix):
        return Decision(
            tier=None, model=None, bypassed=True,
            reason=f"bypass: prompt starts with '{bypass_prefix}'",
            word_count=_count_words(stripped[len(bypass_prefix):]),
            context_tokens=context_tokens,
        )

    word_count = _count_words(stripped)
    text_lc = stripped.lower()

    signals = resolve_signals(config)
    haiku_hits = _matched(text_lc, signals["haiku"])
    sonnet_hits = _matched(text_lc, signals["sonnet"])
    opus_hits = _matched(text_lc, signals["opus"])

    long_ctx = int(thresholds.get("long_context_tokens", 60000))
    haiku_max = int(thresholds.get("haiku_max_word_count", 60))
    opus_min = int(thresholds.get("opus_word_count", 200))

    def decide(tier: str, reason: str, signals: List[str]) -> Decision:
        return Decision(
            tier=tier, model=tiers.get(tier), reason=reason,
            signals=signals, word_count=word_count, context_tokens=context_tokens,
        )

    # 2) Long-context override — capacity, not prompt phrasing, decides.
    if context_tokens and context_tokens >= long_ctx:
        return decide(
            "opus",
            f"long-context override: {context_tokens} >= {long_ctx} tokens",
            [f"context>={long_ctx}"],
        )

    # 3) Deep-reasoning signals win outright (step UP, bidirectional).
    #    A long prompt is itself a weak opus signal.
    long_prompt = word_count >= opus_min
    if opus_hits or long_prompt:
        sigs = list(opus_hits)
        if long_prompt:
            sigs.append(f"word_count>={opus_min}")
        # A lone "long but plainly mechanical" turn shouldn't jump to opus.
        if not opus_hits and long_prompt and haiku_hits and not sonnet_hits:
            return decide(
                "sonnet",
                f"long ({word_count}w) but mechanical signals only — gray-zone to sonnet",
                list(haiku_hits) + [f"word_count>={opus_min}"],
            )
        return decide("opus", "deep-reasoning signals present", sigs)

    # 4) Mechanical + short → step DOWN to haiku, but only when nothing
    #    standard-work-ish is also present (don't step down a debug request
    #    just because it's short).
    short = word_count <= haiku_max
    if haiku_hits and short and not sonnet_hits:
        return decide(
            "haiku",
            f"mechanical signals and short prompt ({word_count}w <= {haiku_max})",
            list(haiku_hits) + [f"word_count<={haiku_max}"],
        )

    # 5) Standard-work signals → sonnet.
    if sonnet_hits:
        return decide("sonnet", "standard-work signals present", list(sonnet_hits))

    # 6) Tiny no-signal turn (e.g. "ok", "thanks", "what time is it") → haiku.
    #    Kept deliberately tight (<= 4 words): anything longer with no signal is
    #    more likely a real question, so it falls through to the sonnet default.
    if not haiku_hits and not sonnet_hits and word_count <= 4:
        return decide(
            "haiku",
            f"trivial/short turn ({word_count}w), no work signals",
            ["word_count<=4"],
        )

    # 7) Gray zone → sonnet (run T1 first, escalate via verifier if it fails).
    note = "" if bidirectional else " (bidirectional disabled)"
    return decide("sonnet", f"gray-zone default → sonnet{note}", [])
