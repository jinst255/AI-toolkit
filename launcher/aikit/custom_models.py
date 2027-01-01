"""Models you add yourself: a GGUF file on this computer, or a Hugging Face link. They run with llama.cpp (any card,
or the CPU) and appear in the model list like the kit's own.

    python3 -m aikit.custom_models add https://huggingface.co/unsloth/Qwen3.8-27B-GGUF
    python3 -m aikit.custom_models add ~/Downloads/some-model-Q4_K_M.gguf
    python3 -m aikit.custom_models list | remove <id>

A link may point at a repository (the kit picks a 4-bit build that suits the PC, or asks), at one file
(…/blob/main/x.gguf or …/resolve/main/x.gguf), or at a folder in a repository (…/tree/main/Q4_K_M). Split files
(-00001-of-00003.gguf) come together. A picture reader (mmproj*.gguf) in the same place comes along, so the model can
look at pictures. Before anything big is downloaded, the start of the file (its header) is read, to know the
model's shape: how much chat memory it needs and whether it is a mixture of experts.

Stored in home/custom-models.json as catalog entries ("downloads" and "llms"), merged into the catalog by
downloads.load_catalog; files go to models/llm/custom/<name>/ and are checked against Hugging Face's SHA-256.
"""
from __future__ import annotations

import json
import re
import struct
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import DATA

FILE = DATA / "home" / "custom-models.json"
DEST = DATA / "models" / "llm" / "custom"
HF = "https://huggingface.co"
HEADER_BYTES = 24 * 2**20          # enough for the metadata of every GGUF seen (the word list is the big part)
# 4-bit builds first (good quality for their size), then the next smaller and bigger ones
PREFER = ["Q4_K_M", "UD-Q4_K_XL", "Q4_K_XL", "Q4_K_S", "IQ4_XS", "IQ4_NL", "Q4_0", "Q5_K_M", "UD-Q3_K_XL",
          "Q3_K_M", "IQ3_XXS", "Q5_K_S", "Q6_K", "Q8_0"]
QUANT = re.compile(r"(UD-)?(I?Q\d(?:_[A-Z0-9]+)*|BF16|F16|F32)", re.I)


class Problem(Exception):
    """Something the person should read (in plain words)."""


# ------------------------------------------------------------------ the registry
def load() -> dict:
    try:
        d = json.loads(FILE.read_text())
    except (OSError, ValueError):
        d = {}
    d.setdefault("downloads", [])
    d.setdefault("llms", [])
    return d


def save(d: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1))
    tmp.replace(FILE)


def merge(cat: dict) -> dict:
    """The catalog with your models added (after the kit's own)."""
    d = load()
    have = {x["id"] for x in cat.get("downloads", [])}
    cat["downloads"] = cat.get("downloads", []) + [x for x in d["downloads"] if x["id"] not in have]
    have = {x["id"] for x in cat.get("llms", [])}
    cat["llms"] = cat.get("llms", []) + [x for x in d["llms"] if x["id"] not in have]
    return cat


def remove(model_id: str, delete_files: bool = False) -> bool:
    d = load()
    m = next((x for x in d["llms"] if x["id"] == model_id), None)
    if not m:
        return False
    d["llms"].remove(m)
    dl_ids = {v.get("download") for v in m["variants"]}
    for item in [x for x in d["downloads"] if x["id"] in dl_ids]:
        d["downloads"].remove(item)
        if delete_files:
            for f in item["files"]:
                p = DATA / f["dest"]
                for q in (p, p.with_name(p.name + ".ok"), p.with_name(p.name + ".part")):
                    q.unlink(missing_ok=True)
    save(d)
    return True


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "model"


# ------------------------------------------------------------------ GGUF header
_SCALAR = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


class _Short(Exception):
    pass


def gguf_meta(data: bytes) -> dict:
    """The key/value metadata at the start of a GGUF file (as much as `data` holds; arrays only by length)."""
    pos = 0

    def take(n: int) -> bytes:
        nonlocal pos
        if pos + n > len(data):
            raise _Short()
        b = data[pos:pos + n]
        pos += n
        return b

    def scalar(t: int):
        fmt = _SCALAR[t]
        return struct.unpack(fmt, take(struct.calcsize(fmt)))[0]

    def string() -> str:
        n = struct.unpack("<Q", take(8))[0]
        return take(n).decode("utf-8", "replace")

    def value(t: int):
        if t == 8:
            return string()
        if t == 9:
            et, n = struct.unpack("<IQ", take(12))
            if et == 8:
                for _ in range(n):
                    string()
            elif et in _SCALAR:
                take(struct.calcsize(_SCALAR[et]) * n)
            else:
                raise ValueError("nested arrays")
            return {"array_of": et, "len": n}
        return scalar(t)

    if data[:4] != b"GGUF":
        raise Problem("this is not a GGUF file")
    out: dict = {}
    try:
        take(4)
        version = struct.unpack("<I", take(4))[0]
        if version < 2:
            raise Problem("this GGUF file is too old (version 1)")
        _n_tensors, n_kv = struct.unpack("<QQ", take(16))
        for _ in range(n_kv):
            k = string()
            t = struct.unpack("<I", take(4))[0]
            out[k] = value(t)
    except _Short:
        out["_partial"] = True
    return out


def shape(meta: dict, file_bytes: int) -> dict:
    """What the fit needs from the metadata: chat memory per token, experts, layers, the name."""
    arch = str(meta.get("general.architecture", ""))
    g = lambda k, d=None: meta.get(f"{arch}.{k}", d)  # noqa: E731
    layers = int(g("block_count", 0) or 0)
    heads = g("attention.head_count", 0)
    kv_heads = g("attention.head_count_kv", heads)
    if isinstance(heads, dict):                       # per-layer arrays (some models): unknown here
        heads = 0
    if isinstance(kv_heads, dict):
        kv_heads = heads
    emb = int(g("embedding_length", 0) or 0)
    k_len = int(g("attention.key_length", 0) or (emb // heads if heads else 0))
    v_len = int(g("attention.value_length", 0) or k_len)
    kv_tok = 0
    if layers and kv_heads and k_len:
        # q8_0 chat memory (what the kit starts llama.cpp with): 8.5 bits a number
        kv_tok = int(layers * int(kv_heads) * (k_len + v_len) * 8.5 / 8)
    experts, used = int(g("expert_count", 0) or 0), int(g("expert_used_count", 0) or 0)
    gb = file_bytes / 2**30
    active = gb * (0.12 + 0.88 * used / experts) if experts and used else gb
    return {"arch": arch, "name": str(meta.get("general.name") or ""), "layers": layers, "kv_bytes_per_token": kv_tok,
            "experts": experts, "experts_used": used, "weights_gb": round(gb, 2), "active_gb": round(active, 2),
            "context_max": int(g("context_length", 0) or 0), "vision": False}


# ------------------------------------------------------------------ Hugging Face
def _get(url: str, headers: dict | None = None, timeout: float = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "ai-kit", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise Problem("Hugging Face asks to sign in for this model (it is gated or private). The kit only "
                          "downloads models anyone can download.") from e
        if e.code == 404:
            raise Problem("Hugging Face does not know this link (check the spelling).") from e
        raise Problem(f"Hugging Face answered {e.code}.") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise Problem(f"Could not reach Hugging Face ({getattr(e, 'reason', e)}). Is the Internet permission on?") from e


def parse_link(link: str) -> tuple[str, str, str]:
    """-> (repo, revision, path inside it ('' = the whole repository))."""
    s = link.strip()
    s = re.sub(r"^hf://(models/)?", HF + "/", s)
    if not re.match(r"https?://", s) and re.fullmatch(r"[\w.-]+/[\w.-]+(/.*)?", s):
        s = f"{HF}/{s}"                                 # "org/name" alone
    u = urllib.parse.urlparse(s)
    if u.netloc not in ("huggingface.co", "www.huggingface.co", "hf.co"):
        raise Problem("Give a huggingface.co link (or a GGUF file on this computer).")
    parts = [urllib.parse.unquote(p) for p in u.path.strip("/").split("/") if p]
    if parts and parts[0] in ("models",):
        parts = parts[1:]
    if len(parts) < 2 or parts[0] in ("datasets", "spaces"):
        raise Problem("That link is not a model on Hugging Face.")
    repo = "/".join(parts[:2])
    rev, path = "main", ""
    if len(parts) >= 4 and parts[2] in ("blob", "resolve", "tree"):
        rev, path = parts[3], "/".join(parts[4:])
    return repo, rev, path


def repo_files(repo: str, rev: str) -> tuple[str, list[dict]]:
    """(the exact revision, [{"path", "size", "sha256"}]) of a model repository."""
    info = json.loads(_get(f"{HF}/api/models/{repo}/revision/{urllib.parse.quote(rev, safe='')}"))
    sha = info.get("sha") or rev
    if info.get("gated"):
        raise Problem("This model is gated on Hugging Face (you must sign in and accept terms there). The kit only "
                      "downloads models anyone can download.")
    tree = json.loads(_get(f"{HF}/api/models/{repo}/tree/{sha}?recursive=true"))
    files = [{"path": f["path"], "size": int(f.get("size") or 0), "sha256": (f.get("lfs") or {}).get("oid")}
             for f in tree if f.get("type") == "file"]
    return sha, files


def _quant(name: str) -> str:
    m = None
    for m in QUANT.finditer(Path(name).stem.split("-0000")[0]):
        pass
    return (m.group(0) if m else "").upper()


def builds(files: list[dict], path: str = "") -> list[dict]:
    """The GGUF builds in a repository (split files joined): [{"label", "files", "size", "quant"}], best first.
    Picture readers (mmproj) are not builds."""
    ggufs = [f for f in files if f["path"].lower().endswith(".gguf") and "mmproj" not in f["path"].lower()]
    if path:
        if path.lower().endswith(".gguf"):
            base = re.sub(r"-\d{5}-of-\d{5}\.gguf$", "", path, flags=re.I)
            ggufs = [f for f in ggufs if f["path"] == path or f["path"].startswith(base + "-0")]
        else:
            ggufs = [f for f in ggufs if f["path"].startswith(path.rstrip("/") + "/")]
    groups: dict[str, list[dict]] = {}
    for f in ggufs:
        key = re.sub(r"-\d{5}-of-\d{5}\.gguf$", "", f["path"], flags=re.I)
        groups.setdefault(key, []).append(f)
    out = []
    for key, fs in groups.items():
        fs.sort(key=lambda f: f["path"])
        q = _quant(key)
        out.append({"label": Path(key).name.removesuffix(".gguf"), "files": fs, "size": sum(f["size"] for f in fs),
                    "quant": q})

    def rank(b):
        q = b["quant"]
        return (PREFER.index(q) if q in PREFER else len(PREFER), b["size"])
    return sorted(out, key=rank)


def picture_reader(files: list[dict], build: dict) -> dict | None:
    """An mmproj file beside the build (F16 rather than F32: half the size, same answers)."""
    folder = str(Path(build["files"][0]["path"]).parent)
    cands = [f for f in files if "mmproj" in f["path"].lower() and f["path"].lower().endswith(".gguf")
             and str(Path(f["path"]).parent) in (folder, ".")]
    cands.sort(key=lambda f: (0 if "f16" in f["path"].lower() else 1 if "bf16" in f["path"].lower() else 2, f["size"]))
    return cands[0] if cands else None


def header_of(repo: str, sha: str, path: str) -> dict:
    data = _get(f"{HF}/{repo}/resolve/{sha}/{urllib.parse.quote(path)}", {"Range": f"bytes=0-{HEADER_BYTES - 1}"},
                timeout=120)
    return gguf_meta(data)


# ------------------------------------------------------------------ adding
def _register(title: str, mid: str, variant: dict, info: dict, download: dict | None, source: str) -> dict:
    d = load()
    blurb = (f"Added by you from {source}. Runs with llama.cpp. " +
             (f"{info['experts']} experts, {info['experts_used']} used a word (fast for its size). "
              if info.get("experts") else "") +
             (f"Reads up to {info['context_max'] // 1024}K tokens. " if info.get("context_max") else "") +
             ("Can look at pictures." if info.get("vision") else ""))
    model = {"id": mid, "title": f"{title} (yours)", "blurb": blurb.strip(), "custom": True, "variants": [variant],
             "kv_bytes_per_token": info.get("kv_bytes_per_token") or 0, "source": source}
    d["llms"] = [x for x in d["llms"] if x["id"] != mid] + [model]
    if download:
        d["downloads"] = [x for x in d["downloads"] if x["id"] != download["id"]] + [download]
    save(d)
    return model


def _variant(vid: str, title: str, gguf: str, info: dict, download: str | None) -> dict:
    v = {"id": vid, "title": title, "gguf": gguf, "engines": ["llama.cpp"], "weights_gb": info["weights_gb"],
         "active_gb": info["active_gb"], "overhead_gb": round(0.4 + 0.04 * info["weights_gb"], 2),
         "rank_quality": 50, "custom": True}
    if info.get("context_max"):
        v["context_max"] = info["context_max"]
    if download:
        v["download"] = download
    if info.get("experts") and info.get("layers"):
        v["moe_layers"] = info["layers"]
    return v


def add_file(path: str) -> dict:
    """A GGUF file on this computer (used where it is; split files: give the first part)."""
    p = Path(path).expanduser().resolve()
    if not p.is_file() or p.suffix.lower() != ".gguf":
        raise Problem("Choose a .gguf file (the format llama.cpp runs).")
    if "mmproj" in p.name.lower():
        raise Problem("That is a picture reader (mmproj), not a model. Choose the model file itself.")
    parts = [p]
    m = re.search(r"-(\d{5})-of-(\d{5})\.gguf$", p.name, re.I)
    if m:
        if m.group(1) != "00001":
            raise Problem("Choose the first part of the split model (…-00001-of-….gguf).")
        parts = sorted(p.parent.glob(p.name[:m.start()] + "-*-of-" + m.group(2) + ".gguf"))
        if len(parts) != int(m.group(2)):
            raise Problem(f"Only {len(parts)} of the {int(m.group(2))} parts of this model are in that folder.")
    with p.open("rb") as fh:
        meta = gguf_meta(fh.read(HEADER_BYTES))
    info = shape(meta, sum(q.stat().st_size for q in parts))
    title = info["name"] or p.stem
    mid = "custom-" + slug(p.stem)
    v = _variant(mid + "-file", f"{_quant(p.name) or 'GGUF'} · your file", str(p), info, None)
    return _register(title, mid, v, info, None, str(p.parent))


def options(link: str) -> tuple[str, str, list[dict], list[dict]]:
    """For a Hugging Face link: (repo, exact revision, builds best first, all files)."""
    repo, rev, path = parse_link(link)
    sha, files = repo_files(repo, rev)
    bs = builds(files, path)
    if not bs:
        if any(f["path"].endswith(".safetensors") for f in files):
            raise Problem(f"{repo} has no GGUF files (the format llama.cpp runs). Many models have a GGUF version: "
                          f"search Hugging Face for “{repo.split('/')[1]} GGUF” and give that link.")
        raise Problem(f"No GGUF model files in {repo}" + (f" under {path}" if path else "") + ".")
    return repo, sha, bs, files


def add_build(repo: str, sha: str, build: dict, files: list[dict]) -> dict:
    """Register a build of a Hugging Face model as a download (the Downloads window fetches it)."""
    first = build["files"][0]
    meta = header_of(repo, sha, first["path"])
    if not meta.get("general.architecture"):
        raise Problem("Could not read the model's header from Hugging Face.")
    info = shape(meta, build["size"])
    base = re.sub(r"[-_.]?gguf$", "", repo.split("/")[1], flags=re.I)
    name = slug(base + "-" + build["quant"] if build["quant"] else base)
    folder = f"models/llm/custom/{name}"
    want = list(build["files"])
    mm = picture_reader(files, build)
    if mm:
        want.append(mm)
        info["vision"] = True
    missing = [f["path"] for f in want if not f.get("sha256")]
    if missing:
        raise Problem("Hugging Face gives no checksum for " + ", ".join(missing) + "; the kit only downloads "
                      "files it can check.")
    dl = {"id": f"custom-{name}", "title": f"{repo.split('/')[1]} {build['quant'] or build['label']} (yours)",
          "kind": "llm", "on_usb": False, "custom": True,
          "files": [{"repo": repo, "rev": sha, "path": f["path"], "size": f["size"], "sha256": f["sha256"],
                     "dest": f"{folder}/{Path(f['path']).name}"} for f in want]}
    mid = "custom-" + slug(base)
    gguf = f"{folder}/{Path(first['path']).name}"
    v = _variant(f"custom-{name}", f"{build['quant'] or build['label']} · {build['size'] / 2**30:.1f} GB", gguf,
                 info, dl["id"])
    d = load()                                         # another build of the same model: a second size
    old = next((x for x in d["llms"] if x["id"] == mid), None)
    model = _register(info["name"] or repo.split("/")[1], mid, v, info, dl, f"huggingface.co/{repo}")
    if old:
        d = load()
        m = next(x for x in d["llms"] if x["id"] == mid)
        m["variants"] = [x for x in old["variants"] if x["id"] != v["id"]] + [v]
        save(d)
        model = m
    return model


def main() -> None:
    a = sys.argv[1:]
    if not a or a[0] == "list":
        for m in load()["llms"]:
            print(m["id"], "·", m["title"], "·", ", ".join(v["title"] for v in m["variants"]))
        return
    if a[0] == "remove" and len(a) > 1:
        print("removed" if remove(a[1], "--delete" in a) else "no such model")
        return
    if a[0] == "add" and len(a) > 1:
        try:
            if Path(a[1]).expanduser().exists():
                m = add_file(a[1])
            else:
                repo, sha, bs, files = options(a[1])
                for b in bs[:8]:
                    print(f"  {b['label']}: {b['size'] / 2**30:.1f} GB")
                m = add_build(repo, sha, bs[0], files)
            print("added", m["id"], "·", m["variants"][-1]["title"])
        except Problem as e:
            print("Problem:", e)
            sys.exit(1)
        return
    print(__doc__)


if __name__ == "__main__":
    main()
