# Adaptive Model Router for Claude Code — Build Spec

A token- and speed-efficient auto-routing layer that picks the cheapest Claude
model that can do each task, escalates when it's wrong, and verifies output
before trusting it. Designed in the Printing Press spirit: token-efficient,
agent-native, measured, and built on what already exists instead of reinvented.

---

## 1. Goal

Stop paying Opus rates for work Haiku could do, **without** silently degrading
quality. The router must:

1. Classify each turn's difficulty and route to the cheapest sufficient tier.
2. Escalate automatically when the cheap tier fails.
3. **Verify** output against task intent before accepting it (the part naive
   routers skip — and the reason cheap routing usually backfires).
4. Log every decision so thresholds can be tuned and, eventually, a learned
   router trained.

---

## 2. Don't reinvent — what already exists

| Tool | Adds | Take from it |
|---|---|---|
| **gearbox** (Adityaraj0421) | Tiered subagents, escalation ladder, independent Haiku verifier, JSONL telemetry. 10/10 routing accuracy on first benchmark. | **Use as the base.** Keep verifier + escalation + telemetry as-is. |
| **model-matchmaker** (coyvalyss1) | Bidirectional classification (catches *overpowered* and *underpowered*), completion logging. | Bidirectional rule — don't only step down, also step up. |
| **claude-model-router-hook** (tzachbon) | Config-driven thresholds, keyword/pattern matching, warn↔autoswitch toggle, `~` bypass. | Config file + warn→autoswitch graduation + escape hatch. |
| **Claude Code Router / ccproxy** | Proxy-level routing, incl. `longContext` route (>~60k tokens) and multi-provider. | `longContext` rule; optional if you want non-Anthropic fallback. |

Official knobs (`/model`, `opusplan`, subagent `model:`, `CLAUDE_CODE_SUBAGENT_MODEL`)
are all partial: manual, wrong-granularity, or "decide-when" is missing.

> ⚠️ **Known bug to design around:** subagent model routing can be silently
> ignored — a subagent meant to run on Haiku may inherit the parent (Opus)
> model. Any tiered-subagent design must **verify from telemetry** that the
> cheap tier actually ran, or you'll think you saved money and didn't.

---

## 3. Recommended architecture

**Base:** fork `gearbox`. **Then add the four refinements below.**

```
SessionStart hook ──► inject routing policy + tier rules into context
                       (+ verify telemetry shows tiers actually firing)

UserPromptSubmit hook ──► classify turn
        │
        ├─ overpowered? (trivial on Opus)  → step DOWN one tier
        ├─ underpowered? (complex on Haiku)→ step UP one tier
        ├─ context > LONG_CONTEXT_TOKENS   → force high-capacity tier
        └─ "~" prefix                      → bypass, do nothing
                       │
                       ▼
        action = "warn" (default) | "autoswitch"

Task runs on chosen tier ──► independent Haiku VERIFIER checks
        diff/output against task intent
        │
        ├─ pass → accept, log decision (JSONL)
        └─ fail → escalation ladder: fail twice ⇒ +1 tier,
                  re-run with the failure report attached
```

### The four additions on top of gearbox

1. **Bidirectional classification** (from model-matchmaker): don't only catch
   "too expensive." Also catch "too weak" — a complex task on Haiku should be
   stepped *up* before it wastes a round-trip failing.
2. **Config-driven thresholds + warn→autoswitch** (from tzachbon): start in
   `warn` mode so you build trust in the classifier, flip to `autoswitch` once
   telemetry shows it's reliable. Thresholds live in a JSON file, not in code.
3. **`~` bypass** (from tzachbon): prefix any prompt with `~` to skip routing
   when you already know which model you need.
4. **Subagent-routing audit** (because of the bug above): on SessionStart, read
   recent telemetry and warn if subagents that were *supposed* to be on Haiku
   actually billed as Opus. Fall back to main-model hook switching if so.

---

## 4. Routing policy (the rubric)

| Tier | Model | Use for | Triggers |
|---|---|---|---|
| **T0** | Haiku | Mechanical, narrow decision space | file reads, grep/glob, renames, formatting, git status/log, simple edits, fixed-format conversion, summarization, "yes/do it" confirmations |
| **T1** | Sonnet | Standard work, established patterns | writing/editing code, debugging, code review, building components, running tests, proofreading, recommendations among options |
| **T2** | Opus | Deep reasoning, long-context consistency | architecture decisions, multi-file/multi-system analysis, subtle bug hunts, planning multi-file changes, gray-zone tasks the verifier kicked back twice |

**Gray-zone rule (staged escalation):** when classification is unclear, run T1
first, verify, and only escalate to T2 if the verifier fails. Cheaper than
defaulting up.

**Verifier rule:** the verifier runs on Haiku and is *independent* of the worker
tier. It checks the output against the stated intent, not just whether tests are
green — its whole purpose is to catch the "passes the check, violates the intent"
failure mode (e.g. a stateful counter that makes a contradictory test pass).

---

## 5. Config (`~/.claude/model-router.json` or `.claude/model-router.json`)

Project-level config overrides global. Example starting point:

```json
{
  "action": "warn",
  "tiers": {
    "haiku": "claude-haiku-4-5",
    "sonnet": "claude-sonnet-4-6",
    "opus": "claude-opus-4-8"
  },
  "thresholds": {
    "haiku_max_word_count": 60,
    "opus_word_count": 200,
    "long_context_tokens": 60000,
    "escalate_after_failures": 2
  },
  "verifier": {
    "enabled": true,
    "model": "claude-haiku-4-5"
  },
  "bidirectional": true,
  "bypass_prefix": "~",
  "telemetry": {
    "enabled": true,
    "path": "~/.claude/router-telemetry.jsonl"
  }
}
```

Tune `haiku_max_word_count` / `opus_word_count` against your telemetry, then
flip `action` to `"autoswitch"` once you trust it.

---

## 6. Telemetry → tuning → learned router

Log one JSONL line per decision: timestamp, turn classification, chosen tier,
escalations, verifier result, and (critically) the **billed** tier from usage.
Two payoffs:

- **Audit:** confirm the cheap tier actually ran (catches the subagent bug).
- **Tuning / learning:** a labeled stream of `(prompt features → right tier)` is
  exactly the dataset needed to replace hand-tuned thresholds with a learned
  classifier later.

---

## 7. Install, store, share

This *is* your "store it once, share if it's good" answer — a Claude Code plugin
lives in a repo, so it's persistent and distributable by construction.

```bash
# Start from the proven base
/plugin marketplace add https://github.com/Adityaraj0421/gearbox
/plugin install gearbox@gearbox        # choose user scope, not folder scope

# Then fork it, add sections 3–6, commit to your own repo, and share that.
```

To distribute: publish your fork's repo and add a one-command install line to
its README. Each user installs it themselves (Claude Code plugins/skills are
per-user — there's no org-wide push on consumer plans).

---

## 8. Scorecard (keep quality honest)

Borrowing the Printing Press "score against a bar" habit, gate any change to the
router on these before you ship it:

- [x] Routing accuracy measured on a real-task benchmark (not vibes) —
      `scripts/benchmark-classifier.py` against `tests/benchmark.jsonl`,
      **96.9%** with zero unsafe step-downs; gates CI below 85%.
- [ ] Verifier catches at least one intent-violation the worker tier missed
      *(runtime concern — lives in gearbox's verifier subagent)*
- [x] Telemetry confirms billed tier == intended tier (no silent inheritance) —
      `scripts/analyze-telemetry.py` flags every intended≠billed mismatch;
      demonstrated on `examples/sample-telemetry.jsonl`.
- [x] `~` bypass works and is documented — classifier short-circuits on the
      prefix; covered by `tests/test_classifier.py::TestBypass`.
- [ ] Cost delta measured before/after on the same task set
      *(needs real session telemetry; analyzer reports relative spend by tier)*
- [ ] Escalation ladder recovers from an induced cheap-tier failure
      *(runtime concern — lives in gearbox's escalation ladder)*

---

*Credits / prior art: gearbox (Adityaraj0421), model-matchmaker (coyvalyss1),
claude-model-router-hook (tzachbon), Claude Code Router & ccproxy. Design
philosophy after the Printing Press (Matt Van Horn) and the Steinberger
agent-native CLI playbook.*
