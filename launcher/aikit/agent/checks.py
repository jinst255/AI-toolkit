"""Checks on what the tools made, so the model does not call a broken result done.

The model cannot see or hear, so every picture, video, song and recording is measured here and the
result is added to the tool's answer: size, silence, loudness, black or frozen video, and for speech and
songs, what Whisper hears compared with the words that were meant to be there. A line starting with
"PROBLEM" asks the model to make that file again."""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

from .. import KIT, audio

WHISPER = KIT / "models" / "whisper" / "ggml-base.bin"
LISTEN = [str(KIT / "envs" / "listen" / "bin" / "python"), str(KIT / "tools" / "check" / "listen.py")]


def _run(cmd: list[str], timeout: float, stopped=None) -> str:
    """Run a measuring program; returns stdout+stderr. Gives up quietly if Stop is pressed."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True)
    t0 = time.time()
    while p.poll() is None:
        if (stopped and stopped()) or time.time() - t0 > timeout:
            p.kill()
            p.wait()
            return ""
        time.sleep(0.2)
    return p.stdout.read() if p.stdout else ""


def words(text: str) -> list[str]:
    text = re.sub(r"\[[^\]]*\]", " ", text or "")                 # [verse], [chorus] …
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def heard_share(expected: str, heard: str) -> float:
    """Share of the meant words (3+ letters, each counted once) that Whisper heard."""
    want = {w for w in words(expected) if len(w) >= 3}
    if not want:
        return 1.0
    got = set(words(heard))
    return len(want & got) / len(want)


def listen(path: Path, seconds: float = 0, stopped=None) -> str | None:
    """What is said or sung in the file (None if Whisper is not here or failed)."""
    if not (WHISPER.exists() and Path(LISTEN[0]).exists()):
        return None
    out = _run(LISTEN + [str(WHISPER), str(path), str(seconds or 0)], 900, stopped)
    for line in reversed(out.splitlines()):
        if line.startswith("{"):
            try:
                return json.loads(line)["text"]
            except (ValueError, KeyError):
                return None
    return None


def loudness(path: Path) -> dict:
    """Mean and peak loudness (dB) and seconds of silence."""
    out = _run(["ffmpeg", "-v", "info", "-nostats", "-i", str(path), "-af",
                "silencedetect=noise=-45dB:d=1.5,volumedetect", "-f", "null", "-"], 300)
    mean = re.search(r"mean_volume: (-?[\d.]+|-inf) dB", out)
    peak = re.search(r"max_volume: (-?[\d.]+|-inf) dB", out)
    silent = sum(float(x) for x in re.findall(r"silence_duration: ([\d.]+)", out))
    starts = re.findall(r"silence_start: (-?[\d.]+)", out)
    open_end = len(starts) > len(re.findall(r"silence_end", out))   # silent until the end
    if open_end and starts:
        silent += max(0.0, audio.duration(path) - float(starts[-1]))

    def db(m):
        return -200.0 if not m or m.group(1) == "-inf" else float(m.group(1))
    return {"mean": db(mean), "peak": db(peak), "silent": silent}


def check_audio(path: Path, kind: str, text: str = "", want_seconds: float = 0, stopped=None) -> str:
    """kind: "speech" or "song". text: the words that should be heard."""
    secs = audio.duration(path)
    if secs <= 0.2:
        return "Check: PROBLEM: the file is empty or broken. Make it again."
    lv = loudness(path)
    probs, notes = [], [f"{secs:.1f} s", f"loudness {lv['mean']:.0f} dB"]
    if -45 <= lv["mean"] < -24:            # too quiet to hear well: bring it up to normal loudness now
        try:
            raised = audio.level_up(path)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            raised = None
        if raised:
            lv = loudness(path)
            notes[1] = f"loudness {lv['mean']:.0f} dB"
            notes.append(f"it was quiet ({raised[0]:.0f} LUFS): raised to normal loudness ({raised[1]:.0f} LUFS)")
    if lv["mean"] < -45:
        probs.append("it is silent or almost silent")
    elif lv["silent"] > 0.4 * secs:
        probs.append(f"{lv['silent']:.0f} of its {secs:.0f} s are silent")
    if want_seconds and secs < 0.6 * want_seconds:
        probs.append(f"it is much shorter than asked ({secs:.0f} s of {want_seconds:.0f} s)")
    if lv["peak"] >= -0.1 and lv["mean"] > -9:
        notes.append("very loud, may be distorted")
    if text and not probs:
        heard = listen(path, min(secs, 600), stopped)
        if heard is not None:
            share = heard_share(text, heard)
            notes.append(f"Whisper heard {share:.0%} of the words")
            limit = 0.7 if kind == "speech" else 0.3
            if share < limit:
                probs.append("most of the words cannot be understood" if kind == "song" else
                             "the words heard do not match the text")
            notes.append("heard: \"" + " ".join(heard.split()[:60]) + ("…" if len(heard.split()) > 60 else "") + "\"")
    if probs:
        return "Check: PROBLEM: " + "; ".join(probs) + ". Make it again (other wording, settings or seed). (" + \
            ", ".join(notes) + ")"
    return "Check: OK (" + ", ".join(notes) + ")"


def check_picture(path: Path, w: int = 0, h: int = 0) -> str:
    from PySide6.QtGui import QImage
    img = QImage(str(path))
    if img.isNull():
        return "Check: PROBLEM: the picture could not be opened. Make it again."
    probs = []
    if w and h and (img.width(), img.height()) != (w, h):
        probs.append(f"it is {img.width()}x{img.height()}, not {w}x{h}")
    small = img.scaled(64, 64).convertToFormat(QImage.Format_Grayscale8)
    vals = [small.pixelColor(x, y).value() for y in range(64) for x in range(64)]
    mean = sum(vals) / len(vals)
    sd = (sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5
    if sd < 4:
        probs.append("it is one flat colour (blank)" + (" — all black" if mean < 10 else ""))
    if probs:
        return "Check: PROBLEM: " + "; ".join(probs) + ". Make it again."
    return f"Check: OK ({img.width()}x{img.height()}, not blank)"


def check_cutout(path: Path) -> str:
    """A cut-out: a picture that opens, has see-through parts and a subject that is not see-through."""
    from PySide6.QtGui import QImage
    img = QImage(str(path))
    if img.isNull():
        return "Check: PROBLEM: the picture could not be opened. Make it again."
    if not img.hasAlphaChannel():
        return "Check: PROBLEM: it has no see-through background. Make it again."
    small = img.scaled(96, 96).convertToFormat(QImage.Format_ARGB32)
    a = [small.pixelColor(x, y).alpha() for y in range(96) for x in range(96)]
    clear, solid = sum(v < 16 for v in a) / len(a), sum(v > 240 for v in a) / len(a)
    if solid < 0.01:
        return "Check: PROBLEM: nothing is left (the whole picture is see-through)."
    if clear < 0.01:
        return "Check: PROBLEM: nothing was cut away (no see-through background)."
    return f"Check: OK ({img.width()}x{img.height()}, {clear:.0%} see-through, {solid:.0%} solid subject)"


def check_stem(path: Path, part: str, want_seconds: float) -> str:
    """One part of a split song: as long as the song; silent parts are possible (a song with no singing)."""
    secs = audio.duration(path)
    if secs <= 0.2:
        return f"Check: PROBLEM: {path.name} is empty or broken."
    if want_seconds and abs(secs - want_seconds) > max(1.0, 0.02 * want_seconds):
        return f"Check: PROBLEM: {path.name} is {secs:.0f} s, the song is {want_seconds:.0f} s."
    lv = loudness(path)
    if lv["mean"] < -50:
        return (f"Check: {path.name} is almost silent: the song may have no {part}" +
                (" (no singing)" if part == "vocals" else "") + ".")
    return f"Check: OK ({path.name}: {secs:.0f} s, loudness {lv['mean']:.0f} dB)"


def check_video(path: Path) -> str:
    secs = audio.duration(path)
    if secs <= 0.2:
        return "Check: PROBLEM: the video is empty or broken. Make it again."
    out = _run(["ffmpeg", "-v", "info", "-nostats", "-i", str(path), "-an", "-vf",
                "blackdetect=d=0.3:pix_th=0.08,freezedetect=n=0.002:d=0.8", "-f", "null", "-"], 600)
    black = sum(float(x) for x in re.findall(r"black_duration:([\d.]+)", out))
    frozen = sum(float(x) for x in re.findall(r"freeze_duration: ([\d.]+)", out))
    if len(re.findall(r"freeze_start", out)) > len(re.findall(r"freeze_end", out)):
        last = re.findall(r"freeze_start: ([\d.]+)", out)
        frozen += max(0.0, secs - float(last[-1])) if last else 0
    probs = []
    if black > 0.5 * secs:
        probs.append("it is mostly black")
    if frozen > 0.8 * secs:
        probs.append("nothing moves (a still picture)")
    if probs:
        return "Check: PROBLEM: " + "; ".join(probs) + ". Make it again with more motion described."
    return f"Check: OK ({secs:.1f} s, moves, not black)"


def _ts(t: float, sep: str = ",") -> str:
    h, rem = divmod(max(0.0, t), 3600)
    m, sec = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(sec):02d}{sep}{int((sec % 1) * 1000):03d}"


def transcribe(path: Path, careful: bool = False, stopped=None) -> dict:
    """What is said or sung in a sound or video file: {"text", "seconds", "segments": [[start, end, text]],
    "srt", "timed"} (Whisper on the CPU; careful = the small model instead of base). Raises RuntimeError."""
    model = WHISPER.with_name("ggml-small.bin") if careful else WHISPER
    if not model.is_file():
        model = WHISPER
    if not (model.is_file() and Path(LISTEN[0]).exists()):
        raise RuntimeError("the Whisper model is not installed (Downloads)")
    secs = audio.duration(path)
    raw = _run(LISTEN + [str(model), str(path), "0", "segments"], max(600, secs * 3), stopped)
    try:
        j = json.loads(raw.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise RuntimeError("Whisper did not finish: " + raw[-300:])
    segs = j.get("segments") or []
    j["srt"] = "".join(f"{i}\n{_ts(a)} --> {_ts(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(segs, 1))
    j["timed"] = "\n".join(f"[{_ts(a, '.')[3:8]}] {t}" for a, b, t in segs) + ("\n" if segs else "")
    return j
