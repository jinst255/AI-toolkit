"""Music analysis and "make it longer with the real music", on this computer (numpy + ffmpeg, no AI model).

  longer.py analyze SONG               -> JSON: seconds, music_end, bpm, key
  longer.py loop SONG --to SECONDS OUT -> the real recording made longer: it jumps back from a later moment
                                          to an earlier one that sounds the same (same chords, same sound),
                                          so a section plays again and the song still ends with its own ending.
                                          The JSON lists `repeats`: where in OUT a part plays for the 2nd time.
  longer.py splice SONG OUT --part START=FILE ...
                                       -> SONG with FILE laid over it from START s (same length as the part it
                                          replaces, e.g. a new performance of a repeat), joined by 2 s crossfades
                                          and matched in loudness.
  longer.py compare A B               -> JSON: how alike two recordings of the same length are, per second:
                                          harmony (chroma, 1 = same chords) and copy (fine spectrum, 1 = same audio)

Run with the ComfyUI env's Python (it has numpy). How the jumps are found: every 0.1 s gets a fingerprint
(12 pitch classes + 24 loudness bands); two moments match when the 6 s around them match fingerprint for
fingerprint. Each jump is lined up to the sample (cross-correlation) and joined with a short equal-power
crossfade."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")         # leave the rest of the computer usable
import numpy as np  # noqa: E402

SR = 22050                 # analysis
OUT_SR = 44100             # output
HOP = 2205                 # 0.1 s
NFFT = 4096
KEYS = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
# Krumhansl-Kessler key profiles
MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def decode(path: str, sr: int, channels: int) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "quiet", "-i", path, "-ac", str(channels), "-ar", str(sr), "-f", "f32le",
                          "-"], capture_output=True, timeout=600).stdout
    a = np.frombuffer(raw, dtype=np.float32)
    return a.reshape(-1, channels) if channels > 1 else a


def _frames(mono: np.ndarray, nfft: int, hop: int):
    """Magnitude spectra, a few hundred frames at a time (keeps memory small on long songs)."""
    n = max(1, (len(mono) - nfft) // hop + 1)
    win = np.hanning(nfft).astype(np.float32)
    pad = np.concatenate([mono, np.zeros(nfft, np.float32)])
    for a in range(0, n, 400):
        idx = np.arange(nfft)[None, :] + hop * np.arange(a, min(n, a + 400))[:, None]
        yield np.abs(np.fft.rfft(pad[idx] * win, axis=1)).astype(np.float32)


def features(mono: np.ndarray):
    """Per 0.1 s: chroma (12), band energies (24, log), onset strength, loudness."""
    freqs = np.fft.rfftfreq(NFFT, 1 / SR)
    sel = (freqs > 55) & (freqs < 4000)
    pc = (np.round(12 * np.log2(freqs[sel] / 440.0)) + 9) % 12                   # 0 = C
    edges = np.geomspace(40, 11000, 25)
    bmask = [(freqs >= lo) & (freqs < hi) for lo, hi in zip(edges[:-1], edges[1:])]
    ch, bd, fl, ld = [], [], [], []
    prev = None
    for mag in _frames(mono, NFFT, HOP):
        p2 = mag ** 2
        sub = p2[:, sel]
        c = np.stack([sub[:, pc == k].sum(1) for k in range(12)], 1)
        ch.append(c / (c.sum(1, keepdims=True) + 1e-9))
        bd.append(np.log(np.stack([p2[:, m].sum(1) for m in bmask], 1) + 1e-6))
        lg = np.log(mag + 1e-6)
        first = lg[:1] if prev is None else prev
        fl.append(np.maximum(0, np.diff(np.concatenate([first, lg]), axis=0)).sum(1))
        prev = lg[-1:]
        ld.append(np.sqrt(p2.sum(1)))
    return np.concatenate(ch), np.concatenate(bd), np.concatenate(fl), np.concatenate(ld)


def music_end(loud: np.ndarray) -> float:
    if not len(loud):
        return 0.0
    level = 0.02 * np.percentile(loud, 95)
    on = np.nonzero(loud > level)[0]
    return float((on[-1] + 1) * HOP / SR) if len(on) else 0.0


def tempo(mono: np.ndarray) -> int:
    """BPM from the autocorrelation of an onset envelope at ~86 frames per second."""
    hop = 256
    if len(mono) < 200 * hop:
        return 0
    env, prev = [], None
    for mag in _frames(mono, 1024, hop):
        lg = np.log(mag + 1e-6)
        first = lg[:1] if prev is None else prev
        env.append(np.maximum(0, np.diff(np.concatenate([first, lg]), axis=0)).sum(1))
        prev = lg[-1:]
    env = np.concatenate(env).astype(np.float64)
    env = np.maximum(env - np.convolve(env, np.ones(16) / 16, "same"), 0)
    fps = SR / hop
    f = np.fft.rfft(env, 2 * len(env))
    ac = np.fft.irfft(f * np.conj(f))[:len(env)]                              # autocorrelation, fast
    bpms = np.arange(50, 200)
    lags = fps * 60 / bpms
    score = np.interp(lags, np.arange(len(ac)), ac)
    score = score + 0.5 * np.interp(lags * 2, np.arange(len(ac)), ac)        # the beat's own multiples agree
    prior = np.exp(-0.5 * (np.log2(bpms / 110.0) / 0.9) ** 2)                # most music sits near 110
    return int(bpms[np.argmax(score * prior)])


def key_of(chroma: np.ndarray, loud: np.ndarray) -> str:
    w = loud / (loud.sum() + 1e-9)
    prof = (chroma * w[:, None]).sum(0)
    best, name = -2.0, "C major"
    for r in range(12):
        for p, q in ((MAJ, "major"), (MIN, "minor")):
            c = np.corrcoef(prof, np.roll(p, r))[0, 1]
            if c > best:
                best, name = c, f"{KEYS[r]} {q}"
    return name


def analyze(path: str) -> dict:
    mono = decode(path, SR, 1)
    chroma, bands, flux, loud = features(mono)
    return {"seconds": round(len(mono) / SR, 2), "music_end": round(music_end(loud), 2), "bpm": tempo(mono),
            "key": key_of(chroma, loud)}


# ------------------------------------------------------------------------------------------- make it longer
def match_matrix(chroma, bands, w: int, dmin: int = 1, dmax: int = 0) -> np.ndarray:
    """How alike the 2w+1 frames around moment i and moment j are (cosine, 1 = identical), for j - i in
    dmin..dmax only (the rest stays -1)."""
    b = (bands - bands.mean(0)) / (bands.std(0) + 1e-6)
    c = (chroma - chroma.mean(0)) / (chroma.std(0) + 1e-6)
    f = np.concatenate([c, 0.7 * b], 1).astype(np.float32)
    f = f / (np.linalg.norm(f, axis=1, keepdims=True) + 1e-9)
    n = len(f)
    out = np.full((n, n), -1.0, np.float32)
    for d in range(max(1, dmin), (dmax or n - 1) + 1):
        diag = (f[:n - d] * f[d:]).sum(1)
        if len(diag) < 2 * w + 1:
            break
        cs = np.concatenate([[0], np.cumsum(diag, dtype=np.float64)])
        avg = (cs[2 * w + 1:] - cs[:-2 * w - 1]) / (2 * w + 1)
        i = np.arange(w, w + len(avg))
        out[i, i + d] = avg
    return out


def plan(chroma, bands, loud, total: float, target: float, end: float) -> tuple[list[tuple[float, float, float]], float]:
    """Jumps [(from_s, to_s, match)] in playing order, and the length they come to. Either one section plays
    again (k times), or two different sections each play once more, whichever lands closest to the target
    with the best-matching joins."""
    w = 30                                                                       # 3 s each side
    need = target - total
    fr = 10.0                                                                    # frames per second
    min_gap = int(max(8.0, need / 6) * fr)                                      # at most 6 repeats
    max_gap = int(need * 1.1 * fr)
    m = match_matrix(chroma, bands, w, min_gap, max_gap)
    n = len(m)
    quiet = loud < 0.05 * np.percentile(loud, 95)
    last = int(min(end - 8, total - 8) * fr)
    cands = []                                                                   # (match, to, from)
    for j in range(int(15 * fr), min(n, last + 1)):
        if quiet[j] or j - min_gap <= 0:
            continue
        lo = max(0, j - max_gap)
        row = m[lo:j - min_gap, j]
        top = (np.argpartition(row, -6)[-6:] if len(row) > 6 else np.arange(len(row))) + lo
        row = m[:, j]
        for i in top:
            if i >= 5 * fr and not quiet[i] and row[i] > 0.6 and j - i <= max_gap:
                cands.append((float(row[i]), int(i), int(j)))
    if not cands:
        return [], total
    cands.sort(reverse=True)
    cands = cands[:500]
    best = None

    def consider(score, jumps, length):
        nonlocal best
        if best is None or score > best[0]:
            best = (score, jumps, length)

    for mt, i, j in cands:                                                       # one section, k more times
        gain = (j - i) / fr
        k = max(1, int(round(need / gain)))
        if k <= 6:
            length = total + k * gain
            consider(mt - 1.5 * abs(length - target) / target - 0.03 * (k - 1), [(j / fr, i / fr, mt)] * k, length)
    top = cands[:200]
    for ma, ia, ja in top:                                                       # two different sections
        for mb, ib, jb in top:
            if jb <= ia + 5 * fr:                                                # b is reached after landing at a
                continue
            length = total + (ja - ia + jb - ib) / fr
            consider(min(ma, mb) - 1.5 * abs(length - target) / target,
                     [(ja / fr, ia / fr, ma), (jb / fr, ib / fr, mb)], length)
    return best[1], best[2]


def align(st: np.ndarray, a: float, b: float, span: float = 0.03) -> float:
    """Shift b (seconds) by up to ±span so the waveform at b lines up with the one at a."""
    mono = st.mean(1)
    n = int(0.08 * OUT_SR)
    ia, ib = int(a * OUT_SR), int(b * OUT_SR)
    ref = mono[ia - n: ia + n]
    best, shift = -1e9, 0
    r = int(span * OUT_SR)
    for d in range(-r, r + 1, 4):
        seg = mono[ib + d - n: ib + d + n]
        if len(seg) != len(ref):
            continue
        v = float(np.dot(ref, seg))
        if v > best:
            best, shift = v, d
    return b + shift / OUT_SR


def render(st: np.ndarray, jumps: list[tuple[float, float, float]], fade: float = 0.35) -> np.ndarray:
    """Play from the start; at each jump's `from`, crossfade back to its `to`; then on to the end."""
    out, pos = [], 0
    nf = int(fade * OUT_SR)
    t = np.linspace(0, np.pi / 2, nf, dtype=np.float32)[:, None]
    fin, fout = np.sin(t), np.cos(t)
    for from_s, to_s, _ in jumps:
        to_s = align(st, from_s, to_s)
        a, b = int(from_s * OUT_SR), int(to_s * OUT_SR)
        out.append(st[pos:a - nf // 2])
        out.append(st[a - nf // 2: a - nf // 2 + nf] * fout + st[b - nf // 2: b - nf // 2 + nf] * fin)
        pos = b - nf // 2 + nf
    out.append(st[pos:])
    return np.concatenate(out)


def repeats(jumps: list[tuple[float, float, float]], total: float) -> list[tuple[float, float]]:
    """Where in the output a part of the song plays again: [(out_start, out_end)] in seconds."""
    segs, pos = [], 0.0                       # (source start, source end) in playing order
    for from_s, to_s, _ in jumps:
        segs.append((pos, from_s))
        pos = to_s
    segs.append((pos, total))
    played, out, t = [], [], 0.0
    for a, b in segs:
        lo = max([a] + [min(b, pe) for ps, pe in played if ps <= a])      # the part of a..b heard already
        if lo > a + 1:
            if out and abs(out[-1][1] - t) < 0.05:          # touching the last one: one longer part
                out[-1] = (out[-1][0], round(t + lo - a, 2))
            else:
                out.append((round(t, 2), round(t + lo - a, 2)))
        played.append((a, b))
        t += b - a
    return out


def encode(y: np.ndarray, out_path: str) -> None:
    enc = ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(OUT_SR), "-ac", "2", "-i", "-"]
    enc += ["-q:a", "0"] if out_path.endswith(".mp3") else []
    r = subprocess.run(enc + [out_path], input=y.astype(np.float32).tobytes(), capture_output=True)
    if r.returncode:
        raise SystemExit(r.stderr.decode()[-300:])


def match_tone(new: np.ndarray, old: np.ndarray) -> tuple[np.ndarray, float]:
    """EQ `new` (stereo) so its average spectrum matches `old`'s, in third-octave steps, at most ±12 dB.
    (ACE-Step's new performance came back 6 dB thinner in the bass and 10 dB duller in the highs; measured.)
    Returns the EQ'd part and the largest correction in dB."""
    def spectrum(x):
        mags = [m.mean(0) for m in _frames(x.mean(1), 8192, 4096)]
        return np.mean(mags, 0) ** 2
    pn, po = spectrum(new), spectrum(old)
    f = np.fft.rfftfreq(8192, 1 / OUT_SR)
    centres = 31.5 * 2 ** (np.arange(0, 30) / 3)                       # 31.5 Hz .. ~16 kHz
    gains = []
    for c in centres:
        band = (f >= c / 2 ** (1 / 6)) & (f < c * 2 ** (1 / 6))
        g = np.sqrt(po[band].sum() / max(pn[band].sum(), 1e-12)) if band.any() else 1.0
        gains.append(np.clip(20 * np.log10(max(g, 1e-6)), -12, 12))
    gains = np.convolve(np.pad(gains, 1, mode="edge"), [0.25, 0.5, 0.25], "valid")   # smooth
    n = len(new)
    nf = 1 << int(np.ceil(np.log2(n + 1)))
    ff = np.fft.rfftfreq(nf, 1 / OUT_SR)
    curve = 10 ** (np.interp(np.log2(np.maximum(ff, 1)), np.log2(centres), gains) / 20)
    out = np.stack([np.fft.irfft(np.fft.rfft(new[:, ch], nf) * curve, nf)[:n] for ch in range(new.shape[1])], 1)
    return out.astype(np.float32), float(np.abs(gains).max())


def follow_loudness(new: np.ndarray, old: np.ndarray, win: float = 1.0, limit_db: float = 12.0) -> np.ndarray:
    """A slow gain (1 s windows, smoothed) so `new` swells and softens where `old` does. ACE-Step's new
    performance kept the notes but not the song's build: 8-10 dB quieter than the original in places (measured)."""
    hop = int(win * OUT_SR / 2)
    n = len(new)
    idx = np.arange(0, n, hop)

    def env(x):
        e = np.array([np.sqrt((x[i:i + 2 * hop] ** 2).mean() + 1e-10) for i in idx])
        return np.convolve(np.pad(e, 2, mode="edge"), np.ones(5) / 5, "valid")
    g = 20 * np.log10(env(old) / env(new))
    g = np.clip(g, -limit_db, limit_db)
    curve = 10 ** (np.interp(np.arange(n), idx + hop, g) / 20)
    return (new * curve[:, None]).astype(np.float32)


def splice(path: str, parts: list[tuple[float, str]], out_path: str, fade: float = 2.0) -> dict:
    """Lay each part over the song from its start, crossfading in and out (equal power), matching its tone
    (EQ) and loudness to the stretch it replaces."""
    st = decode(path, OUT_SR, 2).copy()
    nf = int(fade * OUT_SR)
    t = np.linspace(0, np.pi / 2, nf, dtype=np.float32)[:, None]
    up, down = np.sin(t), np.cos(t)
    done = []
    for start, f in sorted(parts):
        p = decode(f, OUT_SR, 2)
        a = int(start * OUT_SR)
        n = min(len(p), len(st) - a)
        if n < 3 * nf:
            continue
        old = st[a:a + n].copy()
        p, eq = match_tone(p[:n], old)
        gain = float(np.sqrt((old ** 2).mean() / max((p ** 2).mean(), 1e-12)))
        p = follow_loudness(p * min(gain, 4.0), old)
        w = np.ones((n, 1), np.float32)
        w[:nf], w[n - nf:] = up, down                       # how much of the new part is heard
        st[a:a + n] = old * np.sqrt(np.clip(1 - w ** 2, 0, 1)) + p * w
        done.append({"at": round(start, 1), "seconds": round(n / OUT_SR, 1), "gain": round(gain, 2),
                     "eq_db": round(eq, 1)})
    for d in done:                            # the new parts may peak higher: soften only their very tops
        seg = st[int(d["at"] * OUT_SR): int((d["at"] + d["seconds"]) * OUT_SR)]
        top = np.abs(seg) > 0.8               # (a ceiling well below 1: MP3 adds a little on top)
        seg[top] = np.sign(seg[top]) * (0.8 + 0.14 * np.tanh((np.abs(seg[top]) - 0.8) / 0.14))
    encode(np.clip(st, -1, 1), out_path)
    return {"seconds": round(len(st) / OUT_SR, 1), "parts": done}


def compare(a_path: str, b_path: str) -> dict:
    """Per-second likeness of two recordings that line up in time."""
    a, b = decode(a_path, SR, 1), decode(b_path, SR, 1)
    n = min(len(a), len(b))
    ca, ba = features(a[:n])[:2]
    cb, bb = features(b[:n])[:2]
    m = min(len(ca), len(cb))
    secs = m // 10

    def per_sec(x, y):
        # each dimension measured against its own average over the piece: what changes, not the overall sound
        x = (x - x.mean(0)) / (x.std(0) + 1e-6)
        y = (y - y.mean(0)) / (y.std(0) + 1e-6)
        out = []
        for i in range(secs):
            u, v = x[i * 10:(i + 1) * 10].ravel(), y[i * 10:(i + 1) * 10].ravel()
            u, v = u - u.mean(), v - v.mean()
            out.append(float(np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v) + 1e-9)))
        return np.array(out)
    harm = per_sec(ca[:m], cb[:m])
    # "copy": fine log spectrum, 0.1 s frames (a new performance differs in the exact notes' timing and touch)
    sa = np.log1p(np.concatenate(list(_frames(a[:n], 2048, HOP)))[:, 20:700])
    sb = np.log1p(np.concatenate(list(_frames(b[:n], 2048, HOP)))[:, 20:700])
    k = min(len(sa), len(sb))
    copy = per_sec(sa[:k], sb[:k])
    return {"seconds": int(secs), "harmony": round(float(np.median(harm)), 3),
            "harmony_low_share": round(float((harm < 0.5).mean()), 3), "copy": round(float(np.median(copy)), 3)}


def loop(path: str, target: float, out_path: str) -> dict:
    mono = decode(path, SR, 1)
    chroma, bands, flux, loud = features(mono)
    total = len(mono) / SR
    end = music_end(loud) or total
    if target <= total + 1:
        raise SystemExit(f"the song is already {total:.0f} s long")
    jumps, length = plan(chroma, bands, loud, total, target, end)
    if not jumps:
        raise SystemExit("no place in the song repeats closely enough to jump back to")
    st = decode(path, OUT_SR, 2)
    y = render(st, jumps)
    encode(y, out_path)
    return {"seconds": round(len(y) / OUT_SR, 1), "from_seconds": round(total, 1),
            "repeats": [list(r) for r in repeats(jumps, total)],
            "jumps": [{"at": round(f, 1), "back_to": round(t, 1), "match": round(m, 2)} for f, t, m in jumps],
            "repeated_part": (f"{jumps[0][1]:.0f}-{jumps[0][0]:.0f} s played {len(jumps) + 1} times"
                              if len(set(jumps)) == 1 else
                              " and ".join(f"{t:.0f}-{f:.0f} s" for f, t, _ in jumps) + " each played twice")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["analyze", "loop", "splice", "compare"])
    ap.add_argument("song")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--to", type=float, default=0)
    ap.add_argument("--part", action="append", default=[], help="START=FILE (splice)")
    a = ap.parse_args()
    if a.cmd == "analyze":
        print(json.dumps(analyze(a.song)))
    elif a.cmd == "compare":
        print(json.dumps(compare(a.song, a.out)))
    elif a.cmd == "splice":
        parts = [(float(x.split("=", 1)[0]), x.split("=", 1)[1]) for x in a.part]
        print(json.dumps(splice(a.song, parts, a.out)))
    else:
        if not a.out or not a.to:
            sys.exit("loop needs --to SECONDS and an output file")
        print(json.dumps(loop(a.song, a.to, a.out)))


if __name__ == "__main__":
    main()
