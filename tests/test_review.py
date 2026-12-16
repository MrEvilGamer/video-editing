"""Review and reference regressions. Uses metadata and memory only, with no video encoder."""

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import analyze_ref
import sequence


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.catalog = self.root / "catalog.json"
        self.rows = [
            dict(clip_index=i, source=f"{folder}/take.mov", filename="take.mov", duration_s=9,
                 lighting="balanced", motion="steady")
            for i, folder in enumerate(("A", "B"), 1)
        ]
        self.catalog.write_text(json.dumps({"clips": self.rows}), encoding="utf8")
        self.plan = dict(
            mode="narrative", catalog_file="catalog.json",
            overall_emotion="Curiosity gives way to warmth.",
            story_promise="Return home as the lights come on.",
            shots=[dict(clip_index=1, source="A/take.mov", zone="entry", emotion="arrival",
                        in_s=2, out_s=6, why_next="Follow the presenter inside.")],
            unused_clips=[dict(clip_index=2, reason="Door hidden by wall.")],
            reviews=[
                dict(clip_index=1, coverage="ranges", ranges_s=[[1, 4], [4, 7]], observation="Clear view of hinge."),
                dict(clip_index=2, coverage="samples", observation="Obstructed angle."),
            ],
        )

    def audit(self, required=True):
        path = self.root / "plan.json"
        path.write_text(json.dumps(self.plan), encoding="utf8")
        return sequence.audit_plan(path, require_review=required)

    def codes(self):
        return {i["code"] for i in self.audit()["issues"]}

    def test_retimed_uses_record_time_and_raw_coverage(self):
        self.plan["timeline_fps"] = "30000/1001"
        self.plan["shots"][0].update(start=50, stop=80)
        self.assertEqual(self.audit()["total_duration_s"], 1.001)
        self.plan["reviews"][0]["ranges_s"] = [[2, 3.01]]
        self.assertIn("unseen_selection", self.codes())

    def test_invalid_timeline_coordinates_fail(self):
        self.plan["timeline_fps"] = "30/0"
        self.assertIn("invalid_timeline_rate", self.codes())
        self.plan["timeline_fps"] = "24"
        self.plan["shots"][0].update(start=49, stop=47)
        self.assertIn("invalid_record_span", self.codes())

    def test_adjacent_ranges_and_legacy_plan(self):
        self.assertEqual(self.audit()["status"], "PASS")
        self.assertEqual(self.audit()["logged_review"], {"samples": 1, "ranges": 1, "full": 0})
        self.plan.pop("reviews")
        self.assertEqual(self.audit(False)["status"], "PASS")
        self.assertIsNone(self.audit(False)["logged_review"])
        self.assertIn("missing_review_data", self.codes())

    def test_sampled_selection_gap_and_pending_review(self):
        first, second = self.plan["reviews"]
        first["ranges_s"] = [[1, 4], [4.2, 7]]
        self.assertIn("unseen_selection", self.codes())
        first.update(coverage="samples", ranges_s=[])
        self.assertIn("unseen_selection", self.codes())
        first["coverage"] = "full"
        self.assertEqual(self.audit()["status"], "PASS")
        second["coverage"] = "pending"
        self.assertIn("unreviewed_clip", self.codes())
        self.plan["reviews"].pop()
        self.assertIn("missing_clip_review", self.codes())

    def test_invalid_review_intervals_and_ids(self):
        for invalid in ([], [[0, 10]], [[6, 2]], [[-1, 5]], [[2, "7"]], [[0, float("nan")]]):
            with self.subTest(invalid=invalid):
                self.plan["reviews"][0]["ranges_s"] = invalid
                self.assertIn("invalid_review_ranges", self.codes())
        self.plan["reviews"][1]["clip_index"] = 1
        self.assertIn("invalid_review_index", self.codes())

    def test_full_does_not_cover_nonexistent_footage(self):
        self.plan["reviews"][0].update(coverage="full", ranges_s=[])
        self.plan["shots"][0]["out_s"] = 9.1
        self.assertIn("span_exceeds_source", self.codes())
        self.plan["shots"][0]["clip_index"] = 1.8
        with self.assertRaisesRegex(ValueError, "clip_index"):
            self.audit()

    def test_new_catalog_starts_unreviewed_across_multiple_pages(self):
        out = self.root / "inventory"
        items = [self.root / f"cam{i}" / "take.mov" for i in range(17)]
        args = ["sequence.py", "catalog", "shoot", "--recursive", "--out", str(out)]
        def samples(*_):
            return dict(thumbs=[np.zeros((80, 45, 3), np.uint8)] * 3, sample_frames=[3, 10, 17],
                        lighting="balanced", motion="steady")

        with (
            patch.object(sys, "argv", args),
            patch.object(sequence, "collect_clips", return_value=items),
            patch.object(sequence, "probe", side_effect=lambda p: (p, {"streams": []})),
            patch.object(sequence, "video", return_value=({"width": 90, "height": 160}, 10)),
            patch.object(sequence, "timing", return_value={"frames": 20}),
            patch.object(sequence, "sample_clip_visuals", samples),
            patch.object(sequence.cv, "imencode", return_value=(True, np.array([], dtype=np.uint8))),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            sequence.main()
        cat = json.loads((out / "catalog.json").read_text(encoding="utf8"))
        template = json.loads((out / "plan.template.json").read_text(encoding="utf8"))
        self.assertEqual(len(cat["contact_sheets"]), 2)
        self.assertEqual(len(template["reviews"]), 17)
        self.assertTrue(all(r["coverage"] == "pending" for r in template["reviews"]))

    def test_same_filename_different_camera_and_missing_catalog(self):
        self.plan["unused_clips"] = []
        self.assertIn("unaccounted_catalog_clips", self.codes())
        self.plan["unused_clips"] = [dict(source="take.mov", reason="Bad focus")]
        self.assertIn("catalog_identity", self.codes())
        self.plan["unused_clips"][0]["source"] = "B/take.mov"
        self.assertEqual(self.audit()["status"], "PASS")
        self.plan["shots"][0]["source"] = "B/take.mov"
        self.assertIn("catalog_identity", self.codes())
        self.plan["catalog_file"] = "missing.json"
        self.assertIn("missing_catalog", self.codes())

    def test_contradictory_skip_and_distinct_sources(self):
        self.plan["unused_clips"][0]["clip_index"] = 1
        self.assertIn("conflicting_disposition", self.codes())
        self.plan["unused_clips"] = []
        self.plan["shots"].append(dict(self.plan["shots"][0], clip_index=2, source="B/take.mov"))
        self.plan["reviews"][1]["coverage"] = "full"
        self.assertNotIn("duplicate_source_span", self.codes())
        self.plan["shots"][1].update(clip_index=1, source="take.mov")
        self.assertIn("duplicate_source_span", self.codes())

    def test_nested_cameras_natural_order_without_media(self):
        for folder in ("cam10", "cam2"):
            d = self.root / folder
            d.mkdir()
            (d / "item.stub").touch()
        with patch.object(sequence, "VIDEO_EXTS", {".stub"}):
            with self.assertRaises(ValueError):
                sequence.collect_clips([self.root])
            found = sequence.collect_clips([self.root, self.root / "cam2"], recursive=True)
            self.assertEqual([p.parent.name for p in found], ["cam2", "cam10"])

    def test_portrait_tile_preserves_shape(self):
        tile = sequence.fit_tile(np.full((320, 180, 3), 255, np.uint8), 240, 240)
        self.assertEqual(np.count_nonzero(tile[120, :, 0] > 100), 135)
        self.assertEqual(np.count_nonzero(tile[:, 120, 0] > 100), 240)

    def reference(self, *options):
        out = self.root / "evidence"
        # Alternate hues so the cut candidates exceed both old fixed list limits.
        def pixels(*args):
            for i in range(731):
                yield i, np.full((80, 64, 3), (0, 250, 0) if (i // 5) % 2 else (0, 0, 220), np.uint8)

        args = ["analyze_ref.py", "reference", "--sample-fps", "2", "--out", str(out), *options]
        with (
            patch.object(sys, "argv", args),
            patch.object(analyze_ref, "probe", return_value=(Path("reference"), {"streams": []})),
            patch.object(analyze_ref, "video", return_value=({"width": 64, "height": 80}, 10)),
            patch.object(analyze_ref, "frames", pixels),
            patch.object(analyze_ref, "dominant_palette", return_value=([], {})),
            patch.object(analyze_ref.cv, "imencode", return_value=(True, np.array([], dtype=np.uint8))),
            patch.object(analyze_ref.sp, "run", side_effect=AssertionError("Unexpected external process")),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            analyze_ref.main()
        return json.loads((out / "blueprint.json").read_text(encoding="utf8"))

    def test_reference_includes_ending_palette_and_all_cut_pages(self):
        bp = self.reference("--full")
        self.assertFalse(bp["coverage"]["truncated"])
        self.assertEqual(bp["aspect"], "4:5")
        self.assertEqual(bp["coverage"]["sample_frames"][-1], 730)
        self.assertEqual(bp["coverage"]["palette_frames"][-1], 730)
        self.assertEqual(len(bp["evidence"]["contact_sheets"]), 8)
        self.assertEqual(bp["pacing"]["hard_cuts"], 146)
        self.assertEqual(len(bp["pacing"]["cut_timestamps_s"]), 146)
        self.assertEqual(len(bp["evidence"]["cuts_strips"]), 8)

    def test_reference_preview_declares_truncation_and_off_grid_last_frame(self):
        bp = self.reference("--max-seconds", "2.4")
        self.assertTrue(bp["coverage"]["truncated"])
        self.assertEqual(bp["coverage"]["decoded_frames_analyzed"], 24)
        self.assertEqual(bp["coverage"]["sample_frames"], [0, 5, 10, 15, 20, 23])


if __name__ == "__main__":
    unittest.main()
