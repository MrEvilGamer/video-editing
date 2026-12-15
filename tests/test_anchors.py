"""Exercise attachment checks against encoded pixels. No client files or saved transforms."""

import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import unittest

import cv2 as cv
import numpy as np

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
N, W, H = 15, 480, 270
FACE = [[65, 55], [301, 55], [301, 134], [65, 134]]
SUPPORT = [[10, 10], [464, 10], [464, 255], [10, 255]]
FOOT = [[312, 161], [395, 161], [395, 217], [312, 217]]
PIN = [354, 210]
LABEL = dict(name="sign", kind="plane", region=FACE, first=0, end=N, support=SUPPORT)
PROP = dict(name="pot", kind="contact", region=FOOT, pin=PIN, first=0, end=N, support=SUPPORT)


def encode(file, seq):
    sp.run(
        [
            "ffmpeg",
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-s",
            f"{W}x{H}",
            "-framerate",
            "30",
            "-i",
            "pipe:0",
            "-vf",
            "format=yuv420p,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
            "-c:v",
            "libx264",
            "-crf",
            "11",
            "-colorspace",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_primaries",
            "bt709",
            str(file),
        ],
        input=np.stack(seq).tobytes(),
        check=True,
    )


def warp(x, matrix):
    return cv.warpPerspective(x, matrix, (W, H), borderMode=cv.BORDER_REFLECT_101)


class AttachmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.d = Path(cls.temp.name)
        pattern = np.random.default_rng(921).integers(20, 116, (H, W), dtype=np.uint8)
        plate = cv.GaussianBlur(pattern, (5, 5), 0.9)
        sign = np.zeros_like(plate)
        cv.putText(sign, "LAND", (67, 121), cv.FONT_HERSHEY_SIMPLEX, 2.48, 238, 6, cv.LINE_AA)
        cv.line(sign, (69, 59), (299, 59), 228, 3)
        cv.line(sign, (69, 130), (299, 130), 228, 3)
        foot = np.zeros_like(plate)
        cv.rectangle(foot, (316, 168), (391, 211), 224, -1)
        for x in range(321, 392, 9):
            for y in (176, 189, 202):
                cv.circle(foot, (x, y + x % 5), 3, 65, -1)
        clean, correct, slipped, hidden, screen, scaled = [], [], [], [], [], []
        cls.expect = []
        for i in range(N):
            s = i / (N - 1)
            # Real plane undergoes a pan and perspective change.
            m = cv.getPerspectiveTransform(
                np.float32(SUPPORT),
                np.float32(SUPPORT) + np.float32([[34, 7], [5, -4], [28, -8], [14, -3]]) * s,
            )
            base = warp(plate, m)
            fg = warp(sign, m)
            anchor = cv.perspectiveTransform(np.float32([[PIN]]), m)[0, 0]
            cls.expect.append([anchor.tolist()])
            p = np.eye(3)
            p[:2, 2] = anchor - PIN
            obj = warp(foot, p)
            clean.append(base)
            correct.append(np.maximum.reduce([base, obj, fg]))
            screen.append(np.maximum(base, sign))
            hidden.append(base if i == 7 else correct[-1])
            # Slide the contact for a single frame and the sign for the tail.
            p[0, 2] += 6 if i == 9 else 0
            slipped.append(np.maximum.reduce([base, warp(foot, p), np.roll(fg, 7 if i >= 12 else 0, 1)]))
            # A pivot pinned at the center can still let both ends of the sign slip.
            stretch = np.float32([[1 + 0.055 * s, 0, -183 * 0.055 * s], [0, 1, 0], [0, 0, 1]])
            scaled.append(np.maximum(base, warp(sign, m @ stretch)))
        for name, frames in [
            ("clean", clean),
            ("correct", correct),
            ("slipped", slipped),
            ("hidden", hidden),
            ("screen", screen),
            ("scaled", scaled),
            ("flat", [plate * 0 + 60] * N),
            ("short", clean[:-1]),
        ]:
            encode(cls.d / (name + ".mp4"), frames)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def audit(self, name, items, error=False, deep=False, invalid=False, **options):
        spec = dict(clean="clean.mp4", items=items)
        spec.update(options)
        path = self.d / (name + ".anchors.json")
        path.write_text(json.dumps(spec), encoding="utf-8")
        command = (
            ["check_cut.py", name + ".mp4", "--deep"] if deep else ["anchors.py", name + ".mp4", path.name]
        )
        p = sp.run(
            [sys.executable, str(SCRIPTS / command[0]), *command[1:]],
            cwd=self.d,
            text=True,
            capture_output=True,
        )
        if invalid:
            self.assertNotEqual(p.returncode, 0)
            self.assertNotIn("Traceback", p.stderr)
            return
        self.assertEqual(p.returncode, int(error), p.stderr + p.stdout)
        report = json.loads(p.stdout)
        if deep:
            self.assertEqual(report["verdict"] == "FAIL", error)
            return report["attachments"]
        return report

    def test_lock(self):
        r = self.audit("correct", [LABEL, PROP], deep=True)
        self.assertEqual(r["status"], "PASS", r)
        self.assertTrue(all(row["verified_frames"] == N for row in r["items"]))

    def test_single_slip_and_tail(self):
        r = self.audit("slipped", [LABEL, PROP], error=True, deep=True)
        sign, pot = r["items"]
        self.assertEqual(sign["first_over_limit"], 12, r)
        self.assertEqual(pot["worst_frame"], 9, r)
        self.assertAlmostEqual(pot["peak_px"], 6, delta=0.8)
        self.assertEqual(pot["frames_over_limit"], 1)

    def test_hold_inventory_and_review(self):
        self.assertEqual(self.audit("correct", [LABEL], target_px=0.001)["status"], "REVIEW")
        res = sp.run(
            [sys.executable, str(SCRIPTS / "check_cut.py"), "correct.mp4", "--holds", "2"],
            cwd=self.d,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 1)
        self.assertIn("Attachment count differs", str(json.loads(res.stdout)["errors"]))

    def test_subpixel_edge_does_not_pick_up_hidden_color(self):
        sys.path.insert(0, str(SCRIPTS))
        from stage import warp_insert

        rgb = np.zeros((50, 50, 3), np.float32)
        rgb[:] = [255, 0, 0]
        rgb[10:40, 10:40] = [0, 0, 233]
        alpha = np.float32(rgb[:, :, 2] > 0)
        transform = np.float64([[1, 0, 0.6], [0, 1, 0.5], [0, 0, 1]])
        for feather in (0, 1.2):
            pixels, weight = warp_insert(rgb, alpha, transform, (50, 50), feather)
            edges = pixels[(weight[:, :, 0] > 0.05) & (weight[:, :, 0] < 0.95)]
            self.assertGreater(len(edges), 20)
            self.assertTrue(np.allclose(edges, [0, 0, 233], atol=0.01))

    def test_corners_not_just_center(self):
        r = self.audit("scaled", [LABEL], error=True)
        points = r["items"][0]["worst_points_px"]
        self.assertLess(points[-1], 1.2)
        self.assertGreater(max(points[:4]), 4)

    def test_screen_and_survey(self):
        screen = dict(LABEL, kind="screen")
        del screen["support"]
        self.assertEqual(self.audit("screen", [screen])["status"], "PASS")
        self.assertEqual(self.audit("screen", [LABEL], error=True)["status"], "FAIL")
        pin = dict(PROP, expected=self.expect)
        del pin["support"]
        self.assertEqual(self.audit("correct", [pin])["status"], "PASS")
        self.audit("correct", [dict(pin, expected=self.expect[:-1])], invalid=True)

    def test_lost_ambiguous_and_invalid(self):
        r = self.audit("hidden", [LABEL], error=True, deep=True)
        self.assertEqual(r["status"], "UNVERIFIED", r)
        self.assertEqual(r["items"][0]["issues"][0]["frame"], 7)
        r = self.audit("correct", [LABEL], clean="flat.mp4", error=True)
        self.assertEqual(r["status"], "UNVERIFIED")
        for args in [dict(clean="correct.mp4"), dict(clean="short.mp4"), dict(limit_px=0)]:
            self.audit("correct", [LABEL], invalid=True, **args)
        for items in [[], [LABEL, LABEL], [dict(LABEL, end=1)], [dict(LABEL, end=N + 1)]]:
            self.audit("correct", items, invalid=True)


if __name__ == "__main__":
    unittest.main()
