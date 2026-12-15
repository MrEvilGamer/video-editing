"""Measure encoded camera motion and exercise the delivery gates without client footage."""

import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import unittest

import cv2 as cv
import numpy as np

from test_anchors import encode, H, W, SCRIPTS

sys.path.insert(0, str(SCRIPTS))
import motion


class StabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.d = Path(cls.temp.name)
        pattern = np.random.default_rng(617).integers(56, 210, (H, W), dtype=np.uint8)
        pattern = cv.GaussianBlur(pattern, (3, 3), 0.8)
        seq, steady = [], []
        for i in range(48):
            clean = np.float64([[1, 0, 0.65 * i], [0, 1, 0.09 * i]])
            m = cv.getRotationMatrix2D((W / 2, H / 2), 0.31 * np.sin(i * 1.6), 1 + 0.006 * np.cos(i * 1.4))
            m[:, 2] += clean[:, 2] + [2.4 * np.sin(i * 2.1), 2.8 * np.cos(i * 1.3)]
            for out, matrix in [(seq, m), (steady, clean)]:
                out.append(cv.warpAffine(pattern, matrix, (W, H), borderMode=cv.BORDER_REFLECT_101))
        encode(cls.d / "raw.mp4", seq)
        encode(cls.d / "still.mp4", [pattern] * 16)
        encode(cls.d / "cut.mp4", steady[:16] + steady[30:46])
        encode(cls.d / "lost.mp4", steady[:14] + [np.full_like(pattern, 117)] + steady[15:])

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_tool(self, *args, fail=False, tool="motion"):
        res = sp.run(
            [sys.executable, str(SCRIPTS / (tool + ".py")), *args],
            cwd=self.d,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, int(fail), res.stderr + res.stdout)
        return json.loads(res.stdout)

    def test_rendered_path_and_edges(self):
        r = self.run_tool("raw.mp4", "--render", "proof.mp4")
        self.assertEqual(r["source_status"], "FAIL")
        self.assertEqual(r["profile"], "glide")
        self.assertTrue(1 < r["constant_zoom"] <= 1.10)
        measured = r["verification"]
        self.assertEqual(measured["status"], "PASS")
        self.assertEqual(measured["end"], 48)
        a, b = [x["highest_residual_segments"][0] for x in (r, measured)]
        self.assertLess(b["residual_p95_pct"], a["residual_p95_pct"] * 0.2)
        self.assertGreater(b["in_velocity"][0], 0.3)
        self.assertGreater(b["out_velocity"][0], 0.3)
        result = self.run_tool("proof.mp4", "--stability", tool="check_cut")
        self.assertEqual(result["stability"]["status"], "PASS")
        cap = cv.VideoCapture(str(self.d / "proof.mp4"))
        try:
            for i in range(48):
                ok, frame = cap.read()
                self.assertTrue(ok)
                self.assertGreater(frame.min(), 25, i)
        finally:
            cap.release()

    def test_failure_reaches_delivery(self):
        q = self.run_tool("raw.mp4", "--stability", tool="check_cut", fail=True)
        self.assertEqual(q["verdict"], "FAIL")
        self.assertEqual(q["stability"]["status"], "FAIL")
        r = self.run_tool("raw.mp4", "--render", "weak.mp4", "--strength", "0.05", fail=True)
        self.assertEqual(r["verification"]["status"], "FAIL")

    def test_inventory_and_strict_delivery(self):
        flags = ["cut.mp4", "--cuts", "16", "--strict", "--holds"]
        r = self.run_tool(*flags, "0", tool="check_cut")
        self.assertEqual(r["attachments"]["status"], "NONE_DECLARED")
        self.assertEqual(r["stability"]["status"], "PASS")
        r = self.run_tool(*flags, "1", fail=True, tool="check_cut")
        self.assertIn("Missing attachment manifest", str(r["errors"]))

    def test_cuts_loss_and_freeze(self):
        r = self.run_tool("cut.mp4", "--verify", "--cuts", "16")
        self.assertEqual(r["segment_count"], 2)
        r = self.run_tool("cut.mp4", "--verify", "--cuts", "16,30", fail=True)
        self.assertEqual(r["unmeasured_ranges"], [[30, 32]])
        r = self.run_tool("lost.mp4", "--verify", fail=True)
        self.assertEqual(r["status"], "UNVERIFIED")
        self.assertIn(14, r["weak_frames"])
        r = self.run_tool("still.mp4", "--verify", fail=True)
        self.assertEqual(r["status"], "REVIEW")
        self.assertTrue(r["freeze_candidates"])

    def test_linear_pan_zoom_roll_and_tail(self):
        p = np.arange(48)[:, None] * np.array([2.5, 1.2, 0, 0])
        np.testing.assert_allclose(motion.smoothed(p, 10), p, atol=1e-8)
        for axis in (2, 3):
            for i in (0, 20, 47):
                path = np.zeros_like(p)
                path[i, axis] = 0.01
                errors = motion.jitter(path, np.array([959.5, 539.5, 1]), 30)
                self.assertEqual(errors.argmax(), i)
                self.assertGreater(errors.max(), motion.PEAK_LIMIT)


if __name__ == "__main__":
    unittest.main()
