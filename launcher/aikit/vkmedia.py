"""Pictures, video, bigger pictures and songs on graphics cards without CUDA (AMD, also old ones without tensor
cores) through Vulkan: stable-diffusion.cpp (FLUX.2 klein 4B, Wan 2.2 14B, Real-ESRGAN, same model files as
ComfyUI) and acestep.cpp (ACE-Step 1.5 turbo, its own GGUF files). Same jobs and results as comfy.run_job."""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import DATA, KIT, OUTPUTS, peek, plat

SD = DATA / "engines" / "sd.cpp" / "vulkan"
ACE = DATA / "engines" / "acestep.cpp" / "vulkan"
M = DATA / "models" / "comfy"
ACE_MODELS = DATA / "models" / "acestep"
ACE_FILES = ("Qwen3-Embedding-0.6B-Q8_0.gguf", "acestep-5Hz-lm-1.7B-Q8_0.gguf", "acestep-v15-turbo-Q8_0.gguf",
             "vae-BF16.gguf")
CATALOG = json.loads((KIT / "catalog" / "catalog.json").read_text())
PRESETS = {m["id"]: {p["id"]: p for p in m["presets"]} for m in CATALOG["modes"]}
STEP = re.compile(r"(\d+)/(\d+)\s*-\s*[\d.]+\s*(?:s/it|it/s)")


def sd_ok() -> bool:
    return plat.program(SD / "sd-cli").exists()


def ace_ok() -> bool:
    return plat.program(ACE / "ace-synth").exists() and all((ACE_MODELS / f).exists() for f in ACE_FILES)


def why_not(job: dict) -> str | None:
    """None if this job runs here; otherwise what to do instead (shown to the user)."""
    mode = job["mode"]
    if mode in ("image", "video", "upscale") and not sd_ok():
        return "stable-diffusion.cpp (engines/sd.cpp) is not installed."
    if mode == "music":
        if not ace_ok():
            return "Songs on this card need “ACE-Step 1.5 for AMD cards” from Downloads."
        if job.get("op", "make") == "continue":
            return ("Continue needs an NVIDIA card; here, select the end of the song and use Redo part, or untick the "
                    "card to continue it on the processor (slow).")
    return None


def _new(folder: str, stem: str, ext: str) -> Path:
    d = OUTPUTS / "media" / folder
    d.mkdir(parents=True, exist_ok=True)
    n = 1 + max([int(m.group(1)) for f in d.glob(f"{stem}_*{ext}") if (m := re.search(r"_(\d+)_?\.", f.name))],
                default=0)
    return d / f"{stem}_{n:05d}_{ext}"


def _run(cmd: list[str], lib: Path, emit, worker, label: str, cwd: Path | None = None) -> str:
    """Run one program, passing on its step counter; Stop ends it. Returns its output (for errors)."""
    env = dict(os.environ, LD_LIBRARY_PATH=str(lib))
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=cwd,
                         start_new_session=True)
    tail: list[str] = []
    buf = b""
    while True:
        if worker.cancelled:
            p.terminate()
            p.wait(10)
            raise RuntimeError("stopped")
        ch = p.stdout.read1(4096) if hasattr(p.stdout, "read1") else p.stdout.read(1)
        if not ch:
            break
        buf += ch
        parts = re.split(rb"[\r\n]", buf)
        buf = parts.pop()
        for raw in parts:
            line = raw.decode(errors="replace").strip()
            if not line:
                continue
            tail = (tail + [line])[-30:]
            m = STEP.search(line)
            if m:
                a, b = int(m.group(1)), max(int(m.group(2)), 1)
                emit("progress", a / b)
                emit("step", f"{label}: step {a} of {b}")
            elif "loading" in line.lower() and "tensors" in line.lower():
                emit("step", f"{label}: loading the model")
    p.wait()
    out = "\n".join(tail)
    if p.returncode != 0:
        err = next((ln for ln in reversed(tail) if "[E]" in ln or "FATAL" in ln or "rror" in ln), tail[-1] if tail else "")
        raise RuntimeError(f"{label} failed: {err[:300]}")
    return out


def run_job(job: dict, emit, worker, device: str) -> None:
    """device: the ggml name of the card, e.g. Vulkan0."""
    reason = why_not(job)
    if reason:
        raise RuntimeError(reason)
    emit("step", "Preparing (Vulkan)")
    mode = job["mode"]
    p = PRESETS.get(mode, {}).get(job.get("preset"), {})
    seed = job.get("seed") if job.get("seed") is not None else random.randrange(2**31)
    job["seed_used"] = None if mode == "upscale" else seed
    sd = [str(plat.program(SD / "sd-cli")), "--backend", device, "--seed", str(seed)]
    if mode == "image":
        out = _new("pictures", "picture_vk", ".png")
        cmd = sd + ["--diffusion-model", str(M / "diffusion_models" / "flux-2-klein-4b-fp8.safetensors"),
                    "--vae", str(M / "vae" / "flux2-vae.safetensors"),
                    "--llm", str(M / "text_encoders" / "qwen_3_4b.safetensors"),
                    "-p", job["prompt"], "--cfg-scale", "1.0", "--steps", str(p.get("steps", 4)),
                    "-W", str(job.get("width") or p.get("width", 1024)),
                    "-H", str(job.get("height") or p.get("height", 1024)), "-o", str(out)]
        if job.get("image"):
            cmd += ["-r", job["image"]]          # FLUX.2 klein edits with the picture as a reference
        _run(cmd, SD, emit, worker, "Picture")
    elif mode == "video":
        out = _new("videos", "video_vk", ".mp4")
        raw = out.with_suffix(".webm")
        from .comfy import WAN14_LORAS, video_size
        kind = "i2v" if job.get("image") else "t2v"      # Wan 2.2 14B: high-noise expert, then low-noise expert
        hi, lo = (Path(n).stem for n in WAN14_LORAS[kind])
        w, h = video_size(p.get("width", 832), p.get("height", 480), job.get("image"))
        cmd = sd + ["-M", "vid_gen",
                    "--high-noise-diffusion-model",
                    str(M / "diffusion_models" / f"wan2.2_{kind}_high_noise_14B_fp8_scaled.safetensors"),
                    "--diffusion-model", str(M / "diffusion_models" / f"wan2.2_{kind}_low_noise_14B_fp8_scaled.safetensors"),
                    "--vae", str(M / "vae" / "wan_2.1_vae.safetensors"),
                    "--t5xxl", str(M / "text_encoders" / "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
                    "--lora-model-dir", str(M / "loras"),       # the lightx2v 4-step LoRAs, one per expert
                    "-p", f"{job['prompt']} <lora:{lo}:1> <lora:|high_noise|{hi}:1>",
                    "--cfg-scale", "1.0", "--flow-shift", "5.0", "--sampling-method", "euler",
                    "--steps", str(p.get("steps", 4)), "-W", str(w), "-H", str(h),
                    "--video-frames", str(p.get("frames", 33)), "--fps", "16",
                    "--offload-to-cpu", "--vae-tiling", "-o", str(raw)]
        if job.get("image"):
            cmd += ["-i", job["image"]]
        _run(cmd, SD, emit, worker, "Video")
        emit("step", "Saving the video")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(raw), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "18", str(out)], check=True)
        raw.unlink(missing_ok=True)
    elif mode == "upscale":
        out = _new("pictures", "upscaled_vk", ".png")
        big = out.with_name(out.stem + "_x4.png")
        _run(sd + ["-M", "upscale", "--upscale-model", str(M / "upscale_models" / "RealESRGAN_x4plus.pth"),
                   "-i", job["image"], "-o", str(big)], SD, emit, worker, "Making it bigger")
        scale = int(job.get("scale") or 4)
        if scale == 4:
            big.rename(out)
        else:                                   # Real-ESRGAN makes 4×; smaller is a clean resize of that
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(big), "-vf",
                            f"scale=iw*{scale}/4:ih*{scale}/4:flags=lanczos", str(out)], check=True)
            big.unlink(missing_ok=True)
    elif mode == "music":
        out = _song(job, p, seed, emit, worker, device)
    else:
        raise RuntimeError(f"{mode} does not run through Vulkan")
    emit("result", str(out))
    peek.done(mode)


def _song(job: dict, p: dict, seed: int, emit, worker, device: str) -> Path:
    song = job.get("song") or {}
    op = job.get("op", "make")
    seconds = float(job.get("seconds") or p.get("seconds", 30))
    if op in ("redo", "remix"):
        seconds = float(job.get("source_seconds") or seconds)
    req = {"lm_model": ACE_FILES[1], "synth_model": ACE_FILES[2], "caption": job["prompt"],
           "lyrics": job.get("lyrics") or "[Instrumental]", "duration": seconds, "seed": seed, "lm_seed": seed,
           "inference_steps": int(p.get("steps", 8)), "guidance_scale": 1.0, "shift": 3.0,
           "bpm": int(song.get("bpm") or 120), "keyscale": song.get("key") or "C major",
           "timesignature": str(song.get("beats") or "4"), "vocal_language": song.get("language") or "en",
           "output_format": "mp3"}
    extra: list[str] = []
    if op == "redo":
        req.update(task_type="repaint", repainting_start=float(job["start"]), repainting_end=float(job["end"]))
        extra = ["--src-audio", job["source"]]
    elif op == "remix":
        req.update(task_type="cover", audio_cover_strength=float(job.get("change", 1.0)))
        extra = ["--src-audio", job["source"]]
    work = DATA / "home" / "tmp" / f"ace-{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    (work / "song.json").write_text(json.dumps(req))
    peek.sound("music", -1, "writing the song")
    common = ["--models", str(ACE_MODELS), "--device", device]
    if op == "make":                             # the planner writes the song's codes first (as ComfyUI does)
        _run([str(plat.program(ACE / "ace-lm")), *common, "--request", "song.json"], ACE, emit, worker, "Planning the song", work)
        reqs = sorted(work.glob("song[0-9]*.json"))
    else:
        reqs = [work / "song.json"]
    _run([str(plat.program(ACE / "ace-synth")), *common, "--request", *[r.name for r in reqs], *extra], ACE, emit, worker,
         "Making the song", work)
    made = sorted(work.glob("*.mp3"))
    if not made:
        raise RuntimeError("acestep.cpp finished without a song")
    out = _new("music", "song_vk", ".mp3")
    shutil.move(str(made[0]), out)
    shutil.rmtree(work, ignore_errors=True)
    return out
