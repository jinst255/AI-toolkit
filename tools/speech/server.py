"""Speech worker: Kokoro (read aloud) and Chatterbox (voice cloning). Local only.

    python server.py --port 47190 --out OUTPUTS/speech --voices HOME/voices

GET  /health                 -> {"ok": true}
GET  /voices?engine=kokoro   -> {"voices": [...]}
POST /speak {engine, text, voice, speed, exaggeration, cfg} -> {"path", "seconds"} or {"error"}

Chatterbox voices are only the WAV recordings the launcher made with the microphone (folder
--voices); there is no way to send other audio in. Its output carries Resemble's inaudible
Perth watermark, which marks it as AI-made.
"""
import argparse
import json
import os
import re
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
import soundfile as sf
import torch

DATA = Path(os.environ.get("AIKIT_DATA") or Path(__file__).resolve().parents[2])      # models and engines (on Linux: the kit's own folder)
KOKORO_DIR = DATA / "models" / "tts" / "Kokoro-82M"
CHATTERBOX_DIR = DATA / "models" / "tts" / "chatterbox"
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
LOCK = threading.Lock()
_models: dict = {}


def kokoro_pipeline(lang: str):
    if ("kokoro", lang) not in _models:
        from kokoro import KModel, KPipeline
        if "kokoro-model" not in _models:
            _models["kokoro-model"] = KModel(repo_id="hexgrad/Kokoro-82M", config=str(KOKORO_DIR / "config.json"),
                                             model=str(KOKORO_DIR / "kokoro-v1_0.pth")).to(DEVICE).eval()
        _models[("kokoro", lang)] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M",
                                              model=_models["kokoro-model"])
    return _models[("kokoro", lang)]


def kokoro_voices() -> list[str]:
    return sorted(p.stem for p in (KOKORO_DIR / "voices").glob("*.pt"))


def speak_kokoro(text: str, voice: str, speed: float) -> tuple[np.ndarray, int]:
    if voice not in kokoro_voices():
        voice = "af_heart"
    pipe = kokoro_pipeline(voice[0])  # 'a' = American, 'b' = British English
    chunks = [audio for _, _, audio in pipe(text, voice=str(KOKORO_DIR / "voices" / f"{voice}.pt"), speed=speed)]
    if not chunks:
        raise ValueError("there are no words to read in that text")
    return np.concatenate([c.cpu().numpy() if hasattr(c, "cpu") else c for c in chunks]), 24000


def chatterbox():
    if "chatterbox" not in _models:
        from chatterbox.tts import ChatterboxTTS
        _models["chatterbox"] = ChatterboxTTS.from_local(str(CHATTERBOX_DIR), DEVICE)
    return _models["chatterbox"]


def chunks(text: str, min_words: int = 6) -> list[str]:
    """Sentences to speak one at a time. Chatterbox often swallows a very short one ("Guess what?"
    came out as a 0.1 s blip in testing), so short sentences are joined to the next."""
    out, buf = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        buf = f"{buf} {sentence}".strip()
        if len(buf.split()) >= min_words:
            out.append(buf)
            buf = ""
    if buf:
        if out and len(buf.split()) < min_words:
            out[-1] += " " + buf
        else:
            out.append(buf)
    return out


def speak_chatterbox(text: str, voice: str, exaggeration: float, cfg: float, voices_dir: Path):
    ref = voices_dir / f"{voice}.wav"
    if not re.fullmatch(r"[a-z0-9]+", voice or "") or not ref.exists():
        raise ValueError("Record your voice first (the launcher's Record button).")
    m = chatterbox()
    pieces = []
    for sentence in chunks(text):
        wav = m.generate(sentence, audio_prompt_path=str(ref), exaggeration=exaggeration, cfg_weight=cfg)
        pieces.append(wav.squeeze(0).cpu().numpy())
        pieces.append(np.zeros(int(m.sr * 0.15), dtype=np.float32))
    return np.concatenate(pieces), m.sr


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/health":
            return self.reply({"ok": True, "device": DEVICE})
        if u.path == "/voices":
            eng = parse_qs(u.query).get("engine", ["kokoro"])[0]
            if eng == "chatterbox":
                return self.reply({"voices": sorted(p.stem for p in ARGS.voices.glob("*.wav"))})
            return self.reply({"voices": kokoro_voices()})
        self.reply({"error": "not found"}, 404)

    def do_POST(self):
        if urlparse(self.path).path != "/speak":
            return self.reply({"error": "not found"}, 404)
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        text = (req.get("text") or "").strip()[:5000]
        if not text:
            return self.reply({"error": "no text"})
        try:
            with LOCK:
                t0 = time.time()
                if req.get("engine") == "chatterbox":
                    audio, sr = speak_chatterbox(text, req.get("voice", ""), float(req.get("exaggeration", 0.5)),
                                                 float(req.get("cfg", 0.5)), ARGS.voices)
                else:
                    audio, sr = speak_kokoro(text, req.get("voice", "af_heart"), float(req.get("speed", 1.0)))
            name = time.strftime("%Y%m%d-%H%M%S") + f"-{req.get('engine', 'kokoro')}"
            path, n = ARGS.out / f"{name}.wav", 1
            while path.exists():             # two short texts in the same second must not overwrite each other
                n += 1
                path = ARGS.out / f"{name}-{n}.wav"
            sf.write(path, normalize(audio, sr), sr)
            self.reply({"path": str(path), "seconds": len(audio) / sr, "took": time.time() - t0})
        except Exception as e:
            traceback.print_exc()
            self.reply({"error": str(e)})


def normalize(audio, sr: int, target_db: float = -15.5, ceiling: float = 0.84):
    """Speech at a normal loudness. The voices come out about 10 dB quiet (around -26 dB average); this
    raises the spoken parts (silence is not counted) to about -15.5 dBFS RMS, which comes out near -16 LUFS,
    the usual level for speech, and rounds off the loudest peaks softly so they stay under -1.5 dB."""
    x = np.asarray(audio, dtype=np.float32).reshape(-1)
    if x.size == 0:
        return x
    frame = max(1, sr // 20)                                   # 50 ms
    n = x.size // frame
    if n == 0:
        return x
    rms = np.sqrt(np.mean(x[: n * frame].reshape(n, frame) ** 2, axis=1) + 1e-12)
    voiced = rms[rms > 10 ** (-50 / 20)]
    if voiced.size == 0:
        return x                                               # silence stays silence
    level = float(np.sqrt(np.mean(voiced ** 2)))
    gain = min(10 ** (target_db / 20) / level, 10 ** (20 / 20))   # at most +20 dB
    y = x * gain
    knee = 0.6 * ceiling
    over = np.abs(y) > knee
    if over.any():
        a = np.abs(y[over])
        y[over] = np.sign(y[over]) * (knee + (ceiling - knee) * np.tanh((a - knee) / (ceiling - knee)))
    return y


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=47190)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--voices", type=Path, required=True)
    ARGS = ap.parse_args()
    ARGS.out.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    ThreadingHTTPServer((os.environ.get("AIKIT_BIND", "127.0.0.1"), ARGS.port), Handler).serve_forever()
