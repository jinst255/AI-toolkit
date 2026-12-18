"""Write down what is said or sung in an audio file (whisper.cpp on the processor), as JSON on stdout.
Used by the agent to check its own speech and songs: python listen.py <model.bin> <audio> [seconds] [segments]
("segments": also each part with its start and end in seconds, for subtitles; 0 seconds = the whole file)."""
import json
import subprocess
import sys
import tempfile

import numpy as np
from pywhispercpp.model import Model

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
