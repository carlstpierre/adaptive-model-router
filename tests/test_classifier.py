"""Unit tests for the classifier — standard library unittest, no deps.

Run:  python3 -m unittest discover -s tests
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from router import DEFAULT_CONFIG, classify  # noqa: E402


def tier_of(prompt, **kw):
    return classify(prompt, DEFAULT_CONFIG, **kw).tier


class TestBypass(unittest.TestCase):
    def test_bypass_prefix_short_circuits(self):
        d = classify("~ implement a whole architecture", DEFAULT_CONFIG)
        self.assertTrue(d.bypassed)
        self.assertIsNone(d.tier)
        self.assertIsNone(d.model)

    def test_bypass_only_at_start(self):
        # A tilde mid-prompt is not a bypass.
        d = classify("explain the ~ operator in C", DEFAULT_CONFIG)
        self.assertFalse(d.bypassed)


class TestStepDown(unittest.TestCase):
    def test_mechanical_short_is_haiku(self):
        self.assertEqual(tier_of("grep for TODO in src"), "haiku")
        self.assertEqual(tier_of("run git status"), "haiku")
        self.assertEqual(tier_of("rename foo to bar in this file"), "haiku")

    def test_confirmation_is_haiku(self):
        self.assertEqual(tier_of("yes do it"), "haiku")
        self.assertEqual(tier_of("looks good, go ahead"), "haiku")

    def test_trivial_no_signal_is_haiku(self):
        self.assertEqual(tier_of("thanks"), "haiku")


class TestStandard(unittest.TestCase):
    def test_implementation_is_sonnet(self):
        self.assertEqual(tier_of("implement a debounce helper in utils.ts"), "sonnet")
        self.assertEqual(tier_of("write a unit test for the parser"), "sonnet")
        self.assertEqual(tier_of("fix the bug where the form submits twice"), "sonnet")

    def test_gray_zone_defaults_to_sonnet(self):
        self.assertEqual(tier_of("explain how promises work"), "sonnet")


class TestStepUp(unittest.TestCase):
    def test_architecture_is_opus(self):
        self.assertEqual(tier_of("design the architecture for a billing system"), "opus")

    def test_subtle_bug_is_opus(self):
        self.assertEqual(
            tier_of("there's a subtle race condition in the worker pool, find the root cause"),
            "opus",
        )

    def test_long_prompt_steps_up(self):
        long_prompt = "please " + "carefully consider all the edge cases and " * 30 + "proceed"
        self.assertEqual(tier_of(long_prompt), "opus")


class TestLongContextOverride(unittest.TestCase):
    def test_long_context_forces_opus(self):
        # A mechanical prompt that would be haiku jumps to opus on huge context.
        self.assertEqual(tier_of("grep for TODO", context_tokens=80_000), "opus")

    def test_under_threshold_does_not_override(self):
        self.assertEqual(tier_of("grep for TODO", context_tokens=1_000), "haiku")


class TestMechanicalButLong(unittest.TestCase):
    def test_long_but_mechanical_only_stays_sonnet(self):
        # Long word count + only mechanical signals should not jump to opus.
        prompt = "please summarize " + "this section and that section and " * 30
        self.assertEqual(tier_of(prompt), "sonnet")


class TestConfigOverridableSignals(unittest.TestCase):
    def _cfg(self, **over):
        cfg = dict(DEFAULT_CONFIG)
        cfg.update(over)
        return cfg

    def test_extra_signals_append_to_defaults(self):
        # A domain word steps a turn up without losing the built-in vocabulary.
        cfg = self._cfg(extra_signals={"opus": ["terraform plan"]})
        self.assertEqual(classify("run terraform plan on prod", cfg).tier, "opus")
        # defaults still work
        self.assertEqual(classify("grep for TODO", cfg).tier, "haiku")

    def test_signals_replace_defaults(self):
        # Full re-tune: replace haiku vocab; an old default no longer matches.
        cfg = self._cfg(signals={"haiku": ["check the weather"]})
        self.assertEqual(classify("check the weather please", cfg).tier, "haiku")
        # "grep" was a default haiku signal but is now gone -> not haiku
        self.assertNotEqual(classify("grep for the pattern in logs here now", cfg).tier, "haiku")

    def test_signals_are_case_insensitive(self):
        cfg = self._cfg(extra_signals={"opus": ["KUBERNETES OPERATOR"]})
        self.assertEqual(classify("write a Kubernetes Operator for this", cfg).tier, "opus")


class TestTelemetryShape(unittest.TestCase):
    def test_telemetry_record_has_intended_tier(self):
        rec = classify("implement a parser", DEFAULT_CONFIG).to_telemetry(action="warn")
        self.assertEqual(rec["intended_tier"], "sonnet")
        self.assertIn("signals", rec)
        self.assertEqual(rec["action"], "warn")
        # billed_tier is unknown at submit time — must not be fabricated.
        self.assertNotIn("billed_tier", rec)


if __name__ == "__main__":
    unittest.main()
