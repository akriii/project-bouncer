import unittest
import sys
import os
from pathlib import Path
from unittest.mock import patch

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from core.tiers import resolve_tiers
from core.utils import parse_bool


class TestTiers(unittest.TestCase):

    def test_resolve_tiers_is_a_mix_not_a_ladder(self):
        self.assertEqual(resolve_tiers("org", {"tier2_waf": "true"}), ["tier2_waf"])
        self.assertEqual(resolve_tiers("org", {"tier3_lottery": "true"}), ["tier3_lottery"])
        self.assertEqual(
            resolve_tiers("org", {"tier1_queue": "true", "tier3_lottery": "true"}),
            ["tier1_queue", "tier3_lottery"],
        )
        self.assertEqual(
            resolve_tiers("org", {"tier1_queue": "true", "tier2_waf": "true", "tier3_lottery": "true"}),
            ["tier1_queue", "tier2_waf", "tier3_lottery"],
        )
        self.assertEqual(resolve_tiers("org", {"secret_key": "x"}), [])

    def test_truthy_spellings_are_normalised(self):
        for value in ("true", "TRUE", "True", "1", "yes", "on", True, 1):
            self.assertEqual(resolve_tiers("org", {"tier1_queue": value}), ["tier1_queue"])
        for value in ("false", "FALSE", "0", "no", "", False, 0):
            self.assertEqual(resolve_tiers("org", {"tier1_queue": value}), [])

    def test_default_client_fallback_requires_demo_mode(self):
        with patch.dict(os.environ, {"BOUNCER_DEMO_MODE": "false"}):
            self.assertEqual(resolve_tiers("default_client", {}), [])
        with patch.dict(os.environ, {"BOUNCER_DEMO_MODE": "true"}):
            self.assertEqual(resolve_tiers("default_client", {}), ["tier1_queue"])
            # An explicit false flag still disables the fallback.
            self.assertEqual(resolve_tiers("default_client", {"tier1_queue": "false"}), [])

    def test_parse_bool_defaults_on_unknown_values(self):
        self.assertTrue(parse_bool("YES"))
        self.assertFalse(parse_bool("maybe"))
        self.assertFalse(parse_bool("maybe", default=False))
        self.assertTrue(parse_bool(None, default=True))


if __name__ == "__main__":
    unittest.main()
