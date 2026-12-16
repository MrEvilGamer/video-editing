"""Regression checks for 1-by-1 cataloging, house-wise/clip-wise sequencing, anti-weirdness and border-safe transitions."""

import json
import subprocess as sp
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

from test_anchors import H, SCRIPTS, W


def encode_bgr(file, seq, fps=30):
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
            "bgr24",
            "-s",
            f"{W}x{H}",
            "-framerate",
            str(fps),
            "-i",
            "pipe:0",
            "-vf",
            "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
            "-c:v",
            "libx264",
            "-crf",
            "13",
            str(file),
        ],
        input=np.stack(seq).tobytes(),
        check=True,
    )


def make_textured_clip(path, n_frames, base_bgr, shift_x=0.0):
    rng = np.random.default_rng(sum(base_bgr) + int(abs(shift_x) * 100))
    canvas = np.zeros((H + 40, W + 160, 3), dtype=np.int16)
    canvas[:, :] = np.array(base_bgr, dtype=np.int16)
    noise = rng.integers(-28, 29, (H + 40, W + 160, 3), dtype=np.int16)
    canvas = np.clip(canvas + noise, 0, 255).astype(np.uint8)
    for x in range(16, W + 150, 28):
        cv.line(canvas, (x, 0), (x, H + 39), (int(min(255, base_bgr[0] + 35)), int(min(255, base_bgr[1] + 35)), int(min(255, base_bgr[2] + 35))), 2)
    seq = []
    for i in range(n_frames):
        ox = int(np.clip(80 + round(shift_x * i), 0, 159))
        seq.append(canvas[20 : 20 + H, ox : ox + W].copy())
    encode_bgr(path, seq)


class SequenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.d = Path(cls.temp.name)
        cls.clips = cls.d / "shoot"
        cls.clips.mkdir()
        # Natural sort check: clip_1, clip_2, clip_10 (clip_2 must come BEFORE clip_10!)
        make_textured_clip(cls.clips / "clip_1.mp4", 36, (195, 200, 205), shift_x=2.2)   # bright-day + pan-right
        make_textured_clip(cls.clips / "clip_2.mp4", 36, (85, 118, 152), shift_x=0.0)    # warm-interior + steady
        make_textured_clip(cls.clips / "clip_10.mp4", 36, (32, 36, 44), shift_x=-2.2)    # dark-twilight + pan-left

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_tool(self, tool, *args, fail=False):
        res = sp.run(
            [sys.executable, str(SCRIPTS / (tool + ".py")), *map(str, args)],
            cwd=self.d,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, int(fail), res.stderr + res.stdout)
        return json.loads(res.stdout) if res.stdout.strip().startswith("{") else res.stdout

    def test_catalog_natural_order_and_descriptors(self):
        out_dir = self.d / "cat_out"
        res = self.run_tool("sequence", "catalog", self.clips, "--mode", "house-tour", "--out", out_dir)
        self.assertEqual(res["clip_count"], 3)
        self.assertTrue(Path(res["contact_sheet"]).is_file())
        self.assertTrue(Path(res["plan_template"]).is_file())
        cat = json.loads(Path(res["catalog"]).read_text(encoding="utf8"))
        names = [c["filename"] for c in cat["clips"]]
        self.assertEqual(names, ["clip_1.mp4", "clip_2.mp4", "clip_10.mp4"])
        self.assertEqual([c["lighting"] for c in cat["clips"]], ["bright-day", "warm-interior", "dark-twilight"])
        self.assertEqual(cat["clips"][0]["motion"], "pan-right")
        self.assertEqual(cat["clips"][1]["motion"], "steady")
        self.assertEqual(cat["clips"][2]["motion"], "pan-left")
        # Refuses overwriting existing catalog folder
        self.run_tool("sequence", "catalog", self.clips, "--out", out_dir, fail=True)

    def test_clean_house_tour_passes_strict(self):
        cat_dir = self.d / "cat_clean"
        cat_res = self.run_tool("sequence", "catalog", self.clips, "--mode", "house-tour", "--out", cat_dir)
        plan = {
            "project": "Warm Home",
            "mode": "house-tour",
            "catalog_file": cat_res["catalog"],
            "overall_emotion": "Quiet curiosity on arrival opening into warm home comfort, ending in twilight calm.",
            "story_promise": "Walk naturally from exterior approach through the living heart out to evening stillness.",
            "zones_order": ["exterior", "entry", "living", "kitchen", "bedroom", "outdoor"],
            "shots": [
                {
                    "clip_index": 1,
                    "source": str(self.clips / "clip_1.mp4"),
                    "in_s": 0.0,
                    "out_s": 1.2,
                    "zone": "exterior",
                    "emotion": "curiosity",
                    "why_next": "Opens outside so the viewer arrives at the house naturally.",
                    "lighting": "bright-day",
                    "motion": "push-in",
                    "beat_accent": True,
                },
                {
                    "clip_index": 2,
                    "source": str(self.clips / "clip_2.mp4"),
                    "in_s": 0.0,
                    "out_s": 1.2,
                    "zone": "living",
                    "emotion": "warmth",
                    "why_next": "Steps inside from arrival straight into the sunlit living heart.",
                    "lighting": "warm-interior",
                    "motion": "steady",
                    "beat_accent": True,
                },
                {
                    "clip_index": 3,
                    "source": str(self.clips / "clip_10.mp4"),
                    "in_s": 0.0,
                    "out_s": 1.2,
                    "zone": "outdoor",
                    "emotion": "exhale",
                    "why_next": "Widens back outside at dusk to close the day with calm.",
                    "bridge_reason": "Motivated evening music swell into outdoor twilight finale.",
                    "lighting": "dark-twilight",
                    "motion": "pull-out",
                    "beat_accent": True,
                },
            ],
            "unused_clips": [],
        }
        p_path = self.d / "clean_plan.json"
        p_path.write_text(json.dumps(plan, indent=2), encoding="utf8")
        rep = self.run_tool("sequence", "audit", p_path, "--strict")
        self.assertEqual(rep["status"], "PASS", rep)
        self.assertEqual(rep["zone_path"], ["exterior", "living", "outdoor"])
        self.assertEqual(rep["issues"], [])

        # Verify check_cut.py --sequence integration passes cleanly too
        chk = self.run_tool("check_cut", self.clips / "clip_1.mp4", "--deep", "--sequence", p_path)
        self.assertEqual(chk["sequence"]["status"], "PASS")
        self.assertEqual(chk["verdict"], "PASS")

    def test_random_room_jumping_and_backtrack_fail(self):
        plan = {
            "project": "Random Chaos",
            "mode": "house-tour",
            "overall_emotion": "",
            "story_promise": "Tour",
            "zones_order": ["exterior", "entry", "living", "kitchen", "bedroom", "outdoor"],
            "shots": [
                {"clip_index": 5, "source": "clip_5.mp4", "in_s": 0, "out_s": 2.5, "zone": "bedroom", "emotion": "warmth", "why_next": "Random bedroom first."},
                {"clip_index": 1, "source": "c1.mp4", "in_s": 0, "out_s": 2.2, "zone": "exterior", "emotion": "arrival", "why_next": "Jumped backward outside."},
                {"clip_index": 4, "source": "clip_4.mp4", "in_s": 0, "out_s": 2.4, "zone": "living", "emotion": "breath", "why_next": "Living room."},
                {"clip_index": 2, "source": "c2.mp4", "in_s": 0, "out_s": 2.1, "zone": "bedroom", "emotion": "warmth", "why_next": "Back to bedroom again."},
                {"clip_index": 1, "source": "c1.mp4", "in_s": 0.2, "out_s": 2.0, "zone": "entry", "emotion": "curiosity", "why_next": "Reused clip 1 again."},
            ],
        }
        p_path = self.d / "random_plan.json"
        p_path.write_text(json.dumps(plan, indent=2), encoding="utf8")
        rep = self.run_tool("sequence", "audit", p_path, fail=True)
        codes = {i["code"] for i in rep["issues"]}
        self.assertEqual(rep["status"], "FAIL")
        self.assertIn("missing_overall_emotion", codes)
        self.assertIn("zone_backtrack", codes)
        self.assertIn("zone_revisit", codes)
        self.assertIn("duplicate_source_span", codes)
        self.assertIn("random_clip_order", codes)

        # Verify check_cut.py fails when linked to this broken plan
        chk = self.run_tool("check_cut", self.clips / "clip_1.mp4", "--deep", "--sequence", p_path, fail=True)
        self.assertEqual(chk["verdict"], "FAIL")
        self.assertEqual(chk["sequence"]["status"], "FAIL")

    def test_anti_weirdness_and_emotional_pacing_reviews(self):
        cat_dir = self.d / "cat_weird"
        fixture = self.d / "pacing"
        fixture.mkdir()
        for name in ["clip_1", "clip_2", "clip_3", "clip_4", "clip_5", "clip_6"]:
            (fixture / (name + ".mp4")).write_bytes((self.clips / ("clip_2.mp4" if name != "clip_1" else "clip_1.mp4")).read_bytes())
        cat_res = self.run_tool("sequence", "catalog", fixture, "--mode", "house-tour", "--out", cat_dir)
        # Uses 5 identical-length shots with lighting whiplash, motion ping-pong, flashy glitch on calm room, flat emotion & skipped clip #3
        plan = {
            "project": "Weird Edit",
            "mode": "house-tour",
            "catalog_file": cat_res["catalog"],
            "overall_emotion": "Warm lived-in home feeling that unfolds steadily.",
            "story_promise": "Move naturally through the home without jarring tricks.",
            "zones_order": ["exterior", "entry", "living", "kitchen", "bedroom", "outdoor"],
            "shots": [
                {"clip_index": 1, "source": "clip_1.mp4", "in_s": 0.0, "out_s": 1.1, "zone": "living", "emotion": "warmth", "why_next": "Open living.", "lighting": "bright-day", "motion": "pan-left"},
                {"clip_index": 2, "source": "clip_2.mp4", "in_s": 0.0, "out_s": 1.1, "zone": "living", "emotion": "warmth", "why_next": "Same room dark.", "lighting": "dark-twilight", "motion": "pan-right", "transition": "rgb-glitch"},
                {"clip_index": 4, "source": "clip_4.mp4", "in_s": 0.0, "out_s": 1.1, "zone": "kitchen", "emotion": "warmth", "why_next": "Next room.", "lighting": "warm-interior", "motion": "steady"},
                {"clip_index": 5, "source": "clip_5.mp4", "in_s": 0.0, "out_s": 1.1, "zone": "bedroom", "emotion": "warmth", "why_next": "Bedroom.", "lighting": "warm-interior", "motion": "steady"},
                {"clip_index": 6, "source": "clip_6.mp4", "in_s": 0.0, "out_s": 1.1, "zone": "outdoor", "emotion": "warmth", "why_next": "Outside.", "lighting": "warm-interior", "motion": "steady"},
            ],
        }
        p_path = self.d / "weird_plan.json"
        p_path.write_text(json.dumps(plan, indent=2), encoding="utf8")
        rep = self.run_tool("sequence", "audit", p_path)
        self.assertEqual(rep["status"], "REVIEW")
        codes = {i["code"] for i in rep["issues"]}
        self.assertIn("lighting_whiplash", codes)
        self.assertIn("motion_pingpong", codes)
        self.assertIn("unmotivated_fx_weirdness", codes)
        self.assertIn("rushed_emotion_hold", codes)
        self.assertIn("robotic_pacing", codes)
        self.assertIn("flat_emotional_arc", codes)
        self.assertIn("unaccounted_catalog_clips", codes)
        # Strict mode refuses REVIEW warnings
        self.run_tool("sequence", "audit", p_path, "--strict", fail=True)

    def test_chronological_and_callback_cap(self):
        plan = {
            "project": "Day in Life",
            "mode": "chronological",
            "overall_emotion": "Quiet morning effort building into earned evening relief.",
            "story_promise": "Follow the day honestly from sunrise to night without scrambling time.",
            "shots": [
                {"clip_index": 1, "source": "d1.mp4", "in_s": 0, "out_s": 2.4, "zone": "morning", "emotion": "arrival", "why_next": "Start of day."},
                {"clip_index": 3, "source": "d3.mp4", "in_s": 0, "out_s": 2.8, "zone": "noon", "emotion": "momentum", "why_next": "Work in progress."},
                {"clip_index": 2, "source": "d2.mp4", "in_s": 0, "out_s": 2.2, "zone": "morning2", "emotion": "breath", "why_next": "Out of order jump."},
                {"clip_index": 1, "source": "d1.mp4", "in_s": 0, "out_s": 2.5, "zone": "morning", "emotion": "reflection", "why_next": "Callback 1.", "callback": True, "callback_reason": "Echo morning light."},
                {"clip_index": 2, "source": "d2.mp4", "in_s": 0, "out_s": 2.5, "zone": "morning2", "emotion": "exhale", "why_next": "Callback 2.", "callback": True, "callback_reason": "Second callback exceeds cap."},
            ],
        }
        p_path = self.d / "chrono_plan.json"
        p_path.write_text(json.dumps(plan, indent=2), encoding="utf8")
        rep = self.run_tool("sequence", "audit", p_path, fail=True)
        codes = {i["code"] for i in rep["issues"]}
        self.assertIn("out_of_order_clip", codes)
        self.assertIn("excessive_callbacks", codes)

    def test_border_safe_whip_and_zoom_have_no_edge_mirroring(self):
        # Create two clips with a bright red marker strictly in the left 12px and right 12px margins;
        # interior is solid dark gray. A mirrored-edge bug reflects the red bar inward past 12px!
        def make_edge_frame(val):
            im = np.full((H, W, 3), val, dtype=np.uint8)
            im[:, :10] = (0, 0, 250)
            im[:, -10:] = (0, 250, 0)
            return im

        encode_bgr(self.d / "edge_a.mp4", [make_edge_frame(60)] * 24)
        encode_bgr(self.d / "edge_b.mp4", [make_edge_frame(90)] * 24)
        self.run_tool("fx", "transition", "edge_a.mp4", "edge_b.mp4", "whip_safe.mp4", "--style", "whip-left", "--duration", "0.4")
        self.run_tool("fx", "transition", "edge_a.mp4", "edge_b.mp4", "zoom_safe.mp4", "--style", "zoom-through", "--duration", "0.4", "--border-safe")
        for out_name in ("whip_safe.mp4", "zoom_safe.mp4"):
            cap = cv.VideoCapture(str(self.d / out_name))
            try:
                count = 0
                while True:
                    ok, fr = cap.read()
                    if not ok:
                        break
                    count += 1
                    # Center 60% of frame must NEVER contain bright reflected red/green edge markers
                    mid = fr[:, int(W * 0.2) : int(W * 0.8)]
                    self.assertLess(int(mid[:, :, 2].max()) - int(mid[:, :, 0].min()), 80, (out_name, count))
                    self.assertLess(int(mid[:, :, 1].max()) - int(mid[:, :, 0].min()), 80, (out_name, count))
                self.assertEqual(count, 48)
            finally:
                cap.release()


if __name__ == "__main__":
    unittest.main()
