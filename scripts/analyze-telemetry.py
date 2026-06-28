#!/usr/bin/env python3
"""
analyze-telemetry.py — read a routing telemetry log and report where the money
went, plus flag "silent inheritance" (a turn that was supposed to run on a cheap
tier but actually billed as a more expensive one).

Usage:
    python3 analyze-telemetry.py ~/.claude/router-telemetry.jsonl

Expected log format: one JSON object per line. Field names are matched loosely
so this works across slightly different routers. Recognized fields per line:
    intended_tier / chosen_tier / tier   -> the tier the router meant to use
    billed_tier   / actual_tier          -> the tier actually billed (if logged)
    tokens        / total_tokens         -> token count for the turn (optional)
    verifier      / verifier_result      -> "pass" / "fail" (optional)
    escalations   / escalated            -> count or bool (optional)

Missing fields are tolerated. If a line can't be parsed it's counted as skipped.
"""

import json
import sys
from collections import Counter

# Relative cost weights (NOT real prices — edit to match current pricing).
# Used only to show where spend concentrates, in relative terms.
TIER_WEIGHTS = {"haiku": 1.0, "sonnet": 5.0, "opus": 25.0}

TIER_ALIASES = {
    "t0": "haiku", "haiku": "haiku",
    "t1": "sonnet", "sonnet": "sonnet",
    "t2": "opus", "opus": "opus",
}


def normalize_tier(value):
    if value is None:
        return None
    return TIER_ALIASES.get(str(value).strip().lower())


def first(d, *keys):
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return None


def main(path):
    intended = Counter()
    billed = Counter()
    weighted = Counter()
    verifier = Counter()
    mismatches = []
    total = 0
    skipped = 0
    escalated = 0

    try:
        with open(path, "r", encoding="utf-8") as fh:
            for lineno, raw in enumerate(fh, 1):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    row = json.loads(raw)
                except json.JSONDecodeError:
                    skipped += 1
                    continue

                total += 1
                want = normalize_tier(first(row, "intended_tier", "chosen_tier", "tier"))
                got = normalize_tier(first(row, "billed_tier", "actual_tier"))

                if want:
                    intended[want] += 1
                    tokens = first(row, "tokens", "total_tokens") or 1
                    cost_tier = got or want
                    weighted[cost_tier] += TIER_WEIGHTS.get(cost_tier, 0) * (tokens / 1000.0)

                if got:
                    billed[got] += 1

                if want and got and want != got:
                    mismatches.append((lineno, want, got))

                v = first(row, "verifier", "verifier_result")
                if v is not None:
                    verifier[str(v).strip().lower()] += 1

                esc = first(row, "escalations", "escalated")
                if esc:
                    escalated += 1 if isinstance(esc, bool) else int(esc) > 0
    except FileNotFoundError:
        print(f"No telemetry file at: {path}")
        print("Run a few Claude Code sessions with the router enabled first.")
        return 1

    if total == 0:
        print("Telemetry file is empty — nothing to analyze yet.")
        return 0

    print(f"\nRouting telemetry — {total} turns analyzed"
          + (f" ({skipped} unparseable lines skipped)" if skipped else ""))
    print("=" * 52)

    print("\nIntended tier (what the router chose):")
    for tier in ("haiku", "sonnet", "opus"):
        n = intended.get(tier, 0)
        pct = (100 * n / total) if total else 0
        bar = "#" * int(pct / 3)
        print(f"  {tier:<7} {n:>5}  {pct:5.1f}%  {bar}")

    if billed:
        print("\nBilled tier (what actually ran, when logged):")
        for tier in ("haiku", "sonnet", "opus"):
            n = billed.get(tier, 0)
            print(f"  {tier:<7} {n:>5}")

    if weighted:
        tot_w = sum(weighted.values()) or 1
        print("\nRelative spend by tier (weighted estimate, edit TIER_WEIGHTS):")
        for tier in ("haiku", "sonnet", "opus"):
            share = 100 * weighted.get(tier, 0) / tot_w
            print(f"  {tier:<7} {share:5.1f}%")

    if verifier:
        passed = verifier.get("pass", 0)
        failed = verifier.get("fail", 0)
        print(f"\nVerifier: {passed} pass / {failed} fail"
              f"   |   escalations on {escalated} turns")

    print("\n" + "=" * 52)
    if mismatches:
        print(f"⚠️  SILENT INHERITANCE on {len(mismatches)} turn(s): "
              f"intended a cheaper tier but billed a costlier one.")
        for lineno, want, got in mismatches[:10]:
            print(f"    line {lineno}: intended {want} -> billed {got}")
        if len(mismatches) > 10:
            print(f"    ... and {len(mismatches) - 10} more")
        print("    Your savings here are not real. Lean on main-model hook "
              "switching until subagent routing is confirmed working.")
    else:
        print("✅ No silent-inheritance mismatches detected"
              + ("." if billed else " (no billed-tier data logged to check)."))
    print()
    return 0


if __name__ == "__main__":
    # Force UTF-8 output so the ⚠️/✅ markers never crash a legacy (cp1252)
    # Windows console. Harmless no-op where stdout is already UTF-8.
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    target = sys.argv[1] if len(sys.argv) > 1 else "~/.claude/router-telemetry.jsonl"
    import os
    sys.exit(main(os.path.expanduser(target)))
