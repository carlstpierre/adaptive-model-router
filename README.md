# Adaptive Model Router — cut your LLM bill by routing each task to the cheapest capable model

Route each turn to the **cheapest model that can actually do the job** — a small
model for mechanical work, a mid model for standard implementation, a frontier
model for hard reasoning — without silently degrading quality.

Built for **Claude Code** (Haiku → Sonnet → Opus), but the routing brain is a
small, dependency-free Python function that drives **any tiered model lineup**:
Nous **Hermes 4** (14B → 70B → 405B), **OpenClaw**, OpenAI, OpenRouter, or your
own local models. See **[docs/integrations.md](docs/integrations.md)**.

> **tl;dr** — `python3 -m router "grep for TODO"` → `haiku`;
> `python3 -m router.adapters.hermes "design the data model"` → `Hermes-4-405B`.
> Map the three tiers onto your models and stop paying frontier rates for grep.

The savings come from two things most routing setups skip: an **independent
verifier** that checks output against task intent before trusting it, and
**telemetry** that confirms the cheap tier actually ran (instead of silently
billing as the expensive one).

**Keywords:** LLM cost optimization · model routing · token savings · cheaper
model dispatch · Claude Code plugin · Hermes / OpenClaw / OpenRouter routing ·
small-model-first · agent cost control.

---

## What this repo is

This project is an opinionated **routing policy + config + tooling** layer that
sits on top of [`gearbox`](https://github.com/Adityaraj0421/gearbox), a proven
Claude Code routing plugin. gearbox supplies the tested hooks, tiered subagents,
escalation ladder, and verifier; this repo supplies a tuned policy, a starter
config, a telemetry analyzer, and the design rationale.

Why layer instead of rebuild: gearbox already hit 10/10 routing accuracy on its
benchmark. Re-implementing its hooks from scratch would be more code to maintain
and more ways to break. Standing on it is the point.

- `docs/routing-design-spec.md` — the full design, prior-art comparison, and rubric
- `config/model-router.json` — a tuned starting config you can drop in and edit
- `router/` — the **reference classifier** (spec §4 rubric, made executable),
  config loader, and a `python -m router` **route CLI**. Standard library only.
- `router/adapters/` — map the abstract tiers onto a specific lineup;
  `hermes.py` ships a Nous **Hermes 4** (14B/70B/405B) adapter + CLI.
- `hooks/user-prompt-submit.py` — a `UserPromptSubmit` hook that classifies each
  turn, writes telemetry, and surfaces the routing call into context
- `docs/integrations.md` — **use it with other agents/models** (Hermes, OpenClaw,
  OpenAI, local), plus how to re-tune the keyword vocabulary via config
- `scripts/analyze-telemetry.py` — reads the routing log and reports cost-by-tier
  and flags **silent inheritance** (intended tier ≠ billed tier)
- `scripts/benchmark-classifier.py` + `tests/benchmark.jsonl` — scores routing
  accuracy on a labeled task set (the scorecard's "not vibes" requirement)
- `tests/` — unit tests for the classifier and adapters
  (`python3 -m unittest discover -s tests`)

The classifier is the keystone the policy needed: gearbox is still the runtime
base, but this repo now *defines and tests* the routing decision instead of only
describing it — so the analyzer has telemetry to read and the scorecard has a
number to gate on (currently **96.9%**, with zero unsafe step-downs).

---

## Quick start

1. **Install the base plugin** in Claude Code:

   ```
   /plugin marketplace add https://github.com/Adityaraj0421/gearbox
   /plugin install gearbox@gearbox
   ```

   Choose **user scope** at the prompt (so it routes everywhere, not just one folder).

2. **Drop in the config.** Copy `config/model-router.json` to
   `~/.claude/model-router.json` (global) or `.claude/model-router.json` (per
   project). Edit the thresholds to taste. It starts in `"warn"` mode so you can
   build trust before flipping to `"autoswitch"`.

3. **Check it's actually saving money.** After a few sessions:

   ```
   python3 scripts/analyze-telemetry.py ~/.claude/router-telemetry.jsonl
   ```

   This tells you how many turns ran on each tier and warns if any turn that was
   *supposed* to run on Haiku actually billed as a more expensive model.

4. **Wire in the classifier hook** (optional, recommended). Register the hook so
   every turn is classified and logged even before gearbox acts on it. In
   `~/.claude/settings.json`:

   ```json
   {
     "hooks": {
       "UserPromptSubmit": [
         { "hooks": [ { "type": "command",
             "command": "python3 /abs/path/adaptive-model-router/hooks/user-prompt-submit.py" } ] }
       ]
     }
   }
   ```

   In `warn` mode it prints a one-line routing suggestion into context; in
   `autoswitch` mode it also emits a machine-readable hint for the routing layer.
   Prefix any prompt with `~` to bypass routing for that turn.

---

## Verify it yourself

No dependencies — standard library Python 3 only.

```bash
python3 -m unittest discover -s tests          # unit tests
python3 scripts/benchmark-classifier.py        # routing accuracy + confusion matrix
python3 scripts/analyze-telemetry.py examples/sample-telemetry.jsonl   # demo the analyzer
```

The benchmark scores the classifier against `tests/benchmark.jsonl` (a labeled
task set) and **exits non-zero below 85%**, so CI can gate on it. Current
accuracy is **96.9%**, and the confusion matrix shows **no unsafe step-downs** —
every error is on the over-spend side, never a silent downgrade.

---

## The routing policy

| Tier | Model | Use for |
|---|---|---|
| **T0** | Haiku | file reads, grep, renames, formatting, simple edits, confirmations |
| **T1** | Sonnet | writing/editing code, debugging, reviews, tests |
| **T2** | Opus | architecture, multi-file analysis, subtle bugs, hard planning |

When a tier's output fails the verifier twice, the task escalates one tier with
the failure report attached. When classification is unclear, it runs Sonnet
first and only escalates to Opus if the verifier rejects the result.

See `docs/routing-design-spec.md` for the full reasoning.

---

## Use it with other agents & model lineups (Hermes, OpenClaw, OpenAI, local)

Claude Code is just one host. The classifier is a portable decision function, so
any agent that can pick a model per task can use it — **full guide:
[docs/integrations.md](docs/integrations.md)**.

```bash
# Generic: print the tier (or the configured model id) for any prompt
python3 -m router "rename getUser to fetchUser"            # -> haiku
python3 -m router "plan the migration across services" --model

# Nous Hermes 4 (14B / 70B / 405B) — adapter included:
python3 -m router.adapters.hermes "summarize this thread"  # -> Hermes-4-14B
hermes model "$(python3 -m router.adapters.hermes "$PROMPT")"
```

Point the three tiers at *your* models in `model-router.json` (see
[examples/model-router.hermes.json](examples/model-router.hermes.json)), and
**re-tune the keyword vocabulary** for your domain without touching code:

```json
{
  "extra_signals": { "opus": ["plan my trip", "negotiate the contract"] },
  "tiers": { "haiku": "gpt-5-mini", "sonnet": "gpt-5", "opus": "gpt-5-pro" }
}
```

`extra_signals` appends to the built-in words; `signals` replaces a tier's list
outright. Routing only saves you money/compute when you run a *spectrum* of
models and the cheap one can do the easy work — see the guide for the per-tool
breakdown (and where it *won't* help).

---

## Heads-up: a known Claude Code bug

Subagent model routing can be silently ignored — a subagent meant for Haiku may
inherit the parent (Opus) model. That's exactly why `analyze-telemetry.py`
compares the **intended** tier against the **billed** tier. If you see a warning,
your savings aren't real yet, and you should lean on main-model hook switching.

---

## Credits

- [`gearbox`](https://github.com/Adityaraj0421/gearbox) (Aditya Raj) — base plugin
- [`model-matchmaker`](https://github.com/coyvalyss1/model-matchmaker) (coyvalyss1) — bidirectional classification
- [`claude-model-router-hook`](https://github.com/tzachbon/claude-model-router-hook) (tzachbon) — config-driven thresholds, bypass
- Claude Code Router / ccproxy — long-context routing ideas
- Design philosophy after the Printing Press (Matt Van Horn) and the Steinberger agent-native playbook

## License

MIT — see [LICENSE](LICENSE). Use it, fork it, share it.
