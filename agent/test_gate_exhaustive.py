"""Fast regression run of the exhaustive pairwise check (first 2,000 ordered rule pairs)."""
import tempfile
import unittest
from pathlib import Path

import check_gate_exhaustive as ce


class GateExhaustive(unittest.TestCase):
    def test_no_property_is_violated(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = ce.main(Path(tmp) / "r.json", pair_limit=2000)
        bad = {k: v["examples"][:1] for k, v in result["properties"].items() if v["violations"]}
        self.assertEqual(bad, {})


if __name__ == "__main__":
    unittest.main()
