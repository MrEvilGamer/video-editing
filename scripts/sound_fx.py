"""Offline procedural SFX synthesizer, speed-mapped rotor sound, auto-ducking mixer and two-pass loudnorm."""

import argparse
import csv
import re
import subprocess as sp
import tempfile
from fractions import Fraction
from pathlib import Path

from media import cli, decode_audio_f32, json, np, write_wav_i16
from scipy.signal import butter, lfilter, sosfilt

SR = 48000


def pan_stereo(mono, pan=0.0):
    """Constant-power stereo panning, pan in [-1, 1]."""
    p = float(np.clip(pan, -1.0, 1.0))
    theta = (p + 1.0) * (np.pi * 0.25)
    return np.column_stack([mono * np.cos(theta), mono * np.sin(theta)])


def normalize_peak(x, target_db=-3.0):
    peak = float(np.max(np.abs(x)))
    if peak < 1e-9:
        return x
    return x * (10.0 ** (target_db / 20.0)) / peak


def lowpass_1pole(x, cutoffs):
    out = np.empty_like(x)
    y = 0.0
    for i in range(len(x)):
        y += cutoffs[i] * (x[i] - y)
        out[i] = y
    return out


def synth_sfx(kind, dur, freq=85.0, pan=0.0, seed=1):
    rng = np.random.default_rng(int(seed))
    n = max(int(round(dur * SR)), 256)
    t = np.arange(n, dtype=np.float64) / SR
    u = t / max(dur, 1e-6)

    if kind == "whoosh":
        noise = rng.normal(0.0, 1.0, n)
        env = np.sin(np.pi * np.power(u, 0.72)) ** 2
        cut = 0.025 + 0.34 * np.sin(np.pi * u) ** 1.4
        body = lowpass_1pole(noise, cut) * env
        # Subtle stereo sweep across the whoosh
        sweep_pan = np.clip(pan + np.linspace(-0.45, 0.45, n), -1.0, 1.0)
        th = (sweep_pan + 1.0) * (np.pi * 0.25)
        st = np.column_stack([body * np.cos(th), body * np.sin(th)])
    elif kind == "riser":
        noise = rng.normal(0.0, 1.0, n)
        f_inst = np.maximum(40.0, freq) * np.power(8.0, u**1.7)
        ph = 2.0 * np.pi * np.cumsum(f_inst) / SR
        tone = 0.55 * np.sin(ph) + 0.25 * np.sin(2.0 * ph + 0.4)
        air = lowpass_1pole(noise, 0.015 + 0.42 * (u**2)) * 0.7
        env = np.power(u, 1.8) * np.minimum(1.0, (1.0 - u) * 35.0)
        left = (tone + air) * env
        right = (0.55 * np.sin(ph * 1.004) + 0.25 * np.sin(2.0 * ph * 0.997) + lowpass_1pole(rng.normal(0, 1, n), 0.015 + 0.42 * (u**2)) * 0.7) * env
        st = np.column_stack([left, right])
    elif kind == "subdrop":
        f0 = float(np.clip(freq, 55.0, 140.0))
        f_inst = 30.0 + (f0 - 30.0) * np.exp(-3.4 * u)
        ph = 2.0 * np.pi * np.cumsum(f_inst) / SR
        atk = np.minimum(1.0, t / 0.008)
        rel = np.exp(-3.2 * u) * np.minimum(1.0, (1.0 - u) * 20.0)
        sub = np.sin(ph) * atk * rel
        punch = np.sin(2.0 * np.pi * np.cumsum(160.0 * np.exp(-22.0 * u)) / SR) * np.exp(-26.0 * u) * 0.35
        st = pan_stereo(sub + punch, pan)
    elif kind == "impact":
        f_inst = 36.0 + max(50.0, freq) * np.exp(-16.0 * u)
        ph = 2.0 * np.pi * np.cumsum(f_inst) / SR
        thump = np.sin(ph) * np.exp(-5.5 * u)
        noise = rng.normal(0.0, 1.0, n)
        sos = butter(3, [120.0, 3200.0], btype="bandpass", fs=SR, output="sos")
        crack = sosfilt(sos, noise) * np.exp(-18.0 * u) * 0.9
        tail = lowpass_1pole(rng.normal(0.0, 1.0, n), np.full(n, 0.08)) * np.exp(-4.0 * u) * 0.35
        st = pan_stereo((thump + crack + tail) * np.minimum(1.0, t / 0.003), pan)
    elif kind == "pop":
        f_inst = 760.0 - 440.0 * u
        ph = 2.0 * np.pi * np.cumsum(f_inst) / SR
        mono = np.sin(ph) * np.exp(-10.0 * u) * np.minimum(1.0, t / 0.002)
        st = pan_stereo(mono, pan)
    elif kind in ("click", "tick", "shutter"):
        noise = rng.normal(0.0, 1.0, n)
        if kind == "click":
            sos = butter(3, [1400.0, 6800.0], btype="bandpass", fs=SR, output="sos")
            mono = sosfilt(sos, noise) * np.exp(-36.0 * u)
        elif kind == "tick":
            mono = np.sin(2.0 * np.pi * 2100.0 * t) * np.exp(-22.0 * u)
        else:
            # Two-curtain mechanical DSLR shutter click
            sos = butter(3, [800.0, 5200.0], btype="bandpass", fs=SR, output="sos")
            c1 = sosfilt(sos, noise) * np.exp(-48.0 * u)
            d2 = np.roll(sosfilt(sos, rng.normal(0, 1, n)) * np.exp(-42.0 * u), int(0.032 * SR))
            d2[: int(0.032 * SR)] = 0.0
            mono = c1 + 0.75 * d2
        st = pan_stereo(mono * np.minimum(1.0, t / 0.001), pan)
    elif kind == "glitch":
        car = 240.0 + 1800.0 * (np.sin(2.0 * np.pi * 43.0 * t) > 0)
        mod = np.sin(2.0 * np.pi * 310.0 * t) * 4.5
        sig = np.sin(2.0 * np.pi * np.cumsum(car) / SR + mod)
        # Bit-crush quantization + choppy gate
        sig = np.round(sig * 6.0) / 6.0
        gate = (np.sin(2.0 * np.pi * 27.0 * t) > -0.2).astype(np.float64)
        env = np.minimum(1.0, t / 0.004) * np.minimum(1.0, (dur - t) / 0.02)
        st = pan_stereo(sig * gate * env, pan)
    elif kind in ("shimmer", "drone"):
        base = max(55.0, freq)
        ratios = [1.0, 1.5, 2.0, 2.5, 3.0] if kind == "shimmer" else [1.0, 1.498, 2.0, 2.52]
        left = np.zeros(n, dtype=np.float64)
        right = np.zeros(n, dtype=np.float64)
        det = 1.0022
        for r in ratios:
            f = base * r
            p0 = rng.uniform(0, 2 * np.pi)
            left += np.sin(2 * np.pi * f * t + p0) + 0.5 * np.sin(2 * np.pi * f * det * t)
            right += np.sin(2 * np.pi * f / det * t + p0 * 0.7) + 0.5 * np.sin(2 * np.pi * f * t)
        atk = np.minimum(1.0, t / max(0.08, dur * 0.25))
        rel = np.minimum(1.0, (dur - t) / max(0.12, dur * 0.30))
        trem = 1.0 - 0.16 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.35 * t))
        st = np.column_stack([left, right]) * (atk * rel * trem)[:, None]
    else:
        raise ValueError(f"Unknown SFX kind: {kind}")

    # Guarantee click-free 3ms tail fade
    fade = min(int(0.003 * SR), n // 4)
    if fade > 1:
        st[-fade:] *= np.linspace(1.0, 0.0, fade)[:, None]
    return normalize_peak(st, -3.0)


def cmd_synth(a):
    st = synth_sfx(a.kind, a.duration, a.freq, a.pan, a.seed)
    st = normalize_peak(st, a.peak_db)
    out = write_wav_i16(a.destination, st, SR)
    report = {"file": out, "kind": a.kind, "duration": a.duration, "sample_rate": SR, "peak_db": a.peak_db}
    if a.kind == "subdrop":
        # Verify real sub-bass energy (<120 Hz) vs full-band peak
        b, ac = butter(4, 120.0, btype="lowpass", fs=SR)
        sub = lfilter(b, ac, st[:, 0])
        full_pk = 20 * np.log10(max(1e-9, float(np.max(np.abs(st[:, 0])))))
        sub_pk = 20 * np.log10(max(1e-9, float(np.max(np.abs(sub)))))
        report["sub_120hz_peak_db"] = round(sub_pk, 2)
        report["sub_vs_full_db"] = round(sub_pk - full_pk, 2)
    print(json.dumps(report, indent=2))


def cmd_rotor(a):
    """Synthesize or pitch-bend source audio frame-for-frame along retime.py CSV speed column."""
    fps = float(Fraction(a.fps))
    with Path(a.curve).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) < 2:
        raise ValueError("Need at least two rows in retime CSV")
    speeds = np.array([max(0.0, float(r["speed"])) for r in rows], dtype=np.float64)
    dur = len(rows) / fps
    n = int(round(dur * SR))
    sample_t = np.linspace(0.0, len(rows) - 1, n)
    v_s = np.interp(sample_t, np.arange(len(rows)), speeds)
    if a.source:
        src, _ = decode_audio_f32(a.source, rate=SR, channels=1)
        if len(src) < 128:
            raise ValueError("Source audio too short")
        pos = np.cumsum(v_s) % len(src)
        mono = np.interp(pos, np.arange(len(src)), src.astype(np.float64)) * np.clip(v_s**0.7, 0.08, 1.0)
    else:
        rng = np.random.default_rng(7)
        ph = 2.0 * np.pi * np.cumsum(a.base_freq * v_s) / SR
        hum = 0.6 * np.sin(ph) + 0.3 * np.sin(2.0 * ph) + 0.15 * np.sin(3.0 * ph)
        blade_pulse = 0.55 + 0.45 * np.sin(ph / 3.0)
        air = lowpass_1pole(rng.normal(0.0, 1.0, n), 0.01 + 0.16 * np.clip(v_s, 0, 1.5)) * blade_pulse
        mono = (hum * 0.55 + air * 0.85) * np.clip(v_s**0.85, 0.0, 1.2)
    st = normalize_peak(pan_stereo(mono, a.pan), a.peak_db)
    out = write_wav_i16(a.destination, st, SR)
    print(json.dumps({"file": out, "duration": round(dur, 4), "frames": len(rows), "source_driven": bool(a.source)}, indent=2))


def measure_ebur128(wav_path):
    m = sp.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(wav_path), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True,
    )
    summary = m.stderr.decode(errors="replace").split("Summary:")[-1]
    out = {}
    for k, pat in [("LUFS", r"I:\s+([-.\d]+) LUFS"), ("dBTP", r"Peak:\s+([-.\d]+) dBFS")]:
        hit = re.search(pat, summary)
        if hit:
            out[k] = float(hit[1])
    return out


def two_pass_loudnorm(in_wav, out_wav, target_i=-14.0, target_tp=-1.0, lra=11.0):
    p1 = sp.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-i",
            str(in_wav),
            "-af",
            f"loudnorm=I={target_i}:TP={target_tp}:LRA={lra}:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    text = p1.stderr.decode(errors="replace")
    m = re.search(r"\{[\s\S]*?\}", text[text.rfind("loudnorm") :] if "loudnorm" in text else text)
    if not m:
        raise ValueError("Could not parse loudnorm pass-1 measurements")
    stats = json.loads(m.group(0))
    # Guard against -inf on silent inputs
    if any(str(stats.get(k, "")).lower().endswith("inf") for k in ("input_i", "input_tp", "target_offset")):
        sp.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(in_wav), "-ar", str(SR), str(out_wav)], check=True)
        return stats
    filt = (
        f"loudnorm=I={target_i}:TP={target_tp}:LRA={lra}:"
        f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
        f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
        f"offset={stats['target_offset']}:linear=true"
    )
    sp.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(in_wav), "-af", filt, "-ar", str(SR), "-ac", "2", str(out_wav)],
        check=True,
    )
    return stats


def smooth_duck_envelope(vo_stereo, duck_db=-12.0, thresh_db=-32.0, attack_ms=45.0, release_ms=320.0):
    """Smooth envelope-following auto-duck gain curve (linear 0..1) driven by VO energy."""
    mono = np.mean(np.abs(vo_stereo), axis=1)
    # 20ms RMS window
    win = int(SR * 0.02)
    sq = np.convolve(mono * mono, np.ones(win) / win, mode="same")
    rms_db = 10.0 * np.log10(sq + 1e-12)
    target = np.where(rms_db > thresh_db, 10.0 ** (duck_db / 20.0), 1.0)
    atk = np.exp(-1.0 / max(1.0, attack_ms * 0.001 * SR))
    rel = np.exp(-1.0 / max(1.0, release_ms * 0.001 * SR))
    env = np.empty_like(target)
    g = 1.0
    # Downsample envelope update by 32x for blazing speed (~1.5kHz control rate) then upsample
    step = 32
    sub = target[::step]
    atk_s = atk**step
    rel_s = rel**step
    sub_env = np.empty_like(sub)
    for i in range(len(sub)):
        t_g = sub[i]
        coeff = atk_s if t_g < g else rel_s
        g = coeff * g + (1.0 - coeff) * t_g
        sub_env[i] = g
    return np.interp(np.arange(len(target)), np.arange(len(sub)) * step, sub_env)


def cmd_mix(a):
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8-sig"))
    base = Path(a.spec).resolve().parent
    fps = float(Fraction(spec.get("fps", 30)))
    cues = {}
    if spec.get("cue_csv"):
        with (base / spec["cue_csv"]).open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if row.get("kind") == "manual":
                    cues[row["label"]] = float(row["seconds"])

    dur = float(spec.get("duration", 0.0))
    vo = None
    music = None
    if spec.get("dialogue"):
        vo, _ = decode_audio_f32(base / spec["dialogue"], rate=SR, channels=2)
        dur = max(dur, len(vo) / SR)
    if spec.get("music"):
        music, _ = decode_audio_f32(base / spec["music"], rate=SR, channels=2)
        if dur <= 0:
            dur = len(music) / SR
    if dur <= 0:
        raise ValueError("Specify duration or provide dialogue/music in mix spec")
    n = int(round(dur * SR))
    mix = np.zeros((n, 2), dtype=np.float64)

    vo_buf = None
    if vo is not None:
        vo_buf = np.zeros((n, 2), dtype=np.float64)
        k = min(n, len(vo))
        vo_gain = 10.0 ** (float(spec.get("dialogue_db", 0.0)) / 20.0)
        vo_buf[:k] = vo[:k] * vo_gain
        mix += vo_buf

    if music is not None:
        m_buf = np.zeros((n, 2), dtype=np.float64)
        k = min(n, len(music))
        m_gain = float(spec.get("music_gain", 0.18 if vo is not None else 0.75))
        m_buf[:k] = music[:k] * m_gain
        if vo_buf is not None and spec.get("auto_duck", True):
            duck = smooth_duck_envelope(
                vo_buf,
                duck_db=float(spec.get("duck_db", -11.0)),
                thresh_db=float(spec.get("duck_thresh_db", -32.0)),
            )
            m_buf *= duck[:, None]
        fade_out = int(round(float(spec.get("music_fade_out", 0.8)) * SR))
        if 1 < fade_out < n:
            m_buf[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)[:, None]
        mix += m_buf

    sfx_master = float(spec.get("sfx_master_gain", 1.0))
    sfx_cap = float(spec.get("sfx_gain_cap", 0.8))
    placed = []
    for hit in spec.get("sfx", []):
        at = hit["at"]
        sec = cues[at] if isinstance(at, str) else float(at)
        pre_frames = float(hit.get("pre_frames", 0.0))
        sec = max(0.0, sec - pre_frames / fps)
        if "file" in hit:
            sig, _ = decode_audio_f32(base / hit["file"], rate=SR, channels=2)
            sig = sig.astype(np.float64)
        else:
            sig = synth_sfx(
                hit["kind"],
                float(hit.get("duration", 0.4)),
                float(hit.get("freq", 85.0)),
                float(hit.get("pan", 0.0)),
                int(hit.get("seed", 1)),
            )
        gain = min(sfx_cap, float(hit.get("gain", 0.4)) * sfx_master)
        i0 = int(round(sec * SR))
        if i0 < n:
            k = min(len(sig), n - i0)
            mix[i0 : i0 + k] += sig[:k] * gain
            placed.append({"at_sec": round(sec, 4), "gain": round(gain, 3), "source": hit.get("file") or hit.get("kind")})

    target_lufs = float(spec.get("target_lufs", -14.0))
    target_peak = float(spec.get("target_peak", -1.0))
    out_path = Path(a.destination).resolve()
    if out_path.exists() or out_path.suffix.lower() != ".wav" or not out_path.parent.is_dir():
        raise ValueError("Choose a NEW .wav destination")

    with tempfile.TemporaryDirectory() as td:
        raw_wav = Path(td) / "pre_master.wav"
        norm_wav = Path(td) / "master.wav"
        # Prevent pre-master float clipping before two-pass loudnorm
        pk = float(np.max(np.abs(mix)))
        if pk > 0.98:
            mix = mix * (0.95 / pk)
        write_wav_i16(raw_wav, mix, SR)
        two_pass_loudnorm(raw_wav, norm_wav, target_i=target_lufs, target_tp=target_peak)
        meters = measure_ebur128(norm_wav)
        # Copy atomically to final destination
        out_path.write_bytes(norm_wav.read_bytes())

    print(
        json.dumps(
            {
                "file": str(out_path),
                "duration": round(dur, 4),
                "auto_ducked": bool(vo_buf is not None and music is not None and spec.get("auto_duck", True)),
                "sfx_placed": len(placed),
                "target": {"LUFS": target_lufs, "dBTP": target_peak},
                "measured": meters,
            },
            indent=2,
        )
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    sy = sub.add_parser("synth", help="Synthesize deterministic 48kHz stereo SFX WAV")
    sy.add_argument("destination")
    sy.add_argument(
        "--kind",
        choices=["whoosh", "riser", "impact", "subdrop", "pop", "click", "tick", "shutter", "glitch", "shimmer", "drone"],
        required=True,
    )
    sy.add_argument("--duration", type=float, default=0.5)
    sy.add_argument("--freq", type=float, default=85.0)
    sy.add_argument("--pan", type=float, default=0.0)
    sy.add_argument("--peak-db", type=float, default=-3.0)
    sy.add_argument("--seed", type=int, default=1)

    ro = sub.add_parser("rotor", help="Generate or pitch-bend audio along retime.py speed curve")
    ro.add_argument("destination")
    ro.add_argument("--curve", required=True, help="CSV from scripts/retime.py")
    ro.add_argument("--fps", required=True)
    ro.add_argument("--source", help="Optional real audio file to pitch-bend")
    ro.add_argument("--base-freq", type=float, default=95.0)
    ro.add_argument("--pan", type=float, default=0.0)
    ro.add_argument("--peak-db", type=float, default=-6.0)

    mx = sub.add_parser("mix", help="Auto-ducking cue-locked multi-stem mixer + two-pass loudnorm")
    mx.add_argument("spec", type=Path)
    mx.add_argument("destination")

    a = p.parse_args()
    {"synth": cmd_synth, "rotor": cmd_rotor, "mix": cmd_mix}[a.cmd](a)


if __name__ == "__main__":
    cli(main)
