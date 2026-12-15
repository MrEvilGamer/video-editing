"""End-to-end local checks using synthetic video, moving markers and a known audio delay."""

import csv
import json
import os
import subprocess as sp
import sys
import tempfile
import wave
from pathlib import Path

import cv2 as cv
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as scratch:
        d = Path(scratch)

        def call(tool, *args, fail=False):
            cmd = [sys.executable, str(ROOT / "scripts" / (tool + ".py")), *map(str, args)]
            result = sp.run(
                cmd,
                check=False,
                cwd=d,
                capture_output=True,
                text=True,
                env=dict(os.environ, VIDEO_EDITING_LOG=str(d / "history.jsonl")),
            )
            if fail:
                assert result.returncode != 0, cmd
                return
            if result.returncode:
                raise RuntimeError(f"{tool} failed\n{result.stderr}")
            if tool != "ledger" or args[0] == "show":
                return json.loads(result.stdout)

        def wav(name, x):
            with wave.open(str(d / name), "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(48000)
                f.writeframes(x.astype("<i2").tobytes())

        rng = np.random.default_rng(7312)
        x = rng.normal(0, 2400, 48000 * 9)
        wav("a.wav", x)
        wav("b.wav", np.r_[np.zeros(5760), x])
        wav("drift.wav", np.interp(np.arange(len(x)) / 1.00012, np.arange(len(x)), x))
        wav("silent.wav", np.zeros_like(x))
        s = call("rhythm", "sync", "a.wav", "b.wav")
        assert (
            s["status"] == "consistent"
            and abs(s["offset_at_zero_ms"] - 120) < 0.2
            and abs(s["drift_ppm"]) < 5
        ), s
        drift = call("rhythm", "sync", "a.wav", "drift.wav", "--window", ".45", "--search", ".1")
        assert abs(drift["drift_ppm"] - 120) < 20, drift
        assert call("rhythm", "sync", "silent.wav", "a.wav")["status"].startswith("inconclusive")
        rows = call(
            "rhythm",
            "cues",
            "a.wav",
            "--csv",
            "c.csv",
            "--fps",
            "30000/1001",
            "--bpm",
            "100",
            "--anchor",
            "1",
            "--division",
            "2",
            "--cue",
            "1.001=one",
            "--cue",
            "1.008=two",
        )
        assert rows["manual_collisions"] == {"30": ["one", "two"]}
        with (d / "c.csv").open() as f:
            r = next(r for r in csv.DictReader(f) if r["label"] == "one")
            assert (
                int(r["sample"]) == 48048
                and int(r["frame"]) == 30
                and float(r["frame_error_ms"]) == 0
            )
        print("Audio delay, silence, collision, sample and rational frame timing passed")
        call(
            "retime",
            "--fps",
            30,
            "--source-fps",
            60,
            "--source-in",
            12,
            "--first",
            0,
            "--brake",
            12,
            "--hold",
            30,
            "--restart",
            42,
            "--free",
            60,
            "--end",
            72,
            "--rpm",
            75,
            "--csv",
            "rotor.csv",
        )
        with (d / "rotor.csv").open() as f:
            curve = list(csv.DictReader(f))
        source = np.array([float(row["source_frame"]) for row in curve])
        assert len(source) == 72 and np.all(np.diff(source) >= 0)
        assert np.all(source[30:43] == 54) and source[-1] == 94
        assert float(curve[42]["phase_degrees"]) == 315
        assert float(curve[60]["speed"]) == 1 and float(curve[32]["speed"]) == 0
        assert curve[35]["open_frame"] == curve[35]["close_frame"]
        print("Single-object braking, true hold, angular phase and restart passed")
        w, h, n = 320, 180, 60
        pattern = cv.GaussianBlur(
            rng.integers(15, 230, (h + 30, w + 52), dtype=np.uint8), (3, 3), 0
        )
        pattern = cv.cvtColor(pattern, cv.COLOR_GRAY2BGR)
        offsets = [
            (14 + i // 3 + int(2.8 * np.sin(i * 1.7)), 14 + int(2.8 * np.cos(i * 2.15)))
            for i in range(n)
        ]
        seq = [pattern[y : y + h, x : x + w].copy() for x, y in offsets]
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "rawvideo",
                "-s",
                "320x180",
                "-framerate",
                "30",
                "-pix_fmt",
                "bgr24",
                "-i",
                "pipe:0",
                "-i",
                "a.wav",
                "-t",
                "2",
                "-vf",
                (
                    "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
                    "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
                ),
                "-c:v",
                "libx264",
                "-crf",
                "13",
                "-c:a",
                "aac",
                "raw.mp4",
            ],
            cwd=d,
            input=np.stack(seq).tobytes(),
            check=True,
        )
        before = call("motion", "raw.mp4", "--render", "steady.mp4")
        joins = call("seams", "raw.mp4", "--cuts", "14,17,35", "--out", "strips")
        assert [r["cut"] for r in joins["joins"]] == [14, 17, 35]
        assert all((d / "strips" / r["strip"]).is_file() for r in joins["joins"])
        after = call("motion", "steady.mp4")

        def shake(z):
            return z["highest_residual_segments"][0]["residual_p95_pct"]

        assert shake(after) < shake(before) * 0.7 and before["constant_zoom"] < 1.1, (before, after)
        call("motion", "raw.mp4", "--cuts", "30", "--render", "bad.mp4", fail=True)
        assert not (d / "bad.mp4").exists()
        call("motion", "raw.mp4", "--max-zoom", 1, "--render", "bad.mp4", fail=True)
        call(
            "resize",
            "raw.mp4",
            "larger.mp4",
            "--first",
            8,
            "--end",
            53,
            "--long-edge",
            640,
            "--detail",
            0.2,
        )
        check = call(
            "check_cut", "larger.mp4", "--size", "640x360", "--fps", 30, "--frames", 45, "--audio"
        )
        assert not check["errors"] and not check["review"], check
        call("resize", "raw.mp4", "larger.mp4", "--end", 4, "--long-edge", 640, fail=True)
        call("check_cut", "larger.mp4", "--frames", 45)
        print(
            "Stabilization, cut and crop refusal, resize, sound, metadata and overwrite protection passed"
        )
        ref = 27
        call(
            "rhythm",
            "cues",
            "a.wav",
            "--csv",
            "listen.csv",
            "--fps",
            "30",
            "--cue",
            "1.5=first",
            "--cue",
            "2=second",
            "--cue",
            "2.633=lift",
        )
        spec = {
            "first": 0,
            "reference": ref,
            "end": n,
            "items": [],
            "holdout": "occ-{frame}.png",
            "cue_csv": "listen.csv",
            "cue_zero_frame": -35,
        }
        for i in range(n):
            occ = np.zeros((h, w), np.uint8)
            if i == 32:
                occ[:, :160] = 255
            assert cv.imwrite(str(d / f"occ-{i:06d}.png"), occ)
        for j, cx in enumerate((80, 208)):
            plate = np.zeros((h, w, 4), np.uint8)
            cv.circle(plate, (cx, 92), 10, (0, 0, 245, 255), -1)
            assert cv.imwrite(str(d / f"{j}.png"), plate)
            spec["items"].append(
                {
                    "plate": f"{j}.png",
                    "in": ["first", "second"][j],
                    "out": ["lift", 54][j],
                    "track": [[12, 12], [307, 12], [307, 166], [12, 166]],
                    "mask": [[cx - 20, 70], [cx + 20, 70], [cx + 20, 112], [cx - 20, 112]],
                }
            )
        (d / "props.json").write_text(json.dumps(spec))
        call("stage", "raw.mp4", "props.json", "props.mp4")
        cap = cv.VideoCapture(str(d / "props.mp4"))
        try:
            for i, (x, y) in enumerate(offsets):
                ok, img = cap.read()
                assert ok
                red = img[:, :, 2].astype(int) - img[:, :, 0] > 100
                for j, cx in enumerate((80, 208)):
                    yy, xx = np.where(red[:, :160] if j == 0 else red[:, 160:])
                    expected = 10 + 15 * j <= i < 44 + 10 * j and not (i == 32 and j == 0)
                    if not expected:
                        assert not len(yy), (i, j)
                    else:
                        assert (
                            len(yy) > 180
                            and abs(xx.mean() + 160 * j - cx - offsets[ref][0] + x) < 1.2
                        ), (i, j)
                        assert abs(yy.mean() - 92 - offsets[ref][1] + y) < 1.2, (i, j)
        finally:
            cap.release()
        print("Two timed layers, separate exits, camera tracking and foreground occlusion passed")
        add = [
            "add",
            "--project",
            "fixture",
            "--version",
            "A",
            "--note",
            "pass",
            "--next",
            "repeat",
        ]
        call("ledger", *add, "--kind", "approved", fail=True)
        call("ledger", *add, "--kind", "approved", "--confirmed")
        call("ledger", *add, "--kind", "candidate")
        mem = call("ledger", "show", "--limit", "1")
        assert (
            mem["last_approved"]["kind"] == "approved" and mem["recent"][0]["kind"] == "candidate"
        )
        print("Private history and approval separation passed")


if __name__ == "__main__":
    main()
