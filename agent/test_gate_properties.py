"""Fast regression run of the gate property check (300 random cases, fixed seed)."""
import tempfile
import unittest
from pathlib import Path

import check_gate_properties as cg


class GateProperties(unittest.TestCase):
    def test_no_invariant_is_violated(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = cg.main(300, 20261122, Path(tmp) / "r.json")
        bad = {k: v["examples"][:1] for k, v in result["invariants"].items() if v["violations"]}
        self.assertEqual(bad, {})


if __name__ == "__main__":
    unittest.main()
