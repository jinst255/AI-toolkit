"""Pictures, video and music through ComfyUI's API, built from ComfyUI's own templates
(FLUX.2 klein 4B distilled, Wan 2.2 14B with its 4-step LoRAs, ACE-Step 1.5 turbo) with the kit's presets."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import socket
import struct
import threading
import time
import urllib.request
import uuid
from pathlib import Path

from . import DATA, KIT, OUTPUTS, PORTS, peek, workflows

_here = threading.local()


def port() -> int:
    """The ComfyUI this thread talks to: the main one, or a helper on another graphics card (use)."""
    return getattr(_here, "port", None) or PORTS["comfy"]


def use(p: int | None) -> None:
    _here.port = p


def base() -> str:
    return f"http://127.0.0.1:{port()}"


CATALOG = json.loads((KIT / "catalog" / "catalog.json").read_text())
PRESETS = {m["id"]: {p["id"]: p for p in m["presets"]} for m in CATALOG["modes"]}
WAN_NEG = ("色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，"
           "残缺的，多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，三条腿，"
           "背景人很多，倒着走")


def upload(path: str) -> str:
    """Send a picture or song to ComfyUI's input folder; returns the name to use in LoadImage / LoadAudio."""
    data = Path(path).read_bytes()
    boundary = uuid.uuid4().hex
    # named after the content: editing the same song again and again stores it once
    name = f"{hashlib.sha1(data).hexdigest()[:16]}{Path(path).suffix.lower()}"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + \
        f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(base() + "/upload/image", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["name"]


TE_FILES = {"bf16": "qwen_3_4b.safetensors", "fp4": "qwen_3_4b_fp4_flux2.safetensors"}


def flux2_te() -> str:
    """The text encoder to use: the small fp4 one (tested against bf16 with the same seeds: same pictures,
    3.8 GB less RAM, faster load), else the full one if that is all there is."""
    d = DATA / "models" / "comfy" / "text_encoders"
    return next((k for k in ("fp4", "bf16") if (d / TE_FILES[k]).exists()), "fp4")


def flux2_klein(prompt: str, w: int, h: int, steps: int, seed: int, image: str | None, te: str = "bf16") -> dict:
    g = {
        "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": "flux-2-klein-4b-fp8.safetensors", "weight_dtype": "default"}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": TE_FILES[te], "type": "flux2", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": "flux2-vae.safetensors"}},
        "pos": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["clip", 0]}},
        "neg": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["pos", 0]}},
        "noise": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "sampler": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "out": {"class_type": "SaveImage", "inputs": {"images": ["decode", 0], "filename_prefix": "pictures/picture"}},
        "decode": {"class_type": "VAEDecode", "inputs": {"samples": ["sample", 0], "vae": ["vae", 0]}},
        "sample": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["noise", 0], "guider": ["guider", 0],
                   "sampler": ["sampler", 0], "sigmas": ["sigmas", 0], "latent_image": ["latent", 0]}},
    }
    if image:  # edit: the picture becomes a reference, output keeps its size (about 1 megapixel)
        g.update({
            "load": {"class_type": "LoadImage", "inputs": {"image": image}},
            "scale": {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": ["load", 0], "upscale_method": "lanczos",
                                                                          "megapixels": w * h / 1e6, "resolution_steps": 16}},
            "size": {"class_type": "GetImageSize", "inputs": {"image": ["scale", 0]}},
            "enc": {"class_type": "VAEEncode", "inputs": {"pixels": ["scale", 0], "vae": ["vae", 0]}},
            "rpos": {"class_type": "ReferenceLatent", "inputs": {"conditioning": ["pos", 0], "latent": ["enc", 0]}},
            "rneg": {"class_type": "ReferenceLatent", "inputs": {"conditioning": ["neg", 0], "latent": ["enc", 0]}},
            "latent": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": ["size", 0], "height": ["size", 1], "batch_size": 1}},
            "sigmas": {"class_type": "Flux2Scheduler", "inputs": {"steps": steps, "width": ["size", 0], "height": ["size", 1]}},
            "guider": {"class_type": "CFGGuider", "inputs": {"model": ["unet", 0], "positive": ["rpos", 0], "negative": ["rneg", 0], "cfg": 1.0}},
        })
    else:
        g.update({
            "latent": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
            "sigmas": {"class_type": "Flux2Scheduler", "inputs": {"steps": steps, "width": w, "height": h}},
            "guider": {"class_type": "CFGGuider", "inputs": {"model": ["unet", 0], "positive": ["pos", 0], "negative": ["neg", 0], "cfg": 1.0}},
        })
    return g


def tiled_decode(samples: list) -> dict:
    """Video frames are decoded in pieces. A whole 1280x704 clip does not fit in 8 GB, and ComfyUI's own
    fallback to pieces misses the out-of-memory error of its dynamic VRAM loader ("VRAM grow failed")."""
    return {"class_type": "VAEDecodeTiled", "inputs": {"samples": samples, "vae": ["vae", 0], "tile_size": 512,
                                                        "overlap": 64, "temporal_size": 32, "temporal_overlap": 8}}


def wan22_14b(prompt: str, w: int, h: int, frames: int, steps: int, seed: int, image: str | None) -> dict:
    """Wan 2.2 14B: two experts (high noise, then low noise), from words (t2v) or from a starting picture (i2v,
    its own pair of models). With 8 steps or fewer it uses the lightx2v 4-step LoRAs (Apache-2.0): no negative
    prompt (cfg 1), half the steps on each expert."""
    half = steps // 2
    fast = steps <= 8
    kind = "i2v" if image else "t2v"
    g = {
        "hi": {"class_type": "UNETLoader", "inputs": {"unet_name": f"wan2.2_{kind}_high_noise_14B_fp8_scaled.safetensors", "weight_dtype": "default"}},
        "lo": {"class_type": "UNETLoader", "inputs": {"unet_name": f"wan2.2_{kind}_low_noise_14B_fp8_scaled.safetensors", "weight_dtype": "default"}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": "wan_2.1_vae.safetensors"}},
        "pos": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["clip", 0]}},
        "neg": {"class_type": "CLIPTextEncode", "inputs": {"text": WAN_NEG, "clip": ["clip", 0]}},
        "shi": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["hi", 0], "shift": 8.0}},
        "slo": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["lo", 0], "shift": 8.0}},
        "latent": {"class_type": "EmptyHunyuanLatentVideo", "inputs": {"width": w, "height": h, "length": frames, "batch_size": 1}},
        "s1": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["shi", 0], "add_noise": "enable", "noise_seed": seed,
               "steps": steps, "cfg": 3.5, "sampler_name": "euler", "scheduler": "simple", "positive": ["pos", 0],
               "negative": ["neg", 0], "latent_image": ["latent", 0], "start_at_step": 0, "end_at_step": half,
               "return_with_leftover_noise": "enable"}},
        "s2": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["slo", 0], "add_noise": "disable", "noise_seed": seed,
               "steps": steps, "cfg": 3.5, "sampler_name": "euler", "scheduler": "simple", "positive": ["pos", 0],
               "negative": ["neg", 0], "latent_image": ["s1", 0], "start_at_step": half, "end_at_step": 10000,
               "return_with_leftover_noise": "disable"}},
        "decode": tiled_decode(["s2", 0]),
        "video": {"class_type": "CreateVideo", "inputs": {"images": ["decode", 0], "fps": 16.0}},
        "out": {"class_type": "SaveVideo", "inputs": {"video": ["video", 0], "filename_prefix": "videos/video",
                                                       "format": "auto", "format.codec": "auto"}},
    }
    if image:                            # the picture becomes the first frame; the conditioning carries it
        g["load"] = {"class_type": "LoadImage", "inputs": {"image": image}}
        g["latent"] = {"class_type": "WanImageToVideo", "inputs": {"positive": ["pos", 0], "negative": ["neg", 0],
                       "vae": ["vae", 0], "width": w, "height": h, "length": frames, "batch_size": 1,
                       "start_image": ["load", 0]}}
        for k in ("s1", "s2"):
            g[k]["inputs"].update(positive=["latent", 0], negative=["latent", 1])
        g["s1"]["inputs"]["latent_image"] = ["latent", 2]
    if fast:
        for key, name in (("hi", WAN14_LORAS[kind][0]), ("lo", WAN14_LORAS[kind][1])):
            g[f"{key}l"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": [key, 0], "lora_name": name,
                                                                             "strength_model": 1.0}}
        g["shi"]["inputs"].update(model=["hil", 0], shift=5.0)
        g["slo"]["inputs"].update(model=["lol", 0], shift=5.0)
        for k in ("s1", "s2"):
            g[k]["inputs"]["cfg"] = 1.0
    return g


WAN14_LORAS = {"t2v": ("wan2.2_t2v_A14b_high_noise_lora_rank64_lightx2v_4step_1217.safetensors",
                       "wan2.2_t2v_A14b_low_noise_lora_rank64_lightx2v_4step_1217.safetensors"),
               "i2v": ("wan2.2_i2v_A14b_high_noise_lora_rank64_lightx2v_4step_1022.safetensors",
                       "wan2.2_i2v_A14b_low_noise_lora_rank64_lightx2v_4step_1022.safetensors")}


def video_size(w: int, h: int, picture: str | None) -> tuple[int, int]:
    """The preset's size, turned to match a starting picture: tall pictures make tall clips, near-square ones
    square clips of about the same area (sides in steps of 16, as Wan needs). ComfyUI crops the rest."""
    if not picture:
        return w, h
    try:
        from PySide6.QtGui import QImageReader
        size = QImageReader(picture).size()
        pw, ph = size.width(), size.height()
    except Exception:
        return w, h
    if pw <= 0 or ph <= 0:
        return w, h
    if ph > pw * 1.15:
        return min(w, h), max(w, h)
    if pw > ph * 1.15:
        return max(w, h), min(w, h)
    side = int((w * h) ** 0.5) // 16 * 16
    return side, side


KEYS = [f"{r} {q}" for q in ("major", "minor") for r in ("C", "C#", "Db", "D", "D#", "Eb", "E", "F", "F#", "Gb", "G",
                                                          "G#", "Ab", "A", "A#", "Bb", "B")]
SONG_LANGS = ["en", "es", "fr", "de", "it", "pt", "nl", "sv", "pl", "ru", "uk", "tr", "ar", "hi", "ja", "ko", "zh",
              "unknown"]


def ace_step_15(tags: str, lyrics: str, seconds: float, steps: int, seed: int, song: dict | None = None,
                op: str = "make", source: str | None = None, start: float = 0.0, end: float = 0.0,
                source_seconds: float = 0.0, change: float = 1.0, codes: bool | None = None, ref: bool = True) -> dict:
    """ACE-Step 1.5 turbo. op:
    make      a new song of `seconds`
    continue  the source (from `start`, `source_seconds` long) plus `seconds` more, made to follow on from it
    redo      the source song with start..end made again (the rest is kept)
    remix     a cover: a new song in the style of `tags` that follows the source's melody and structure
              (ACE-Step 1.5's own cover mode); `change` 0.5..1 says how far it may go from the source"""
    song = song or {}
    total = seconds
    if op == "continue":
        total = source_seconds + seconds
    elif op in ("redo", "remix"):
        total = source_seconds
    g = {
        "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": "acestep_v1.5_turbo.safetensors", "weight_dtype": "default"}},
        "clip": {"class_type": "DualCLIPLoader", "inputs": {"clip_name1": "qwen_0.6b_ace15.safetensors",
                 "clip_name2": "qwen_1.7b_ace15.safetensors", "type": "ace", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": "ace_1.5_vae.safetensors"}},
        "shift": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["unet", 0], "shift": 3.0}},
        "pos": {"class_type": "TextEncodeAceStepAudio1.5", "inputs": {
            "clip": ["clip", 0], "tags": tags, "lyrics": lyrics or "[instrumental]", "seed": seed,
            "bpm": int(song.get("bpm") or 120), "duration": float(total),
            "timesignature": str(song.get("beats") or "4"), "language": song.get("language") or "en",
            "keyscale": song.get("key") if song.get("key") in KEYS else "C major",
            # the planning model writes the song's outline. Measured (docs/song-tools.md): a continuation without it
            # fades out to silence; for redo it changed nothing but took 3x as long; a cover follows the song instead
            "generate_audio_codes": op in ("make", "continue") if codes is None else codes, "cfg_scale": 2.0, "temperature": 0.85, "top_p": 0.9,
            "top_k": 0, "min_p": 0.0}},
        "neg": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["pos", 0]}},
        "latent": {"class_type": "EmptyAceStep1.5LatentAudio", "inputs": {"seconds": float(seconds), "batch_size": 1}},
        "sample": {"class_type": "KSampler", "inputs": {"model": ["shift", 0], "seed": seed, "steps": steps, "cfg": 1.0,
                   "sampler_name": "euler", "scheduler": "simple", "positive": ["pos", 0], "negative": ["neg", 0],
                   "latent_image": ["latent", 0], "denoise": 1.0}},
        "decode": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["sample", 0], "vae": ["vae", 0]}},
        "out": {"class_type": "SaveAudioMP3", "inputs": {"audio": ["decode", 0], "filename_prefix": "music/song", "quality": "V0"}},
    }
    if op == "make":
        return g
    g["load"] = {"class_type": "LoadAudio", "inputs": {"audio": source}}
    g["enc"] = {"class_type": "VAEEncodeAudio", "inputs": {"audio": ["load", 0], "vae": ["vae", 0]}}
    if op == "continue":                 # from where the music stops (silence at the end is left out)
        g["trim"] = {"class_type": "TrimAudioDuration", "inputs": {"audio": ["load", 0], "start_index": float(start),
                                                                     "duration": float(source_seconds)}}
        g["enc"]["inputs"]["audio"] = ["trim", 0]
        g["cat"] = {"class_type": "LatentConcat", "inputs": {"samples1": ["enc", 0], "samples2": ["latent", 0], "dim": "x"}}
        g["mask"] = {"class_type": "KitAudioMask", "inputs": {"samples": ["cat", 0], "start": float(source_seconds),
                                                              "end": 0.0, "fade": 1.5}}
        g["sample"]["inputs"]["latent_image"] = ["mask", 0]
    else:
        del g["latent"]                  # the song itself is the starting point
    if op == "redo":
        g["mask"] = {"class_type": "KitAudioMask", "inputs": {"samples": ["enc", 0], "start": float(start),
                                                              "end": float(end), "fade": 1.5}}
        g["sample"]["inputs"]["latent_image"] = ["mask", 0]
    elif op == "remix":
        if ref:
            g["ref"] = {"class_type": "ReferenceTimbreAudio", "inputs": {"conditioning": ["pos", 0], "latent": ["enc", 0]}}
            g["sample"]["inputs"]["positive"] = ["ref", 0]
        g["sample"]["inputs"]["latent_image"] = ["enc", 0]
        g["sample"]["inputs"]["denoise"] = max(0.2, min(1.0, float(change)))
    g["out"]["inputs"]["filename_prefix"] = f"music/song-{op}"
    return g


def upscale_graph(img: str, scale: int) -> dict:
    """Real-ESRGAN x4 (in tiles, so it fits any card), then halved again for x2."""
    g = {"1": {"class_type": "LoadImage", "inputs": {"image": img}},
         "2": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": "RealESRGAN_x4plus.pth"}},
         "3": {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]}}}
    last = ["3", 0]
    if scale == 2:
        g["4"] = {"class_type": "ImageScaleBy", "inputs": {"image": ["3", 0], "upscale_method": "lanczos",
                                                          "scale_by": 0.5}}
        last = ["4", 0]
    g["9"] = {"class_type": "SaveImage", "inputs": {"images": last, "filename_prefix": "upscaled"}}
    return g


HOLDS: dict[int, str] = {}       # port -> what the ComfyUI there has loaded: "image", "video" or "music" (for the memory view)
CHOSEN: dict[str, str] = {}      # page -> the model you added that is chosen there (workflows.py); the Agent uses it too


def build(job: dict) -> dict:
    if job["mode"] == "upscale":
        job["seed_used"] = None
        return upscale_graph(upload(job["image"]), int(job.get("scale") or 4))
    wf = workflows.get(job["workflow"]) if job.get("workflow") else None
    if job.get("workflow") and not wf:
        raise RuntimeError("That model was removed. Choose another one above.")
    p = {} if wf else PRESETS[job["mode"]][job["preset"]]
    seed = job.get("seed") if job.get("seed") is not None else random.randrange(2**48)
    job["seed_used"] = seed          # shown to the user and kept with the result, to make it again
    img = upload(job["image"]) if job.get("image") else None
    if wf:
        job["out_node"] = wf["bind"]["out"]
        return workflows.build(wf, job, seed, img)
    if job["mode"] == "image":       # a task may ask for another shape than the presets
        return flux2_klein(job["prompt"], job.get("width") or p["width"], job.get("height") or p["height"], p["steps"],
                           seed, img, job.get("te") or flux2_te())
    if job["mode"] == "video":
        w, h = video_size(p["width"], p["height"], job.get("image"))
        return wan22_14b(job["prompt"], w, h, p["frames"], p["steps"], seed, img)
    src = upload(job["source"]) if job.get("source") else None
    return ace_step_15(job["prompt"], job.get("lyrics", ""), float(job.get("seconds") or p["seconds"]), p["steps"], seed,
                       song=job.get("song"), op=job.get("op", "make"), source=src, start=job.get("start", 0.0),
                       end=job.get("end", 0.0), source_seconds=job.get("source_seconds", 0.0),
                       change=job.get("change", 1.0), codes=job.get("codes"),
                       ref=job.get("ref", True))


# ---------------------------------------------------------------- tiny websocket client (progress)
def _ws_connect(path: str) -> socket.socket:
    s = socket.create_connection(("127.0.0.1", port()), timeout=5)
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        buf += s.recv(4096)
    return s


def _ws_recv(s: socket.socket) -> str | None:
    def exact(n):
        b = b""
        while len(b) < n:
            c = s.recv(n - len(b))
            if not c:
                raise ConnectionError
            b += c
        return b
    h = exact(2)
    op, n = h[0] & 0x0F, h[1] & 0x7F
    if n == 126:
        n = struct.unpack(">H", exact(2))[0]
    elif n == 127:
        n = struct.unpack(">Q", exact(8))[0]
    data = exact(n)
    if op == 2:                          # binary: a preview frame of the picture being made
        return data
    return data.decode("utf-8", "replace") if op == 1 else None


def _preview(data: bytes) -> bytes | None:
    """The image in a ComfyUI binary message (1 = preview image, 4 = preview image with metadata)."""
    if len(data) < 8:
        return None
    kind = struct.unpack(">I", data[:4])[0]
    if kind == 1:
        return data[8:]
    if kind == 4:
        n = struct.unpack(">I", data[4:8])[0]
        return data[8 + n:]
    return None


VULKAN: str | None = None      # the AMD card's Vulkan name while ComfyUI runs for one (set by start_comfy)


LOADERS = {"UNETLoader": ("unet_name",), "CLIPLoader": ("clip_name",), "DualCLIPLoader": ("clip_name1", "clip_name2"),
           "VAELoader": ("vae_name",), "LoraLoaderModelOnly": ("lora_name",), "UpscaleModelLoader": ("model_name",)}


def missing_models(graph: dict) -> None:
    """Say in plain words which download a job needs, before ComfyUI answers "value not in list"."""
    root = DATA / "models" / "comfy"
    want = {v["inputs"][k] for v in graph.values() for k in LOADERS.get(v.get("class_type"), ())
            if isinstance(v.get("inputs", {}).get(k), str)}
    gone = [n for n in sorted(want) if not any(root.glob(f"*/{n}")) and not any(root.glob(f"*/*/{n}"))]
    if not gone:
        return
    items = []
    from .downloads import load_catalog
    for item in load_catalog()["downloads"]:
        if any(Path(f["dest"]).name in gone for f in item["files"]) and item["title"] not in items:
            items.append(item["title"])
    raise RuntimeError(("Not downloaded yet: " + ", ".join(items) if items else "Missing model files: " + ", ".join(gone))
                       + ". Get it in Downloads (top right), or pick another preset.")


def _plain(msg: str) -> str:
    """ComfyUI's error, with the graphics-card-full case said in plain words."""
    if "out of memory" in msg.lower() or "OutOfMemory" in msg:
        return ("The graphics card ran out of memory. Pick a smaller preset, set \u201cIf it does not fit\u201d to Low "
                "graphics memory mode in Advanced, or close other programs that use the card.")
    return msg[:400]


def run_job(job: dict, emit, worker) -> None:
    if VULKAN and job.get("workflow"):
        raise RuntimeError("Models you added run on NVIDIA cards (or, very slowly, the processor). For the AMD card choose the kit's own model.")
    if VULKAN and job["mode"] in ("image", "video", "upscale", "music"):
        from . import vkmedia
        return vkmedia.run_job(job, emit, worker, VULKAN)
    emit("step", "Preparing")
    graph = build(job)
    missing_models(graph)
    if port() != PORTS["comfy"]:                 # several number their files in one folder: never the same name twice
        for node in graph.values():
            if "filename_prefix" in node.get("inputs", {}):
                node["inputs"]["filename_prefix"] += f"_c{port() % 100}"
    if job.get("note"):
        emit("step", job["note"])
    HOLDS[port()] = "image" if job["mode"] == "upscale" else job["mode"]
    cid = uuid.uuid4().hex
    ws = None
    try:
        ws = _ws_connect(f"/ws?clientId={cid}")
    except OSError:
        pass
    req = urllib.request.Request(base() + "/prompt", data=json.dumps({"prompt": graph, "client_id": cid}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            pid = json.load(r)["prompt_id"]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"ComfyUI refused the job: {e.read().decode()[:400]}")
    emit("step", "Loading the model (first time takes longest)")
    t_last, stepped = 0.0, False
    while True:
        if worker.cancelled:
            urllib.request.urlopen(urllib.request.Request(base() + "/interrupt", data=b"", method="POST"), timeout=10)
            raise RuntimeError("stopped")
        if ws:
            try:
                ws.settimeout(1.0)
                msg = _ws_recv(ws)
                if isinstance(msg, bytes):
                    img = _preview(msg)
                    if img:
                        peek.frame(job["mode"], img)
                elif msg:
                    m = json.loads(msg)
                    if m.get("type") == "progress":
                        d = m["data"]
                        emit("progress", d["value"] / max(d["max"], 1))
                        emit("step", f"Step {d['value']} of {d['max']}")
                        stepped = True
                        if job["mode"] == "music":
                            peek.sound("music", d["value"] / max(d["max"], 1), f"step {d['value']} of {d['max']}")
                    elif m.get("type") == "executing" and (m.get("data") or {}).get("node") is None \
                            and (m.get("data") or {}).get("prompt_id") == pid:
                        pass
                    elif m.get("type") == "execution_error":
                        raise RuntimeError(_plain(m["data"].get("exception_message", "ComfyUI error")))
            except (socket.timeout, TimeoutError):
                pass
            except ConnectionError:
                ws = None
        else:
            time.sleep(1)
        if job["mode"] == "music" and not stepped:       # loading, planning: still at work
            peek.sound("music", -1, "writing the song")
        if time.time() - t_last > 2:
            t_last = time.time()
            with urllib.request.urlopen(f"{base()}/history/{pid}", timeout=10) as r:
                h = json.load(r).get(pid)
            if h and h.get("status", {}).get("completed") is not None or (h and h.get("outputs")):
                st = h.get("status", {})
                if st.get("status_str") == "error":
                    msgs = [x for x in st.get("messages", []) if x[0] == "execution_error"]
                    raise RuntimeError(_plain(msgs[0][1].get("exception_message", "error")) if msgs else "ComfyUI error")
                done = h.get("outputs", {})
                for out in [done[job["out_node"]]] if job.get("out_node") in done else done.values():
                    for kind in ("images", "videos", "gifs", "audio"):
                        for f in out.get(kind, []):
                            path = OUTPUTS / "media" / f.get("subfolder", "") / f["filename"]
                            emit("result", str(path))
                            peek.done(job["mode"])
                            return
                raise RuntimeError("finished without an output file")
