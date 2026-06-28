# Using the router with other agents and model lineups

> **Looking to cut your LLM bill by routing easy tasks to a cheaper/smaller
> model?** That's what this is. The classifier is a small, dependency-free
> Python function that decides *which tier a task needs* — Claude Code is just
> one host. This guide shows how to drive **any** agent or model family with it:
> Nous **Hermes**, **OpenClaw**, OpenAI, OpenRouter, or your own local models.

The rule of thumb that decides whether routing helps you at all:

> Routing saves money/compute **only** when you run a *spectrum* of models at
> different cost points **and** the cheap one can actually do the easy work. If
> your stack is a single model, there's nothing to route to.

---

## The one piece you reuse: `classify()`

Everything portable lives in [`router/classifier.py`](../router/classifier.py).
`classify(prompt, config)` returns a `Decision` with an abstract **tier**
(`haiku` = T0 mechanical, `sonnet` = T1 standard, `opus` = T2 deep reasoning).
You map those three tiers onto *your* models. Nothing in the classifier is
Anthropic-specific; the tier names are just labels for "cheap / mid / frontier."

Two ways to call it:

```bash
# CLI — shell out from any language/agent:
python3 -m router "grep for TODO across the repo"          # -> haiku
python3 -m router "design the data model" --model          # -> <your T2 model id>
python3 -m router "refactor this" --json                    # -> full decision
```

```python
# In-process:
from router import classify, load_config
d = classify("fix the failing test", load_config())
print(d.tier)   # "sonnet"
```

Exit code is `0` for a routed turn and `2` when the prompt was `~`-bypassed, so a
caller can distinguish "use my pinned model" from a real decision.

---

## Nous Research Hermes (size family → tier)

Hermes 4 ships as a size spectrum — **14B / 70B / 405B** — which lines up
directly with T0 / T1 / T2. `hermes-agent` already switches models with
`hermes model <name>`, but only *manually*; this router supplies the missing
automatic decision. A ready-made adapter is included:

```bash
# Prints a Hermes model id, ready to feed `hermes model`:
python3 -m router.adapters.hermes "summarize this thread"            # -> Hermes-4-14B
python3 -m router.adapters.hermes "root-cause the deadlock"          # -> Hermes-4-405B

# Wire it into a turn:
hermes model "$(python3 -m router.adapters.hermes "$PROMPT")"
```

Override the size map per project in `model-router.json`:

```json
{ "adapters": { "hermes": { "tiers": {
    "haiku":  "Hermes-4-14B",
    "sonnet": "Hermes-4-70B",
    "opus":   "Hermes-4-405B"
} } } }
```

**Does it actually save tokens?** On a metered API (Nous Portal, OpenRouter) the
405B costs many× more per token than the 14B, so routing mechanical turns to the
small model is a direct bill cut. Self-hosted, it's a GPU-time and latency cut
rather than a token *bill*. Either way, audit it: log the model that actually
served each turn and run [`scripts/analyze-telemetry.py`](../scripts/analyze-telemetry.py).

---

## OpenClaw (and other single-model agents)

OpenClaw is a self-hosted personal AI agent that, by default, is configured with
**one** "strongest" model — it doesn't expose per-task model routing out of the
box. To benefit you need to do two things yourself (it's open source, so you
can):

1. **Configure more than one model backend** (a cheap one and a frontier one).
2. **Intercept the agent loop** at the point a task is dispatched and call the
   route CLI to pick the backend:

   ```bash
   MODEL=$(python3 -m router "$TASK" --model)   # map tiers→your models in config
   ```

Reality check on the payoff: a personal assistant doing light work (reading
messages, sending email, browsing) may run most turns fine on the cheap model
anyway, so the savings ceiling is lower than for a coding agent that genuinely
needs a frontier model some of the time. Measure before committing.

---

## Any other lineup (OpenAI, OpenRouter, local)

Same recipe. Put your models in the tier map and either use the CLI or call
`classify()` in-process:

```json
{ "tiers": {
    "haiku":  "gpt-5-mini",
    "sonnet": "gpt-5",
    "opus":   "gpt-5-pro"
} }
```

```python
from router import classify, load_config
tier = classify(prompt, load_config()).tier
model = {"haiku": "gpt-5-mini", "sonnet": "gpt-5", "opus": "gpt-5-pro"}[tier]
```

---

## Re-tuning the classifier for a non-coding domain

The default signal words were tuned for **coding-agent** prompts. For other
domains, extend or replace them via config — no fork needed:

```json
{
  "extra_signals": {
    "haiku":  ["check the weather", "what's on my calendar"],
    "opus":   ["plan my trip", "negotiate the contract"]
  }
}
```

* `extra_signals` **appends** to the built-in vocabulary (the common case).
* `signals` **replaces** a tier's list outright (a full re-tune).

Then re-run the benchmark on a labeled set of *your* prompts
([`scripts/benchmark-classifier.py`](../scripts/benchmark-classifier.py)) so the
routing accuracy number reflects your workload, not ours.
