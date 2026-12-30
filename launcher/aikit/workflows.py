"""New picture, video and music models: any ComfyUI workflow becomes a model on the kit's own pages, and for the Agent.

ComfyUI (the program behind those pages) supports new models within days, and its makers publish a tested workflow for each:
a list of files to download and how to connect them. The collection comes with the kit, and newer ones can be fetched. A
workflow file from anywhere else (.json, or a picture that carries one) works too.

What happens when one is added: tools/pictures/convert_workflow.py turns it into the form ComfyUI's API runs; read_graph finds
the inputs a page has to fill in (prompt, size, length, seed, starting picture); the files it needs become a download with
checksums from Hugging Face. Stored in home/custom-models.json ("workflows").

    python3 -m aikit.workflows list [words]          # the collection
    python3 -m aikit.workflows add NAME | FILE.json   # (the model's files: python3 -m aikit.downloads get ID)
    python3 -m aikit.workflows mine | remove ID
"""
from __future__ import annotations

import copy
import json
import os
import re
import struct
import subprocess
import sys
import zlib
from pathlib import Path

from . import DATA, KIT, PORTS, custom_models as cm, env_python, plat
from .custom_models import Problem, slug

HOME = DATA / "home" / "workflows"                  # a newer collection, and the workflows fetched from it
RAW = "https://raw.githubusercontent.com/Comfy-Org/workflow_templates/main/templates/"
MODELS = DATA / "models" / "comfy"
KINDS = {"image": "picture", "video": "video", "audio": "music"}      # the collection's word -> ours
MODE = {"picture": "image", "video": "video", "music": "music"}       # ours -> the page
FOLDER = {"picture": "pictures/picture", "video": "videos/video", "music": "music/song"}
SAFE = (".safetensors", ".sft", ".gguf")           # (the older formats can hold programs)
WEIGHTS = SAFE + (".pt", ".pth", ".ckpt", ".bin", ".onnx", ".pkl")
SAVES = {"SaveImage": "picture", "SaveVideo": "video", "SaveWEBM": "video", "SaveAnimatedWEBP": "video", "SaveAnimatedPNG": "video",
         "SaveAudio": "music", "SaveAudioMP3": "music", "SaveAudioOpus": "music", "SaveAudioAdvanced": "music", "SaveImageAdvanced": "picture"}
TEXTS = ("text", "prompt", "value", "string", "clip_l", "t5xxl", "tags", "caption", "positive_prompt", "text_g", "text_l", "instruction", "string_a", "string_b")
# the kit makes no fake people: nothing that puts words in a face's mouth or swaps somebody in
NOT_HERE = re.compile(r"lip.?sync|talking|infinite.?talk|face.?swap|head.?swap|character.?replac|avatar|deepfake|humo|_s2v|id.?lora|animate2?(_|$)|scail|"
                      r"live.?portrait|dub", re.I)


# ---------------------------------------------------------------- the collection
def installed_dir() -> Path | None:
    for env in ("comfy", "comfy-gtx"):
        packages = plat.site_packages(DATA / "envs" / env)
        d = packages and packages / "comfyui_workflow_templates_json" / "templates"
        d = d if d and d.is_dir() else None
        if d:
            return d
    return None


def comfy_version() -> tuple[int, ...]:
    try:
        return _ver(re.search(r'__version__ = "([\d.]+)', (DATA / "apps/ComfyUI/comfyui_version.py").read_text())[1])
    except (OSError, TypeError):
        return (0,)


def _ver(s: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", s or "0")[:3])


def _index() -> list:
    for f in (HOME / "index.json", (installed_dir() or HOME) / "index.json"):
        try:
            d = json.loads(f.read_text())
            if isinstance(d, list) and d:
                return d
        except (OSError, ValueError):
            pass
    return []


def refresh() -> int:
    """Get the newest list from ComfyUI's makers; how many are new."""
    had = {t["name"] for t in gallery()}
    data = cm._get(RAW + "index.json")
    if not isinstance(json.loads(data), list):
        raise Problem("the list could not be read")
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / "index.json").write_bytes(data)
    return len({t["name"] for t in gallery()} - had)


def gallery() -> list[dict]:
    """The open models in the collection that make a picture, a video or music from words and at most one picture, newest first."""
    out, have = [], comfy_version()
    for g in _index():
        kind = KINDS.get(g.get("type"))
        if not kind or re.search(r"3D|LLM|Basics|Avatar|Tools", g.get("title", "")):
            continue
        for t in g.get("templates", []):
            words = " ".join([t.get("name", ""), t.get("title", ""), *t.get("tags", [])])
            ins = [i.get("mediaType") for i in (t.get("io") or {}).get("inputs", [])]
            if t.get("openSource") is False or not t.get("size") or NOT_HERE.search(words) or "API" in t.get("tags", []) \
                    or any(i != "image" for i in ins) or len(ins) > 1:
                continue
            title, family = t.get("title") or t["name"], (t.get("models") or [""])[0]
            if family and re.sub(r"\W", "", family.lower())[:5] not in re.sub(r"\W", "", title.lower()):
                title = f"{family}: {title}"                        # ("Image to Video" alone says nothing)
            out.append({"name": t["name"], "title": title, "kind": kind, "bytes": int(t["size"]), "date": t.get("date", ""),
                        "about": t.get("description", ""), "models": t.get("models", []), "tags": t.get("tags", []), "picture": bool(ins),
                        "used": int(t.get("usage") or 0), "too_new": _ver(t.get("minComfyUIVersion")) > have, "link": t.get("tutorialUrl", "")})
    seen: set = set()
    return [t for t in sorted(out, key=lambda t: t["date"], reverse=True) if not (t["name"] in seen or seen.add(t["name"]))]


def template(name: str) -> dict:
    """A workflow of the collection: from the kit, else from ComfyUI's makers (then kept)."""
    if not re.fullmatch(r"[\w.\-]+", name):
        raise Problem("no such workflow")
    for d in (installed_dir(), HOME):
        if d and (d / f"{name}.json").is_file():
            return json.loads((d / f"{name}.json").read_text())
    data = cm._get(RAW + f"{name}.json")
    wf = json.loads(data)
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / f"{name}.json").write_bytes(data)
    return wf


def read_file(path: str | Path) -> dict:
    """A workflow somebody shared: .json, or a PNG that ComfyUI saved (the workflow is inside)."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise Problem(f"There is no file at {p}.")
    data = p.read_bytes()[:64 * 2**20]
    text = _png_text(data) if data[:4] == b"\x89PNG" else data
    try:
        d = json.loads(text or b"")
    except ValueError:
        raise Problem("This picture has no ComfyUI workflow in it." if data[:4] == b"\x89PNG" else "This is not a ComfyUI workflow (.json).") from None
    if not isinstance(d, dict) or not ("nodes" in d or d and all(isinstance(v, dict) and "class_type" in v for v in d.values())):
        raise Problem("This file is not a ComfyUI workflow.")
    return d


def _png_text(b: bytes) -> bytes | None:
    pos, got = 8, {}
    while pos + 8 <= len(b):
        n, kind = struct.unpack(">I4s", b[pos:pos + 8])
        body = b[pos + 8:pos + 8 + n]
        if kind == b"tEXt" and b"\0" in body:
            k, v = body.split(b"\0", 1)
            got[k] = v
        elif kind == b"iTXt" and body.count(b"\0") >= 4:
            k, rest = body.split(b"\0", 1)
            v = rest[2:].split(b"\0", 2)[2]
            got[k] = zlib.decompress(v) if rest[0] else v
        pos += 12 + n
    return got.get(b"workflow") or got.get(b"prompt")


def model_list(o) -> list[dict]:
    """The files a workflow says it needs: [{"name", "url", "directory"}] (they are written on its boxes)."""
    out: list[dict] = []

    def walk(x) -> None:
        if isinstance(x, dict):
            for m in x["models"] if isinstance(x.get("models"), list) else []:
                if isinstance(m, dict) and m.get("url") and m.get("name") and m not in out:
                    out.append(m)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(o)
    return out


# ---------------------------------------------------------------- what can be filled in
def _links(node: dict) -> list[str]:
    return [v[0] for v in node.get("inputs", {}).values() if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)]


def upstream(g: dict, start: list[str]) -> list[str]:
    """These nodes and everything they are fed by, nearest first."""
    out, todo = [], list(start)
    while todo:
        n = todo.pop(0)
        if n in g and n not in out:
            out.append(n)
            todo += _links(g[n])
    return out


def _knobs(g: dict, node: str, key: str, depth: int = 0) -> tuple[list[tuple[str, str]], bool] | None:
    """The numbers a person would turn to change this input: written there, or in the boxes it is worked out from.
    The second value says whether the input is that number itself (True) or the result of a sum with it. None: it comes
    from something else (the size of the picture, say)."""
    v = g.get(node, {}).get("inputs", {}).get(key)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return [(node, key)], True
    if depth > 12 or not (isinstance(v, list) and len(v) == 2 and v[0] in g):
        return None
    t, ins = g[v[0]]["class_type"], g[v[0]]["inputs"]
    if t.startswith("Primitive") and "value" in ins:
        return _knobs(g, v[0], "value", depth + 1)
    if t == "SeedNode" and "seed" in ins:
        return _knobs(g, v[0], "seed", depth + 1)
    if t != "ComfyMathExpression":
        return None
    parts = [_knobs(g, v[0], k, depth + 1) for k in ins if k.startswith("values.")]
    if not parts or None in parts:
        return None
    plain = str(ins.get("expression", "")).strip() in ("a", "int(a)", "round(a)", "float(a)")
    return list(dict.fromkeys(x for p in parts for x in p[0])), plain and all(p[1] for p in parts)


REWRITES = re.compile(r"^TextGenerate|MagicPrompt")             # a language model that rewrites the prompt first
ORDERS = re.compile(r"\s*(#|<\||you (are|turn|will)\b|your task)", re.I)     # a text for that model, not a prompt
NOT_WORDS = re.compile(r"system|negative|delimiter|regex|find|key$|mode$|format$|model|_name$|template|sampl", re.I)


def _simple(graph: dict) -> dict:
    """The same workflow with its switches decided and its size chooser worked out, so that what is left is what runs.
    Where a switch offers the prompt with or without a language model rewriting it first, it goes without: that step takes
    minutes (and often a model of its own), and the Agent and the pages already write full prompts."""
    g = copy.deepcopy(graph)

    def rewire(old: str, slot: int | None, to) -> None:
        for v in g.values():
            for k, x in v["inputs"].items():
                if isinstance(x, list) and len(x) == 2 and x[0] == old and slot in (None, x[1]):
                    v["inputs"][k] = list(to)

    def box(name: str, kind: str, value) -> list:
        g[name] = {"class_type": kind, "inputs": {"value": value}}
        return [name, 0]

    def on(n: str) -> bool | None:
        v = g[n]["inputs"].get("switch")
        while isinstance(v, list) and v[0] in g and g[v[0]]["class_type"] == "PrimitiveBoolean":
            v = g[v[0]]["inputs"].get("value")
        return v if isinstance(v, bool) else None
    for n in list(g):
        t, ins = g[n]["class_type"], g[n]["inputs"]
        if t == "ResolutionSelector" and (m := re.match(r"(\d+):(\d+)", str(ins.get("aspect_ratio")))):
            if isinstance(ins.get("megapixels"), (int, float)) and isinstance(ins.get("multiple"), int):
                w, h, step = int(m[1]), int(m[2]), ins["multiple"]
                f = (ins["megapixels"] * 1024 * 1024 / (w * h)) ** 0.5
                rewire(n, 0, box(n + ":w", "PrimitiveInt", round(w * f / step) * step))
                rewire(n, 1, box(n + ":h", "PrimitiveInt", round(h * f / step) * step))
        elif t == "PreviewAny" and isinstance(ins.get("source"), list):         # only shows what passes through it
            rewire(n, None, ins["source"])
        elif t == "ComfySwitchNode" and "on_true" in ins and "on_false" in ins:
            slow = [isinstance(x, list) and any(REWRITES.search(g[u]["class_type"]) for u in upstream(g, [x[0]])) for x in (ins["on_false"], ins["on_true"])]
            text = all(isinstance(x, str) or isinstance(x, list) and _is_text(g, x[0]) for x in (ins["on_false"], ins["on_true"]))
            pick = slow.index(False) if text and any(slow) and not all(slow) else on(n)
            if pick is None:
                continue
            to = ins["on_true"] if pick else ins["on_false"]
            if isinstance(to, str):
                to = box(n + ":t", "PrimitiveStringMultiline", to)
            if isinstance(to, list):
                rewire(n, None, to)
    return g


def _is_text(g: dict, n: str, depth: int = 0) -> bool:
    t, ins = g.get(n, {}).get("class_type", ""), g.get(n, {}).get("inputs", {})
    if t in ("ComfySwitchNode", "PreviewAny") and depth < 12:
        return any(isinstance(x, str) or isinstance(x, list) and len(x) == 2 and _is_text(g, x[0], depth + 1) for k, x in ins.items() if k != "switch")
    return bool(REWRITES.search(t) or re.match(r"PrimitiveString|String|Regex|JsonExtract", t))


def _words(g: dict, n: str, k: str, seen: tuple = ()) -> list[tuple[str, str]]:
    """The texts an input is made from, as (node, input)."""
    v = g[n]["inputs"].get(k)
    if isinstance(v, str):
        return [] if v.lower().endswith(WEIGHTS) else [(n, k)]
    if not (isinstance(v, list) and len(v) == 2 and v[0] in g) or v[0] in seen:
        return []
    up, t = v[0], g[v[0]]["class_type"]
    keys = [x for x in g[up]["inputs"] if x == "prompt"] if REWRITES.search(t) else [x for x in g[up]["inputs"] if not NOT_WORDS.search(x)]
    return [w for x in keys for w in _words(g, up, x, seen + (up,))]


def _prompts(g: dict, side: str) -> list[list[tuple[str, str]]]:
    """For every text encoder on this side ("positive" or "negative") of the sampler: the texts it reads."""
    out, seen = [], set()

    def walk(n: str, slot: int, side: str) -> None:
        if n not in g or (n, slot, side) in seen:
            return
        seen.add((n, slot, side))
        ins = g[n]["inputs"]
        if isinstance(ins.get("positive"), list) and isinstance(ins.get("negative"), list):     # both pass through, in this order
            side = {0: "positive", 1: "negative"}.get(slot, side)
            walk(*ins[side], side)
            return
        texts = [k for k, v in ins.items() if k in TEXTS and (isinstance(v, str) or isinstance(v, list))]
        if texts:
            if "negative_prompt" in ins and slot == 1:
                return
            if w := [x for k in texts for x in _words(g, n, k)]:
                out.append(w)
            return
        for k, v in ins.items():
            if isinstance(v, list) and len(v) == 2 and re.match(r"cond|positive|on_|input|any|" + side, k):
                walk(v[0], v[1], side)
    for n, v in list(g.items()):
        for k, x in v["inputs"].items():
            if isinstance(x, list) and len(x) == 2 and (k.startswith(side) or side == "positive" and k in ("conditioning", "cond", "cond1") and "Guider" in v["class_type"]):
                walk(x[0], x[1], side)
    return out


def _find_prompt(g: dict, keep: list[str], kind: str) -> list[list[str]]:
    said = lambda t: g[t[0]]["inputs"][t[1]].strip()  # noqa: E731
    # a song has two texts: how it sounds, and its words (which are bound on their own)
    style = [w for n in keep for k in ("tags", "style", "caption") if k in g[n]["inputs"] and (w := _words(g, n, k))] if kind == "music" else []
    if style:
        groups = style
    else:
        groups = _prompts(g, "positive")
        if not groups:          # no sampler with two sides: any text that is no setting
            groups = [[(n, k)] for n in keep for k, v in g[n]["inputs"].items() if k in TEXTS and isinstance(v, str) and not v.lower().endswith(WEIGHTS)]
    # a text for the rewriting model is not the prompt, whatever its length
    groups = [[t for t in ts if not ORDERS.match(said(t))] or ts for ts in groups]
    if not groups:
        return []
    best = max((t for ts in groups for t in ts), key=lambda t: len(said(t)))
    out = [t for ts in groups for t in ts if said(t) == said(best)]
    for ts in groups:           # one encoder with a box per text model (CLIP, T5): the same words in each
        if best in ts:
            out += [t for t in ts if t[0] == best[0] and t[1] in ("clip_l", "clip_g", "t5xxl", "text_g", "text_l", "llama")]
    return [list(t) for t in dict.fromkeys(out)]


def read_graph(graph: dict, kind: str | None = None) -> dict:
    """The workflow, cut down to what makes the result, and the inputs a page fills in. Raises Problem when the kit's pages
    cannot drive it."""
    g = _simple(graph)
    outs = [(n, SAVES[v["class_type"]]) for n, v in g.items() if v["class_type"] in SAVES]
    outs = [o for o in outs if kind in (None, o[1])] or outs
    if not outs:
        raise Problem("This workflow saves no picture, video or song.")
    # several results (comparisons, steps on the way): the one that takes the most to make
    out, kind = max(outs, key=lambda o: (o[1] == "video", len(upstream(g, [o[0]]))))
    keep = upstream(g, [out])
    g = {n: v for n, v in g.items() if n in keep}
    for v in g.values():
        v.pop("_meta", None)
    types = {n: v["class_type"] for n, v in g.items()}
    odd = sorted({t for t in types.values() if re.match(r"Load(Video|Audio|3D)|LoadImageMask|VHS_Load|Record|Webcam", t)})
    if odd:
        raise Problem("It starts from a video or a recording, which the Picture, Video and Music pages cannot give it yet.")
    pics = [n for n, t in types.items() if t in ("LoadImage", "LoadImageOutput")]
    if len(pics) > 1:
        raise Problem(f"It needs {len(pics)} pictures at once; the pages give it one.")
    if pics and any(v == [pics[0], 1] for x in g.values() for v in x["inputs"].values()):
        raise Problem("It needs a mask painted on the picture, which the pages cannot make yet.")
    g[out]["inputs"]["filename_prefix"] = FOLDER[kind]
    prompt = _find_prompt(g, keep, kind)
    if not prompt:
        raise Problem("The kit found no place for your words in this workflow.")
    bind: dict = {"out": out, "prompt": prompt}
    if kind == "music":
        lyr = next(((n, "lyrics") for n in keep if "lyrics" in g[n]["inputs"]), None)
        lyr = lyr and _words(g, *lyr)
        if lyr and list(lyr[0]) not in prompt:
            bind["lyrics"] = [list(lyr[0])]
    if pics:
        bind["picture"] = [[pics[0], "image"]]

    val = lambda x: g[x[0]]["inputs"][x[1]]  # noqa: E731

    def numbers(*names: str) -> list[list[str]]:
        """The numbers behind inputs of these names, where such an input is the number itself."""
        found = [_knobs(g, n, k) for n in keep for k in g[n]["inputs"] if k in names]
        return [list(x) for x in dict.fromkeys(f[0][0] for f in found if f and f[1])]
    bind["seed"] = numbers("seed", "noise_seed") or [list(f[0][-1]) for n in keep if (f := _knobs(g, n, "seed"))][:1]
    # (one resizing box names its settings after the way it resizes)
    pre = lambda n: "resize_type." if "resize_type.width" in g[n]["inputs"] else ""  # noqa: E731
    sized = [n for n in keep if {pre(n) + "width", pre(n) + "height"} <= g[n]["inputs"].keys() and not re.search(r"Crop|Pad|Scheduler|Guidance|Encode", types[n])]
    # (a picture that is scaled to a fixed size sets the size of the video, but only when nothing else does)
    for n in sorted(sized, key=lambda n: bool(re.search(r"Scale|Resize|EmptyImage", types[n]))):
        w, h = _knobs(g, n, pre(n) + "width"), _knobs(g, n, pre(n) + "height")
        if w and h and len(w[0]) == len(h[0]) == 1 and w[0] != h[0]:
            W, H = val(w[0][0]), val(h[0][0])
            if W >= 256 and H >= 256:
                # every place with the same numbers (the scheduler wants to know them too)
                same = lambda k, x: [list(y) for y in dict.fromkeys(tuple(z) for z in numbers(k) if val(z) == x)]  # noqa: E731
                bind.update(width=same("width", W) or [list(w[0][0])], height=same("height", H) or [list(h[0][0])], size=[int(W), int(H)])
                break
    if "size" not in bind:      # it follows the picture: at least how large that may be
        for n in keep:
            for k, one in (("megapixels", 1024 * 1024), ("resize_type.megapixels", 1024 * 1024), ("largest_size", 1), ("resize_type.longer_size", 1)):
                x = _knobs(g, n, k) if re.search("Scale|Resize", types[n]) else None
                if x and len(x[0]) == 1 and "area" not in bind:
                    a = val(x[0][0]) * one
                    bind.update(limit=[list(x[0][0])], limit_as=k.split(".")[-1], area=int(a if "mega" in k else a * a * 0.6))
    if kind == "video":
        rate = next((f for n in keep for k in ("fps", "frame_rate") if (f := _knobs(g, n, k)) and len(f[0]) == 1), None)
        bind["fps"] = val(rate[0][0]) if rate else 0
        length = [f for n in keep for k in ("length", "num_frames", "video_frames", "frames", "frames_number") if k in g[n]["inputs"] and (f := _knobs(g, n, k))]
        direct = [f[0][0] for f in length if f[1] and val(f[0][0]) > 8]
        worked = [t for f in length if not f[1] for t in f[0] if not (rate and t in rate[0])]
        if direct:
            most = max(val(x) for x in direct)
            bind.update(length=[list(x) for x in dict.fromkeys(direct) if val(x) == most], frames=int(most))
        else:
            secs = [t for t in worked if 1 <= val(t) <= 60] or [tuple(x) for x in numbers("duration", "seconds", "video_length") if 1 <= val(x) <= 60]
            if secs:
                bind.update(seconds=[list(secs[0])], secs=val(secs[0]))
    if kind == "music":
        secs = [x for x in numbers("seconds", "duration", "seconds_total", "audio_length", "max_duration") if val(x) >= 5]
        if secs:
            most = val(secs[0])
            bind.update(seconds=[x for x in secs if val(x) == most], secs=most)
            # "at most": the model composes the whole song and is cut off there, so a small number leaves only the intro
            bind["at_most"] = not numbers("seconds", "duration", "seconds_total", "audio_length")
    files = sorted({v for x in g.values() for v in x["inputs"].values() if isinstance(v, str) and v.lower().endswith(WEIGHTS)})
    return {"kind": kind, "graph": g, "bind": bind, "files": files}


def presets(kind: str, bind: dict) -> list[dict]:
    """The choices under "Quality": as its makers set it, and lighter ones."""
    w, h = bind.get("size") or (0, 0)
    out = []
    if kind == "picture":
        out.append({"id": "made", "title": f"As its makers set it ({w}×{h})" if w else "As its makers set it"})
        if w:
            a = w * h
            out += [{"id": "wide", "title": "Wide (16:9)", "size": _fit(a, 16 / 9)}, {"id": "tall", "title": "Tall (9:16)", "size": _fit(a, 9 / 16)}]
            if a > 700_000:
                out.append({"id": "small", "title": "Small (faster)", "size": _fit(a / 2.2, w / h)})
        elif bind.get("area", 0) > 700_000:
            out.append({"id": "small", "title": "Small (faster)", "area": int(bind["area"] / 2.2)})
    elif kind == "video":
        fps, n = bind.get("fps") or 0, bind.get("frames")
        secs = n / fps if n and fps else bind.get("secs")
        name = ", ".join(x for x in (f"{secs:.0f} s" if secs else "", f"{w}×{h}" if w else "") if x)
        full = {"id": "made", "title": f"As its makers set it ({name})" if name else "As its makers set it"}
        quick: dict = {"id": "quick", "title": "Quick try (short and small)", "tip": "To see whether the idea works before you make the full one."}
        if n:
            step = next((s for s in (8, 4, 2, 1) if (n - 1) % s == 0), 1)
            quick["frames"] = max(step, round((n - 1) * 0.4 / step) * step) + 1
        elif bind.get("secs"):
            quick["seconds"] = max(1, round(bind["secs"] * 0.4))
        if w and w * h > 330_000:
            quick["size"] = _fit(330_000, w / h)
        elif bind.get("area", 0) > 330_000:
            quick["area"] = 330_000
        out += [quick, full] if len(quick) > 3 else [full]
    else:
        up_to = f" (it chooses the length, up to {bind['secs'] / 60:.0f} min)" if bind.get("at_most") else ""
        out.append({"id": "made", "title": "As its makers set it" + up_to, "seconds": bind.get("secs") or 60})
    return out


def _fit(area: float, ratio: float) -> list[int]:
    """Width and height of about this area and shape, in steps of 32 (every model so far takes those)."""
    h = (area / ratio) ** 0.5
    return [max(256, round(h * ratio / 32) * 32), max(256, round(h / 32) * 32)]


# ---------------------------------------------------------------- adding one
def convert(wf: dict, rt) -> tuple[dict, list[str]]:
    """(the workflow in the API's form, the node types this ComfyUI does not have). Starts ComfyUI on the processor when it is off."""
    HOME.mkdir(parents=True, exist_ok=True)
    src, out = HOME / f"in-{os.getpid()}.json", HOME / f"out-{os.getpid()}.json"
    src.write_text(json.dumps(wf))
    mine = not rt.running("comfy")
    try:
        if mine:
            rt.start_comfy([], "auto", lambda _s: None)
        r = subprocess.run([str(env_python("browser")), str(KIT / "tools/pictures/convert_workflow.py"), f"http://127.0.0.1:{PORTS['comfy']}",
                            str(out), str(src)], capture_output=True, text=True, timeout=240,
                           env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(DATA / "envs" / "ms-playwright")})
        if r.returncode or not out.exists():
            raise Problem("The workflow could not be opened: " + (r.stderr.strip().splitlines() or ["no reason given"])[-1][:200])
        d = json.loads(out.read_text())[str(src)]
    finally:
        src.unlink(missing_ok=True)
        out.unlink(missing_ok=True)
        if mine:
            rt.stop_comfy()
    if d.get("error"):
        raise Problem(f"The workflow could not be opened: {d['error']}")
    return d["graph"], d["missing"]


def _downloads(files: list[str], listed: list[dict], graph: dict, wid: str) -> list[dict]:
    """The workflow's files as a download with sizes and checksums. A name the kit already uses for another file goes into a
    folder of its own (and the workflow is told)."""
    from .downloads import load_catalog
    known = {f["dest"]: f.get("sha256") for d in load_catalog()["downloads"] for f in d.get("files", [])}
    by_name = {Path(m["name"]).name: m for m in listed}
    out, repos, unknown = [], {}, []
    for full in files:
        name = Path(full.replace("\\", "/")).name
        m = by_name.get(name)
        if not m:
            if not any(MODELS.glob(f"*/{full}")):
                unknown.append(name)
            continue
        if not name.lower().endswith(SAFE):
            raise Problem(f"{name} is in an old format that can hold a program, so the kit does not load it. Look for a .safetensors version.")
        folder = str(m.get("directory") or "")
        if not re.fullmatch(r"[\w-]+", folder):
            raise Problem(f"The workflow does not say where {name} belongs.")
        repo, rev, path = cm.parse_link(m["url"])
        if (repo, rev) not in repos:
            repos[repo, rev] = cm.repo_files(repo, rev)
        sha, have = repos[repo, rev]
        f = next((x for x in have if x["path"] == path), None)
        if not f or not f.get("sha256"):
            raise Problem(f"{name} is no longer at the address in the workflow ({repo}).")
        dest = f"models/comfy/{folder}/{name}"
        if known.get(dest, f["sha256"]) != f["sha256"]:
            dest = f"models/comfy/{folder}/{wid}/{name}"
        shown = dest.split(f"models/comfy/{folder}/", 1)[1]
        for x in graph.values():
            for k, v in x["inputs"].items():
                if v == full:
                    x["inputs"][k] = shown
        out.append({"repo": repo, "rev": sha, "path": path, "size": f["size"], "sha256": f["sha256"], "dest": dest})
    if unknown:
        raise Problem("The workflow does not say where to download " + ", ".join(unknown[:4]) + ". Put " + ("it" if len(unknown) == 1 else "them") +
                      f" in the right folder under {MODELS} yourself, then add the workflow again.")
    return out


def add(wf: dict, title: str, rt, kind: str | None = None, source: str = "", about: str = "", step=lambda s: None) -> dict:
    """Make a workflow a model of the kit. Gives its entry; its files still have to be downloaded."""
    step("Opening the workflow…")
    graph, missing = convert(wf, rt)
    r = read_graph(graph, kind)
    used = {v["class_type"] for v in r["graph"].values()}
    if gone := sorted(used & set(missing)):
        raise Problem("It uses parts this version of ComfyUI does not have: " + ", ".join(gone[:5]) + ". A newer version of the kit may have them "
                      "(Updates); add-ons made by others are not supported.")
    wid = "wf-" + slug(title)
    step("Looking up its files…")
    files = _downloads(r["files"], model_list(wf), r["graph"], wid)
    gb = [f["size"] / 1e9 for f in files]
    d = cm.load()
    d["workflows"] = [w for w in d.get("workflows", []) if w["id"] != wid]
    d["downloads"] = [x for x in d["downloads"] if x["id"] != wid]
    if files:
        d["downloads"].append({"id": wid, "title": f"{title} (yours)", "kind": MODE[r["kind"]], "on_usb": False, "custom": True, "files": files})
    entry = {"id": wid, "title": title, "kind": r["kind"], "picture": bool(r["bind"].get("picture")), "graph": r["graph"], "bind": r["bind"],
             "presets": presets(r["kind"], r["bind"]), "download": wid if files else None, "gb": round(sum(gb), 1), "largest_gb": round(max(gb, default=0), 1),
             "source": source, "about": about[:300]}
    d["workflows"].append(entry)
    cm.save(d)
    return entry


def mine(kind: str | None = None) -> list[dict]:
    """The models you added, for one page ("image", "video", "music") or all."""
    return [w for w in cm.load().get("workflows", []) if kind in (None, MODE[w["kind"]])]


def get(wid: str | None) -> dict | None:
    return next((w for w in mine() if w["id"] == wid), None) if wid else None


def remove(wid: str, delete_files: bool = False) -> bool:
    d = cm.load()
    w = next((x for x in d.get("workflows", []) if x["id"] == wid), None)
    if not w:
        return False
    d["workflows"].remove(w)
    gone = [x for x in d["downloads"] if x["id"] == wid]
    d["downloads"] = [x for x in d["downloads"] if x["id"] != wid]
    cm.save(d)
    if delete_files:                                # (not files that another model uses too)
        from .downloads import load_catalog
        used = {f["dest"] for x in load_catalog()["downloads"] for f in x.get("files", [])}
        for f in (f for x in gone for f in x["files"] if f["dest"] not in used):
            p = DATA / f["dest"]
            for q in (p, p.with_name(p.name + ".ok"), p.with_name(p.name + ".part")):
                q.unlink(missing_ok=True)
    return True


def fit(w: dict, vram: float, ram: float, amd: bool = False) -> tuple[str, str, str]:
    """(badge level, badge text, details) from the size of its files: ComfyUI keeps in RAM what the card cannot hold."""
    if amd:
        return "no", "Not on this card", "Models you added run on NVIDIA cards. For the AMD card choose the kit's own model above."
    big, room = w["largest_gb"] * 0.93, vram + ram                  # (GB as the drive counts them -> as memory counts them)
    files = f"Its biggest file is {w['largest_gb']:.0f} GB, all together {w['gb']:.0f} GB. "
    if not big or big < vram - 1.5:
        return "gpu", "Should fit the card", files + "Not measured on this PC yet."
    if big < room - 5:
        return "split", "Should fit: card + RAM", files + "Parts wait in RAM, which is slower. Not measured on this PC yet."
    return "no", "Too big for this PC now", files + f"{room:.0f} GB of memory is free (card and RAM together)."


# ---------------------------------------------------------------- running one
def build(w: dict, job: dict, seed: int, picture: str | None) -> dict:
    """The graph for one job. picture: its name in ComfyUI's input folder."""
    g, b = copy.deepcopy(w["graph"]), w["bind"]
    p = next((x for x in w["presets"] if x["id"] == job.get("preset")), w["presets"][0])

    def put(key: str, value) -> None:
        for n, k in b.get(key) or []:
            g[n]["inputs"][k] = value
    put("prompt", job["prompt"])
    put("seed", seed)
    if b.get("picture"):
        if not picture:
            raise RuntimeError(f"{w['title']} starts from a picture: choose one first.")
        put("picture", picture)
    size = p.get("size")
    if b.get("size") and job.get("width") and job.get("height") and w["kind"] == "picture":       # the Agent asks for a shape
        size = _fit(b["size"][0] * b["size"][1], job["width"] / job["height"])
    if size:
        put("width", size[0])
        put("height", size[1])
    if p.get("area"):
        put("limit", round(p["area"] / 1024 / 1024, 2) if b["limit_as"] == "megapixels" else round((p["area"] / 0.6) ** 0.5 / 32) * 32)
    if p.get("frames"):
        put("length", p["frames"])
    secs = job.get("seconds") if w["kind"] == "music" else p.get("seconds")
    if secs and b.get("at_most"):
        secs = max(secs, b["secs"])
    if secs and b.get("seconds"):
        n, k = b["seconds"][0]
        put("seconds", type(g[n]["inputs"][k])(secs))
    if w["kind"] == "music":
        put("lyrics", job.get("lyrics") or "[Instrumental]")
    return g


def main() -> None:
    a = sys.argv[1:]
    if a[:1] == ["list"]:
        for t in gallery():
            if all(x.lower() in json.dumps(t).lower() for x in a[1:]):
                print(f"{t['name']:46} {t['kind']:8} {t['bytes'] / 1e9:5.1f} GB  {t['date']}  {t['title']}" + ("  (needs a newer kit)" if t["too_new"] else ""))
    elif a[:1] == ["mine"]:
        for w in mine():
            print(w["id"], "·", w["title"], "·", w["kind"], "·", w["gb"], "GB")
    elif a[:1] == ["remove"] and len(a) > 1:
        print("removed" if remove(a[1], "--delete" in a) else "no such model")
    elif a[:1] == ["add"] and len(a) > 1:
        from .runtime import Runtime
        rt = Runtime()
        try:
            t = next((t for t in gallery() if t["name"] == a[1]), None)
            w = add(template(a[1]), t["title"], rt, t["kind"], a[1], t["about"], print) if t else add(read_file(a[1]), Path(a[1]).stem, rt, None, a[1], step=print)
            print(f"added {w['id']} · {w['kind']} · {w['gb']} GB. Its files: python3 -m aikit.downloads get {w['id']}")
        except Problem as e:
            print("Problem:", e)
            sys.exit(1)
        finally:
            rt.stop_all()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
