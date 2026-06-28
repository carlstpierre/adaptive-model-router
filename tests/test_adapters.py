"""Tests for the model adapters (Hermes) — standard library unittest, no deps.

Run:  python3 -m unittest discover -s tests
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from router import DEFAULT_CONFIG  # noqa: E402
from router.adapters import hermes  # noqa: E402


class TestHermesMapping(unittest.TestCase):
    def test_tier_maps_to_hermes_size(self):
        self.assertEqual(hermes.hermes_model_for_tier("haiku"), "Hermes-4-14B")
        self.assertEqual(hermes.hermes_model_for_tier("sonnet"), "Hermes-4-70B")
        self.assertEqual(hermes.hermes_model_for_tier("opus"), "Hermes-4-405B")

    def test_bypass_tier_has_no_model(self):
        self.assertIsNone(hermes.hermes_model_for_tier(None))

    def test_config_overrides_size_map(self):
        cfg = dict(DEFAULT_CONFIG)
        cfg["adapters"] = {"hermes": {"tiers": {"opus": "Hermes-4-405B-FP8"}}}
        self.assertEqual(hermes.hermes_model_for_tier("opus", cfg), "Hermes-4-405B-FP8")
        # untouched tiers still fall back to defaults
        self.assertEqual(hermes.hermes_model_for_tier("haiku", cfg), "Hermes-4-14B")


class TestHermesRoute(unittest.TestCase):
    def test_route_sets_hermes_model_on_decision(self):
        d = hermes.route("design the architecture for a billing system", DEFAULT_CONFIG)
        self.assertEqual(d.tier, "opus")
        self.assertEqual(d.model, "Hermes-4-405B")

    def test_route_mechanical_is_small_model(self):
        d = hermes.route("grep for TODO across the repo", DEFAULT_CONFIG)
        self.assertEqual(d.tier, "haiku")
        self.assertEqual(d.model, "Hermes-4-14B")


if __name__ == "__main__":
    unittest.main()
