"""Adapters that map the router's abstract tiers to a specific model lineup.

The classifier decides a tier (T0/T1/T2); an adapter turns that tier into a
concrete model id for *your* stack. The Claude Code path uses the tier→model map
in config directly; non-Anthropic lineups (open-weight size families, etc.) get
a small adapter here so the same `classify()` brain drives them unchanged.

Currently:
  * hermes — Nous Research Hermes 4 size family (14B / 70B / 405B).
"""
