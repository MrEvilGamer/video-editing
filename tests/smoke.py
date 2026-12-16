"""End-to-end local checks covering all 19 scripts on synthetic video, audio, LUTs, mattes, sequences and EDLs."""

import csv
import json
import os
import subprocess as sp
import sys
import tempfile
import wave
import xml.etree.ElementTree as ET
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
                raise RuntimeError(f"{tool} failed\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}")
            if tool != "ledger" or args[0] == "show":
                return json.loads(result.stdout)

        def wav(name, x, rate=48000):
            with wave.open(str(d / name), "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(rate)
                f.writeframes(x.astype("<i2").tobytes())

        def make_mp4(name, seq, audio_file="a.wav", fps=30):
            h_f, w_f = seq[0].shape[:2]
            dur_s = len(seq) / fps
            cmd = [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "rawvideo",
                "-s",
                f"{w_f}x{h_f}",
                "-framerate",
                str(fps),
                "-pix_fmt",
                "bgr24",
                "-i",
                "pipe:0",
            ]
            if audio_file:
                cmd += ["-i", audio_file, "-t", f"{dur_s:.6f}"]
            cmd += [
                "-vf",
                (
                    "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
                    "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
                ),
                "-c:v",
                "libx264",
                "-crf",
                "13",
            ]
            if audio_file:
                cmd += ["-c:a", "aac"]
            cmd.append(name)
            sp.run(cmd, cwd=d, input=np.stack(seq).tobytes(), check=True)

        # 1. Audio sync, drift PPM, silence, cue collisions and rational frame math
        rng = np.random.default_rng(7312)
        x = rng.normal(0, 2400, 48000 * 9)
        wav("a.wav", x)
        wav("b.wav", np.r_[np.zeros(5760), x])
        wav("drift.wav", np.interp(np.arange(len(x)) / 1.00012, np.arange(len(x)), x))
        wav("silent.wav", np.zeros_like(x))
        s = call("rhythm", "sync", "a.wav", "b.wav")
        assert s["status"] == "consistent" and abs(s["offset_at_zero_ms"] - 120) < 0.2 and abs(s["drift_ppm"]) < 5, s
        drift = call("rhythm", "sync", "a.wav", "drift.wav", "--window", ".45", "--search", ".1")
        assert abs(drift["drift_ppm"] - 120) < 20, drift
        assert call("rhythm", "sync", "silent.wav", "a.wav")["status"].startswith("inconclusive")
        rows = call(
            "rhythm", "cues", "a.wav", "--csv", "c.csv", "--fps", "30000/1001",
            "--bpm", "100", "--anchor", "1", "--division", "2",
            "--cue", "1.001=one", "--cue", "1.008=two",
        )
        assert rows["manual_collisions"] == {"30": ["one", "two"]}
        with (d / "c.csv").open() as f:
            r = next(r for r in csv.DictReader(f) if r["label"] == "one")
            assert int(r["sample"]) == 48048 and int(r["frame"]) == 30 and float(r["frame_error_ms"]) == 0
        print("[1/13] Audio delay, drift PPM, silence, collision and rational frame timing passed")

        # 2. Single-object time-stop retime curve + rotor pitch-mapped sound
        call(
            "retime", "--fps", 30, "--source-fps", 60, "--source-in", 12,
            "--first", 0, "--brake", 12, "--hold", 30, "--restart", 42, "--free", 60, "--end", 72,
            "--rpm", 75, "--csv", "rotor.csv",
        )
        with (d / "rotor.csv").open() as f:
            curve = list(csv.DictReader(f))
        source = np.array([float(row["source_frame"]) for row in curve])
        assert len(source) == 72 and np.all(np.diff(source) >= 0)
        assert np.all(source[30:43] == 54) and source[-1] == 94
        assert float(curve[42]["phase_degrees"]) == 315
        assert float(curve[60]["speed"]) == 1 and float(curve[32]["speed"]) == 0
        assert curve[35]["open_frame"] == curve[35]["close_frame"]
        rot_wav = call("sound_fx", "rotor", "rotor.wav", "--curve", "rotor.csv", "--fps", 30)
        assert Path(rot_wav["file"]).is_file() and abs(rot_wav["duration"] - 2.4) < 0.05
        print("[2/13] Single-object braking, angular phase and rotor-coupled audio passed")

        # 3. Synthetic moving footage + stabilization + seams + resize + check_cut
        w, h, n = 320, 180, 60
        pattern = cv.GaussianBlur(rng.integers(15, 230, (h + 30, w + 52), dtype=np.uint8), (3, 3), 0)
        pattern = cv.cvtColor(pattern, cv.COLOR_GRAY2BGR)
        offsets = [(14 + i // 3 + int(2.8 * np.sin(i * 1.7)), 14 + int(2.8 * np.cos(i * 2.15))) for i in range(n)]
        seq = [pattern[y : y + h, x : x + w].copy() for x, y in offsets]
        make_mp4("raw.mp4", seq, "a.wav", 30)

        # Second distinct bright blue/warm clip for transitions & portals
        seq_b = []
        for i in range(45):
            f2 = np.zeros((h, w, 3), dtype=np.uint8)
            f2[:, :] = (160, 110 + (i % 30), 40 + (i % 40))
            cv.circle(f2, (60 + i * 4, 90), 26, (240, 240, 255), -1)
            seq_b.append(f2)
        make_mp4("clip_b.mp4", seq_b, "a.wav", 30)

        before = call("motion", "raw.mp4", "--render", "steady.mp4")
        joins = call("seams", "raw.mp4", "--cuts", "14,17,35", "--out", "strips")
        assert [r["cut"] for r in joins["joins"]] == [14, 17, 35]
        assert all((d / "strips" / r["strip"]).is_file() for r in joins["joins"])
        after = call("motion", "steady.mp4")
        shake = lambda z: z["highest_residual_segments"][0]["residual_p95_pct"]
        assert shake(after) < shake(before) * 0.7 and before["constant_zoom"] < 1.1, (before, after)
        call("motion", "raw.mp4", "--cuts", "30", "--render", "bad.mp4", fail=True)
        assert not (d / "bad.mp4").exists()
        call("motion", "raw.mp4", "--max-zoom", 1, "--render", "bad.mp4", fail=True)
        call("resize", "raw.mp4", "larger.mp4", "--first", 8, "--end", 53, "--long-edge", 640, "--detail", 0.2)
        check = call("check_cut", "larger.mp4", "--size", "640x360", "--fps", 30, "--frames", 45, "--audio")
        assert not check["errors"] and not check["review"] and check["verdict"] == "PASS", check
        call("resize", "raw.mp4", "larger.mp4", "--end", 4, "--long-edge", 640, fail=True)
        print("[3/13] Stabilization, seam strips, crop refusal, resize and basic QA passed")

        # 4. Stage.py: similarity props + holdout occlusion AND 8-DOF homography + 4-corner video quad
        ref = 27
        call(
            "rhythm", "cues", "a.wav", "--csv", "listen.csv", "--fps", "30",
            "--cue", "1.5=first", "--cue", "2=second", "--cue", "2.633=lift",
        )
        spec = {
            "first": 0, "reference": ref, "end": n, "items": [],
            "holdout": "occ-{frame}.png", "cue_csv": "listen.csv", "cue_zero_frame": -35,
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
                    "plate": f"{j}.png", "in": ["first", "second"][j], "out": ["lift", 54][j],
                    "track": [[12, 12], [307, 12], [307, 166], [12, 166]],
                    "mask": [[cx - 20, 70], [cx + 20, 70], [cx + 20, 112], [cx - 20, 112]],
                    "pin": [cx, 102],
                }
            )
        (d / "props.json").write_text(json.dumps(spec))
        call("stage", "raw.mp4", "props.json", "props.mp4")
        cap = cv.VideoCapture(str(d / "props.mp4"))
        try:
            for i, (ox, oy) in enumerate(offsets):
                ok, img = cap.read()
                assert ok
                red = img[:, :, 2].astype(int) - img[:, :, 0] > 100
                for j, cx in enumerate((80, 208)):
                    yy, xx = np.where(red[:, :160] if j == 0 else red[:, 160:])
                    expected = 10 + 15 * j <= i < 44 + 10 * j and not (i == 32 and j == 0)
                    if not expected:
                        assert not len(yy), (i, j)
                    else:
                        assert len(yy) > 180 and abs(xx.mean() + 160 * j - cx - offsets[ref][0] + ox) < 1.2
                        assert abs(yy.mean() - 92 - offsets[ref][1] + oy) < 1.2
        finally:
            cap.release()

        # Homography + live 4-corner video screen insert
        hspec = {
            "first": 0, "reference": ref, "end": 40, "mode": "homography",
            "items": [
                {
                    "video": "clip_b.mp4", "in": 4, "out": 36, "blend": "screen", "opacity": 0.9,
                    "fade_in": 3, "fade_out": 3,
                    "track": [[12, 12], [307, 12], [307, 166], [12, 166]],
                    "quad": [[90, 40], [230, 48], [222, 138], [85, 132]],
                }
            ],
        }
        (d / "screen.json").write_text(json.dumps(hspec))
        hres = call("stage", "raw.mp4", "screen.json", "screen_staged.mp4")
        assert hres["modes"] == ["homography"] and Path(hres["file"]).is_file()
        del hspec["mode"]
        hspec["items"][0]["track"] = [[12, 12], [79, 12], [79, 166], [12, 166]]
        (d / "one-edge.json").write_text(json.dumps(hspec))
        call("stage", "raw.mp4", "one-edge.json", "drift.mp4", fail=True)
        assert not (d/"drift.mp4").exists()
        print("[4/13] Planar similarity + holdout occlusion AND 8-DOF homography video quad passed")

        # 5. fx.py: speed ramp with shutter blur, Cut-the-Curve transitions (with impulse sync check!), portal & beat FX
        ramp = call("fx", "ramp", "raw.mp4", "ramped.mp4", "--keyframes", "0:1,15:1,28:3.5,45:0.45,59:1", "--samples", 3)
        assert Path(ramp["file"]).is_file() and ramp["output_frames"] >= 20 and ramp["audio"] == "omitted_variable_speed"

        # Synchronized 1000 Hz impulse test at exact t=1.000s on two 2-second 30fps clips
        t2 = np.arange(48000 * 2) / 48000.0
        imp = np.zeros_like(t2)
        imp[48000 : 48000 + 4800] = np.sin(2 * np.pi * 1000 * t2[:4800]) * 20000
        wav("imp.wav", imp)
        make_mp4("imp_a.mp4", seq, "imp.wav", 30)
        make_mp4("imp_b.mp4", seq_b + seq_b[:15], "imp.wav", 30)

        def find_bursts(mp4_file):
            raw_a = sp.run(
                ["ffmpeg", "-v", "error", "-nostdin", "-i", str(d / mp4_file), "-ac", "1", "-ar", "48000", "-f", "f32le", "pipe:1"],
                check=True,
                stdout=sp.PIPE,
            ).stdout
            sig = np.abs(np.frombuffer(raw_a, "<f4"))
            above = np.where(sig > 0.25)[0]
            starts = []
            for idx_s in above:
                if not starts or idx_s - starts[-1] > 24000:
                    starts.append(int(idx_s))
            return [s / 48000.0 for s in starts]

        for st in ("zoom-through", "whip-left", "rack-focus", "luma-wipe"):
            tr = call("fx", "transition", "imp_a.mp4", "imp_b.mp4", f"tr_{st}.mp4", "--style", st, "--duration", 0.4)
            assert Path(tr["file"]).is_file()
            bursts = find_bursts(f"tr_{st}.mp4")
            assert len(bursts) == 2, (st, bursts)
            expected_b = 2.60 if st == "luma-wipe" else 3.00  # 12f=0.40s overlap for luma-wipe; 0ms shift for hard-seam!
            assert abs(bursts[0] - 1.00) < 0.015 and abs(bursts[1] - expected_b) < 0.015, (st, bursts, expected_b)

        # Edge Case 1: Short-clip luma-wipe at 75% overlap (18f on 24f=0.80s clip A) -> 0 ms audio delay!
        short_a_wav = np.zeros(int(48000 * 0.8), dtype=np.float64)
        short_a_wav[int(0.05 * 48000) : int(0.15 * 48000)] = np.sin(2 * np.pi * 1000 * t2[:4800]) * 20000
        wav("short_a.wav", short_a_wav)
        make_mp4("short_a.mp4", seq[:24], "short_a.wav", 30)
        tr_short = call("fx", "transition", "short_a.mp4", "imp_b.mp4", "tr_luma75.mp4", "--style", "luma-wipe", "--duration", 0.6)
        assert tr_short["total_frames"] == 24 + 60 - 18
        b75 = find_bursts("tr_luma75.mp4")
        assert len(b75) == 2 and abs(b75[1] - 1.20) < 0.015, b75  # 0.80 - 0.60 + 1.00 = 1.20s (0ms drift, NOT 1.44s!)
        call("fx", "transition", "short_a.mp4", "imp_b.mp4", "tr_too_long.mp4", "--style", "luma-wipe", "--duration", 0.9, fail=True)

        # Edge Case 2: One clip without audio preserves the other clip's audio in BOTH input orders with 0 ms drift!
        make_mp4("imp_a_mute.mp4", seq, None, 30)
        make_mp4("imp_b_mute.mp4", seq_b + seq_b[:15], None, 30)
        tr_am = call("fx", "transition", "imp_a.mp4", "imp_b_mute.mp4", "tr_a_only.mp4", "--style", "whip-left", "--duration", 0.4)
        assert tr_am["audio_mode"] == "concat_padded_silence"
        b_am = find_bursts("tr_a_only.mp4")
        assert len(b_am) == 1 and abs(b_am[0] - 1.00) < 0.015, b_am
        tr_bm = call("fx", "transition", "imp_a_mute.mp4", "imp_b.mp4", "tr_b_only.mp4", "--style", "whip-left", "--duration", 0.4)
        assert tr_bm["audio_mode"] == "concat_padded_silence"
        b_bm = find_bursts("tr_b_only.mp4")
        assert len(b_bm) == 1 and abs(b_bm[0] - 3.00) < 0.015, b_bm

        # Portal tracking: strict refusal on featureless uniform gray clip without --static, refusal on short Clip B, success with --static, and synced audio on textured clip
        gray_seq = [np.full((h, w, 3), 128, dtype=np.uint8) for _ in range(36)]
        make_mp4("gray.mp4", gray_seq, "a.wav", 30)
        make_mp4("short_b.mp4", seq_b[:24], "a.wav", 30)
        call(
            "fx", "portal", "gray.mp4", "clip_b.mp4", "portal_fail.mp4",
            "--quad", "90,40;230,45;225,135;85,130", "--zoom-start", 10, "--zoom-frames", 10,
            fail=True,
        )
        # Edge Case 3: Short Clip B (24f) exhausted before portal cut at frame 26 -> refused before rendering!
        call(
            "fx", "portal", "gray.mp4", "short_b.mp4", "portal_short_b.mp4",
            "--quad", "90,40;230,45;225,135;85,130", "--zoom-start", 14, "--zoom-frames", 12, "--static",
            fail=True,
        )
        po_static = call(
            "fx", "portal", "gray.mp4", "clip_b.mp4", "portal_static.mp4",
            "--quad", "90,40;230,45;225,135;85,130", "--zoom-start", 10, "--zoom-frames", 10, "--static",
        )
        assert po_static["tracked"] is False and po_static["audio_mode"] == "concat_edge_fade"
        po = call(
            "fx", "portal", "raw.mp4", "clip_b.mp4", "portal.mp4",
            "--quad", "90,40;230,45;225,135;85,130", "--zoom-start", 14, "--zoom-frames", 12,
        )
        assert Path(po["file"]).is_file() and po["portal_cut_frame"] == 26 and po["tracked"] is True
        assert po["feature_count"] >= 14 and po["minimum_inlier_fraction"] >= 0.4 and po["audio_mode"] == "concat_edge_fade"

        bt = call("fx", "beat", "raw.mp4", "beat_pulse.mp4", "--at", "10,25,40", "--mode", "slam", "--max-slams", 3)
        assert Path(bt["file"]).is_file()
        call("fx", "beat", "raw.mp4", "too_many.mp4", "--at", "5,15,25,35", "--mode", "slam", "--max-slams", 3, fail=True)
        print("[5/13] Speed ramps, 0ms-sync transitions (incl. 75% luma & single-audio), strict portal & slam cap passed")

        # 6. grade.py: synthetic 3D .cube LUT + optical film halation + bloom + grain + split A/B
        lut_lines = ["TITLE \"WarmTest\"", "LUT_3D_SIZE 2"]
        for bi in (0, 1):
            for gi in (0, 1):
                for ri in (0, 1):
                    lut_lines.append(f"{min(1.0, ri * 1.0):.4f} {gi * 0.92:.4f} {bi * 0.80:.4f}")
        (d / "warm.cube").write_text("\n".join(lut_lines))
        gr = call(
            "grade", "clip_b.mp4", "graded_ab.mp4",
            "--look", "kodak-warm", "--lut", "warm.cube", "--lut-strength", 0.75,
            "--halation", 0.4, "--bloom", 0.25, "--grain", 0.2, "--vignette", 0.25, "--split",
        )
        assert Path(gr["file"]).is_file() and gr["split_ab"] is True
        print("[6/13] 3D .cube LUT trilinear grading, optical halation, grain and A/B split passed")

        # 7. sound_fx.py: procedural SFX synth (subdrop low-end check) + auto-ducking mixer + 2-pass loudnorm
        sub = call("sound_fx", "synth", "sub.wav", "--kind", "subdrop", "--duration", 0.9, "--freq", 85)
        assert sub["sub_vs_full_db"] > -6.0, sub  # Real sub-bass energy verified!
        call("sound_fx", "synth", "whoosh.wav", "--kind", "whoosh", "--duration", 0.4)
        call("sound_fx", "synth", "bed.wav", "--kind", "drone", "--duration", 4.0, "--freq", 110)
        # Synthesize a 4s spoken-like voice burst with quiet gap in middle
        t4 = np.arange(48000 * 4) / 48000.0
        vo = np.sin(2 * np.pi * 220 * t4) * 14000
        vo[48000:96000] = 0  # 1s pause in middle
        wav("vo.wav", vo)
        mix_spec = {
            "fps": 30, "duration": 4.0, "dialogue": "vo.wav", "music": "bed.wav",
            "music_gain": 0.2, "auto_duck": True, "duck_db": -12.0,
            "target_lufs": -14.0, "target_peak": -1.0,
            "sfx": [
                {"at": 0.0, "file": "sub.wav", "gain": 0.45},
                {"at": 1.5, "pre_frames": 2, "kind": "whoosh", "duration": 0.35, "gain": 0.35},
            ],
        }
        (d / "mix.json").write_text(json.dumps(mix_spec))
        mx = call("sound_fx", "mix", "mix.json", "master.wav")
        assert Path(mx["file"]).is_file() and mx["auto_ducked"] is True
        assert abs(mx["measured"]["LUFS"] - (-14.0)) < 2.2 and mx["measured"]["dBTP"] <= -0.5, mx
        print("[7/13] Procedural SFX synth, sub-bass audit, auto-ducking mix and 2-pass loudnorm passed")

        # 8. analyze_ref.py: forensic reference deconstructor
        ref_seq = seq[:25] + seq_b[:25] + seq[25:50]
        make_mp4("ref_sample.mp4", ref_seq, "a.wav", 30)
        bp = call("analyze_ref", "ref_sample.mp4", "--out", "ref_out", "--sample-fps", 2)
        assert bp["pacing"]["hard_cuts"] >= 2 and len(bp["color"]["palette"]) == 5
        assert (d / "ref_out" / "blueprint.json").is_file()
        assert (d / "ref_out" / "cuts-strip.jpg").is_file()
        assert (d / "ref_out" / "audio-profile.png").is_file()
        print("[8/13] Forensic style-clone deconstructor (cuts, palette, sheets, spectrogram) passed")

        # 9. reframe.py: smart subject-tracked reframing (crop, blur-pad, compare)
        rf1 = call("reframe", "clip_b.mp4", "vert_crop.mp4", "--aspect", "9:16", "--mode", "crop", "--height", 320)
        assert rf1["output_size"] == [180, 320]
        rf2 = call("reframe", "clip_b.mp4", "vert_cmp.mp4", "--aspect", "9:16", "--mode", "compare", "--height", 320)
        assert rf2["output_size"] == [360, 320]
        print("[9/13] Subject-tracked smart reframing (crop + blur-pad compare) passed")

        # 10. cut_plan.py + export_nle.py: silence tightening, word remapping, assembly & FCPXML/OTIO export
        # 4s clip where seconds 1.2..2.8 are dead silent
        t_talk = np.arange(48000 * 4) / 48000.0
        talk_a = (np.sin(2 * np.pi * 240 * t_talk) * 12000).astype(np.float64)
        talk_a[int(1.2 * 48000) : int(2.8 * 48000)] = 0.0
        wav("talk.wav", talk_a)
        make_mp4("talk.mp4", seq + seq, "talk.wav", 30)
        words_in = [
            {"word": "Hello", "start": 0.2, "end": 0.6},
            {"word": "world", "start": 0.65, "end": 1.1},
            {"word": "watch", "start": 2.9, "end": 3.25},
            {"word": "this", "start": 3.3, "end": 3.7},
        ]
        (d / "words.json").write_text(json.dumps(words_in))
        cp = call(
            "cut_plan", "talk.mp4", "--preset", "reel", "--words", "words.json",
            "--edl", "edl.json", "--out-words", "words_out.json", "--assemble", "tight.mp4",
        )
        assert cp["segments"] == 2 and cp["time_saved_s"] > 0.8 and Path(cp["assembled"]).is_file(), cp
        remapped = json.loads((d / "words_out.json").read_text())
        assert len(remapped) == 4 and remapped[2]["start"] < 2.2, remapped

        # Mixed-rate cue refusal by default + exact conversion with --resample-cues (integer & fractional)
        call("rhythm", "cues", "a.wav", "--csv", "cues24.csv", "--fps", "24", "--cue", "1.0=sec_one")
        call("rhythm", "cues", "a.wav", "--csv", "cues30.csv", "--fps", "30", "--cue", "1.0=sec_one")
        call(
            "export_nle", "edl.json", "--cues", "cues24.csv", "--fcpxml", "bad_rate.fcpxml", fail=True
        )
        exp_res = call(
            "export_nle", "edl.json", "--cues", "cues24.csv", "--resample-cues", "--music", "bed.wav",
            "--name", "Smoke Edit", "--fcpxml", "edit.fcpxml", "--otio", "edit.otio",
        )
        assert exp_res["cues_resampled"] is True
        root_xml = ET.parse(exp_res["fcpxml"]).getroot()
        assert root_xml.tag == "fcpxml" and root_xml.attrib["version"] == "1.10"
        mk_el = root_xml.find(".//marker")
        assert mk_el is not None and mk_el.attrib["value"] == "sec_one"
        # First segment starts at in_frame; marker at 1.0s on 30fps must be at (in_frame + 30) / 30 s, NOT +24!
        edl_data = json.loads((d / "edl.json").read_text())
        in0 = edl_data["segments"][0]["in_frame"]
        from fractions import Fraction
        mk_start = Fraction(mk_el.attrib["start"].rstrip("s"))
        assert mk_start == Fraction(in0 + 30, 30), (mk_start, in0)

        # Verify OTIO Clip.2 official schema (media_references dict + active_media_reference_key, NO singular media_reference)
        otio_doc = json.loads(Path(exp_res["otio"]).read_text())
        assert otio_doc["OTIO_SCHEMA"] == "Timeline.1" and len(otio_doc["tracks"]["children"]) == 3
        first_clip = otio_doc["tracks"]["children"][0]["children"][0]
        assert first_clip["OTIO_SCHEMA"] == "Clip.2"
        assert "media_references" in first_clip and "media_reference" not in first_clip
        assert first_clip["active_media_reference_key"] == "DEFAULT_MEDIA"
        # Also test fractional rates (24000/1001 cues -> 30000/1001 EDL)
        call("rhythm", "cues", "a.wav", "--csv", "cues23976.csv", "--fps", "24000/1001", "--cue", "1.001=frac_one")
        edl_frac = dict(edl_data, fps="30000/1001")
        (d / "edl_frac.json").write_text(json.dumps(edl_frac))
        exp_frac = call(
            "export_nle", "edl_frac.json", "--cues", "cues23976.csv", "--resample-cues",
            "--fcpxml", "frac.fcpxml", "--otio", "frac.otio",
        )
        frac_xml = ET.parse(exp_frac["fcpxml"]).getroot()
        fmk = frac_xml.find(".//marker")
        assert fmk is not None and Fraction(fmk.attrib["start"].rstrip("s")) == Fraction((in0 + 30) * 1001, 30000), fmk.attrib
        # If official opentimelineio is installed, round-trip read both OTIO files!
        try:
            import opentimelineio as otio_lib

            tl = otio_lib.adapters.read_from_file(exp_res["otio"])
            assert tl.name == "Smoke Edit" and len(tl.tracks) == 3
            assert tl.tracks[0][0].media_reference.target_url.startswith("file://")
            assert len(tl.tracks[0][0].markers) == 1
            tl_f = otio_lib.adapters.read_from_file(exp_frac["otio"])
            assert len(tl_f.tracks) == 2
        except ImportError:
            pass
        print("[10/13] Dual silence+RMS cut planner, mixed-rate markers, FCPXML 1.10 & OTIO Clip.2 passed")

        # 11. captions.py: ASS karaoke burn-in + Text-Behind-Subject compositing
        cap_ass = call(
            "captions", "ass", "words_out.json", "--video", "tight.mp4",
            "--style", "karaoke", "--ass", "subs.ass", "--burn", "tight_sub.mp4",
        )
        assert Path(cap_ass["ass"]).is_file() and Path(cap_ass["burned"]).is_file()
        # Text-behind-subject using synthetic centered subject holdout matte
        for i in range(45):
            m = np.zeros((h, w), dtype=np.uint8)
            cv.circle(m, (w // 2, h // 2), 34, 255, -1)
            cv.imwrite(str(d / f"fg-{i:06d}.png"), m)
        beh = call(
            "captions", "behind", "clip_b.mp4", "behind.mp4",
            "--text", "EPIC", "--holdout", "fg-{frame}.png", "--y", 0.48, "--scale", 0.30,
        )
        assert Path(beh["file"]).is_file() and beh["mean_letter_visibility"] is not None
        print("[11/13] Kinetic ASS karaoke burn-in and Text-Behind-Subject compositing passed")

        # 12. check_cut.py --deep --inspect + private ledger separation
        bad_seq = [f.copy() for f in seq[:45]]
        bad_seq[15][:] = 255  # 1-frame white flash glitch!
        for k in range(30, 35):
            bad_seq[k][:] = 0  # black interval!
        make_mp4("flawed.mp4", bad_seq, "talk.wav", 30)
        deep = call("check_cut", "flawed.mp4", "--deep", "--inspect", "0.2:1.2", "--out", "qa_pkt")
        assert deep["verdict"] == "PASS_WITH_WARNINGS"
        assert len(deep["deep"]["flash_frames"]) >= 1 and len(deep["deep"]["black_frames"]) >= 1, deep["deep"]
        assert Path(deep["inspect_packet"]["contact_sheet"]).is_file()
        assert Path(deep["inspect_packet"]["waveform"]).is_file()

        add = ["add", "--project", "fixture", "--version", "A", "--note", "pass", "--next", "repeat"]
        call("ledger", *add, "--kind", "approved", fail=True)
        call("ledger", *add, "--kind", "approved", "--confirmed")
        call("ledger", *add, "--kind", "candidate")
        mem = call("ledger", "show", "--limit", "1")
        assert mem["last_approved"]["kind"] == "approved" and mem["recent"][0]["kind"] == "candidate"
        print("[12/13] 4-layer deep QA (flash/black/inspect packet) and private ledger separation passed")
        sp.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
               cwd=ROOT, check=True)
        print("[13/13] Encoded stabilization, attachment and 1-by-1 sequence regression checks passed")
        print("ALL 13 END-TO-END SUITES PASSED!")


if __name__ == "__main__":
    main()
