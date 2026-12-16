import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from revision import compare


class RevisionTest(unittest.TestCase):
    def plans(self, before, after):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        files = []
        for name, rows, rate in (("a", before, 24), ("b", after, 30)):
            shots = [dict(source=p, in_s=a, out_s=b, start=x, stop=y, graphic_family=g)
                     for p, a, b, x, y, g in rows]
            path = Path(td.name) / (name + ".json")
            path.write_text(json.dumps(dict(timeline_fps=rate, shots=shots)), encoding="utf8")
            files.append(path)
        return compare(*files)

    def test_union_and_mixed_rates(self):
        out = self.plans([("x", 0, 3, 0, 24, ""), ("x", 1, 4, 24, 48, "")],
                         [("x", 0, 5, 0, 31, "hero"), ("x", 2, 7, 31, 60, "hero")])
        self.assertEqual(out["source_overlap_percent"], 60)
        self.assertEqual(out["same_time_within_one_frame"], [31])
        self.assertEqual(out["repeated_graphics"], [["hero", 0, 60]])
        self.assertEqual(out["longest_same_source_order"]["shots"], 2)

    def test_same_basename(self):
        out = self.plans([("a/x", 0, 1, 0, 24, "")], [("b/x", 0, 1, 0, 30, "")])
        self.assertEqual(out["source_overlap_percent"], 0)
        self.assertEqual(out["longest_same_source_order"]["shots"], 0)

    def test_discontinuous(self):
        with self.assertRaises(ValueError):
            self.plans([("x", 0, 1, 0, 24, "")], [("x", 0, 1, 1, 30, "")])


if __name__ == "__main__":
    unittest.main()
