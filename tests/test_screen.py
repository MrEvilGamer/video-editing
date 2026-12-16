"""Screen checks use integer displacement of encoded glyph edges."""
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from screen import compare

class ScreenTest(unittest.TestCase):
    def test_known_placement_and_drift(self):
        rng = np.random.default_rng(736)
        patch = rng.standard_normal((60, 155, 2)).astype(np.float32)
        for dx,dy in [(0, 0), (3, -1), (0, 2)]:
            x = rng.standard_normal((76, 171, 2)).astype(np.float32)*.1
            x[8+dy:68+dy, 8+dx:163+dx] += patch
            shift, score, second = compare(patch,x,8)
            self.assertEqual(shift,[dx,dy])
            self.assertGreater(score-second,.75)

    def test_nonunique_patch(self):
        patch = np.ones((33, 33, 2),np.float32)
        _, score, second = compare(patch,np.ones((49,49,2),np.float32),8)
        self.assertLess(score-second,.01)
