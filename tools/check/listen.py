"""Write down what is said or sung in an audio file (whisper.cpp on the processor), as JSON on stdout.
Used by the agent to check its own speech and songs: python listen.py <model.bin> <audio> [seconds] [segments]
("segments": also each part with its start and end in seconds, for subtitles; 0 seconds = the whole file)."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def windows(model: str, path: str, limit: float) -> dict:
    """whisper.cpp's own program: it has a library for every kind of processor. (pywhispercpp for Windows needs AVX2 and stops without a word
    on a processor that has none.)"""
    exe = Path(os.environ["AIKIT_DATA"]) / "engines" / "whisper" / "whisper-cli.exe"
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "a.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", path] + (["-t", str(limit)] if limit else []) +
                       ["-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)], check=True)
        r = subprocess.run([str(exe), "-m", model, "-f", str(wav), "-l", "auto", "-t", "6", "-np", "-ng", "-oj", "-of", str(wav)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        out = Path(str(wav) + ".json")
        if r.returncode or not out.is_file():
            raise SystemExit("whisper.cpp stopped: " + (r.stderr or r.stdout).strip()[-300:])
        parts = json.loads(out.read_text(encoding="utf-8", errors="replace"))["transcription"]
        seconds = (wav.stat().st_size - 44) / 32000
    return {"text": " ".join(p["text"].strip() for p in parts).strip(), "seconds": seconds,
            "segments": [[p["offsets"]["from"] / 1000, p["offsets"]["to"] / 1000, p["text"].strip()] for p in parts if p["text"].strip()]}


if os.name == "nt":
    got = windows(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 0)
    if sys.argv[4:5] != ["segments"]:
        del got["segments"]
    print(json.dumps(got))
    sys.exit()

import numpy as np  # noqa: E402
from pywhispercpp.model import Model  # noqa: E402

model, path = sys.argv[1], sys.argv[2]
limit = float(sys.argv[3]) if len(sys.argv) > 3 else 0
want_segments = len(sys.argv) > 4 and sys.argv[4] == "segments"
with tempfile.TemporaryDirectory() as d:
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", path] + (["-t", str(limit)] if limit else []) + \
        ["-ac", "1", "-ar", "16000", "-f", "f32le"]
    raw = subprocess.run(cmd + ["-"], capture_output=True, check=True).stdout
audio = np.frombuffer(raw, dtype=np.float32)
m = Model(model, redirect_whispercpp_logs_to=None, n_threads=6, print_progress=False, print_realtime=False)
segs = m.transcribe(audio, language="auto")
out = {"text": " ".join(s.text.strip() for s in segs).strip(), "seconds": len(audio) / 16000}
if want_segments:
    out["segments"] = [[s.t0 / 100, s.t1 / 100, s.text.strip()] for s in segs if s.text.strip()]
print(json.dumps(out))
