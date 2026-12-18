"""Split a song into stems with Demucs (htdemucs): vocals, drums, bass and other, as WAV files.
    python split.py <models dir> <song> <out dir> [--device cpu|cuda]
Prints JSON: {"stems": {name: path}, "seconds"}."""
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
from demucs.apply import apply_model
from demucs.pretrained import get_model

t0 = time.time()
repo, src, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
dev = sys.argv[sys.argv.index("--device") + 1] if "--device" in sys.argv else "cpu"
(repo / "htdemucs.yaml").write_text("models: ['955717e8']\n") if not (repo / "htdemucs.yaml").exists() else None
torch.set_num_threads(6)
model = get_model("htdemucs", repo=repo)
model.eval()
sr = model.samplerate
raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", src, "-ac", "2", "-ar", str(sr), "-f", "f32le", "-"],
                     capture_output=True, check=True).stdout
wav = torch.from_numpy(np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).T.copy())
ref = wav.mean(0)
wav = (wav - ref.mean()) / (ref.std() + 1e-8)
with torch.no_grad():
    stems = apply_model(model, wav[None], device=dev, split=True, overlap=0.25, progress=False)[0]
stems = stems * (ref.std() + 1e-8) + ref.mean()
out.mkdir(parents=True, exist_ok=True)
paths = {}
for name, s in zip(model.sources, stems):
    p = out / f"{Path(src).stem}-{name}.wav"
    data = s.clamp(-1, 1).T.contiguous().numpy().astype(np.float32).tobytes()
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", "-",
                    "-c:a", "pcm_s16le", str(p)], input=data, check=True)
    paths[name] = str(p)
print(json.dumps({"stems": paths, "seconds": round(time.time() - t0, 1)}))
