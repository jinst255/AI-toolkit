"""Small audio jobs done on this computer with ffmpeg (no AI model needed): length, waveform, where the
music ends, and simple edits (keep a part, cut a part out, fade out, make louder)."""
from __future__ import annotations

import array
import os
import shutil
import subprocess
from pathlib import Path

RATE = 4000          # samples per second read for the waveform (plenty to draw it and find silence)


def available() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def duration(path: str | Path) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0",
                              str(path)], capture_output=True, text=True, timeout=30).stdout
        return float(out.strip() or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def samples(path: str | Path) -> array.array:
    """Mono 16-bit samples at RATE per second."""
    raw = subprocess.run(["ffmpeg", "-v", "quiet", "-i", str(path), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                         capture_output=True, timeout=120).stdout
    a = array.array("h")
    a.frombytes(raw[:len(raw) // 2 * 2])
    return a


def peaks(a: array.array, n: int) -> list[float]:
    """n loudness bars (0..1) across the whole sound."""
    if not a or n <= 0:
        return []
    step = max(1, len(a) // n)
    out = []
    for i in range(0, min(len(a), step * n), step):
        chunk = a[i:i + step]
        out.append(max(max(chunk), -min(chunk)) / 32768)
    return out


def music_end(a: array.array, quiet: float = 0.02) -> float:
    """Seconds until the sound goes quiet for good (a song that ends early has silence after it)."""
    win = RATE // 10
    level = int(quiet * 32768)
    for i in range(len(a) - win, 0, -win):
        chunk = a[i:i + win]
        if max(chunk) > level or -min(chunk) > level:
            return min(len(a), i + win) / RATE
    return 0.0


def free_name(folder: Path, stem: str, suffix: str) -> Path:
    n = 1
    while (folder / f"{stem}_{n:05d}{suffix}").exists():
        n += 1
    return folder / f"{stem}_{n:05d}{suffix}"


def _ffmpeg(args: list[str], out: Path) -> Path:
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(out)], capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(r.stderr.strip()[-300:] or "ffmpeg failed")
    return out


def splice(head: str | Path, cut: float, tail: str | Path, out: Path) -> Path:
    """head[0:cut] followed by tail, with a 0.3 s crossfade (for a song continued from its last part only:
    the tail starts with the same music as head at `cut`, so the two overlap smoothly)."""
    norm = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
    f = (f"[0:a]atrim=0:{cut + 0.3:.3f},asetpts=N/SR/TB,{norm}[a];[1:a]{norm}[b];"
         f"[a][b]acrossfade=d=0.3:c1=tri:c2=tri[o]")
    return _ffmpeg(["-i", str(head), "-i", str(tail), "-filter_complex", f, "-map", "[o]", "-q:a", "0"], out)


def lufs(path: str | Path) -> dict | None:
    """EBU R128 measurement: {"I": integrated LUFS, "TP": true peak dBTP, "LRA", "thresh"} (None if it fails)."""
    import json
    import re
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "info", "-nostats", "-i", str(path), "-af",
                        "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=600)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
    if not m:
        return None
    try:
        j = json.loads(m.group(0))
        return {"I": float(j["input_i"]), "TP": float(j["input_tp"]), "LRA": float(j["input_lra"]),
                "thresh": float(j["input_thresh"]), "offset": float(j["target_offset"])}
    except (ValueError, KeyError):
        return None


QUIET_LUFS = -24.0       # below this a file sounds too quiet next to other music and speech


def level_up(path: str | Path, out: str | Path | None = None, target: float = -16.0) -> tuple[float, float] | None:
    """Bring a quiet file up to normal loudness (two-pass, linear: no pumping). Writes `out` (default: replaces
    the file). Returns (LUFS before, after) or None when it was loud enough or could not be measured."""
    src = Path(path)
    m = lufs(src)
    if not m or m["I"] < -70 or m["I"] >= QUIET_LUFS:
        return None
    dst = Path(out) if out else src.with_name(src.stem + ".louder" + src.suffix)
    f = (f"loudnorm=I={target}:TP=-1.5:LRA=20:measured_I={m['I']}:measured_TP={m['TP']}:measured_LRA={m['LRA']}"
         f":measured_thresh={m['thresh']}:offset={m['offset']}:linear=true")
    args = ["-i", str(src), "-af", f, "-ar", "48000" if src.suffix.lower() != ".wav" else "44100"]
    if src.suffix.lower() == ".mp3":
        args += ["-q:a", "0"]
    _ffmpeg(args, dst)
    if not out:
        os.replace(dst, src)              # (a new file: a hard link to the original is not changed)
        dst = src
    after = lufs(dst)
    return m["I"], after["I"] if after else target


def edit(path: str | Path, how: str, start: float = 0.0, end: float = 0.0) -> Path:
    """A new file next to the old one (the old one is kept):
    keep    only start..end      cut   everything but start..end
    fade    fade out the last few seconds (or start..end when a part is chosen)
    louder  even out and raise the loudness (EBU R128)"""
    src = Path(path)
    out = free_name(src.parent, f"{src.stem.split('_')[0]}-{how}", src.suffix)
    total = duration(src)
    if how == "cut" and start <= 0.05:                  # cutting from the very start = keep the rest
        how, start, end = "keep", end, total
    elif how == "cut" and end >= total - 0.05:          # cutting to the very end = keep the start
        how, start, end = "keep", 0.0, start
    if how == "keep":
        return _ffmpeg(["-i", str(src), "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-af",
                        "afade=t=in:d=0.02,areverse,afade=t=in:d=0.05,areverse"], out)
    if how == "cut":
        f = (f"[0:a]atrim=0:{start:.3f},asetpts=N/SR/TB,afade=t=out:st={max(0, start - 0.03):.3f}:d=0.03[a];"
             f"[0:a]atrim={end:.3f},asetpts=N/SR/TB,afade=t=in:d=0.03[b];[a][b]concat=n=2:v=0:a=1[o]")
        return _ffmpeg(["-i", str(src), "-filter_complex", f, "-map", "[o]"], out)
    if how == "fade":
        if end > start:
            a, d = start, end - start
        else:
            d = min(5.0, total / 4)
            a = max(0.0, total - d)
        return _ffmpeg(["-i", str(src), "-af", f"afade=t=out:st={a:.3f}:d={d:.3f}", "-t", f"{a + d:.3f}"], out)
    if how == "louder":
        return _ffmpeg(["-i", str(src), "-af", "loudnorm=I=-14:TP=-1.0:LRA=11"], out)
    raise ValueError(how)
