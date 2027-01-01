"""Models you add for the Picture, Video and Music pages: a ComfyUI workflow is read, bound to the page, filled in and
removed again; then the same through the real window. No network, no ComfyUI: the samples were converted before."""
from window import A, Qt, SCRATCH, answer, dialogs, pump, window  # first: scratch state
import json
import struct
import zlib
from pathlib import Path

from aikit import comfy, custom_models as cm, downloads, workflows as w
from env import done, ok as _ok

G = json.loads((Path(__file__).parent / "data/workflows.json").read_text())


def ok(name, good, seen="") -> None:
    if not good and seen:
        print("      ", seen)
    _ok(name, good)


def problem(fn) -> str:
    try:
        fn()
    except w.Problem as e:
        return str(e)
    return ""


def at(r, key):
    return [r["graph"][n]["inputs"][k] for n, k in r["bind"].get(key, [])]


# ---- the right inputs are found
r = w.read_graph(G["text_to_video_wan"], "video")
b = r["bind"]
ok("words to video: prompt, size, length, seed", at(r, "prompt")[0].startswith("a fox") and b["size"] == [832, 480] and b["frames"] == 33 and b["fps"] == 16 and len(b["seed"]) == 1, b)
r = w.read_graph(G["image_to_video_wan"], "video")
ok("the text of what NOT to show is not taken for the prompt", at(r, "prompt")[0].startswith("a cute anime") and at(r, "picture"), at(r, "prompt"))
r = w.read_graph(G["video_ltx2_5_t2v"], "video")
ok("numbers behind sums: 5 seconds, 24 a second", r["bind"]["secs"] == 5 and r["bind"]["fps"] == 24 and at(r, "seconds") == [5] and r["bind"]["size"] == [1280, 736], r["bind"])
ok("the prompt rewriter is left out", not any("TextGenerate" in v["class_type"] for v in r["graph"].values()) and at(r, "prompt")[0].startswith("A close-up"))
r = w.read_graph(G["video_minimax_h3_t2v"], "video")
ok("one box with prompt, size and length", at(r, "prompt")[0].startswith("Realistic") and r["bind"]["size"] == [864, 480] and r["bind"]["secs"] == 5, r["bind"])
r = w.read_graph(G["image_krea2_turbo_t2i"], "picture")
ok("orders for a language model are not the prompt", at(r, "prompt")[0].startswith("A high-res") and r["bind"]["size"] == [1024, 1024], at(r, "prompt"))
r = w.read_graph(G["audio_yue2_text2music"], "music")
ok("a song: style and words are told apart", at(r, "prompt")[0].startswith("Upbeat") and at(r, "lyrics")[0].startswith("[Verse]") and len(r["bind"]["seed"]) == 1, r["bind"])
song = {"title": "x", "kind": "music", "graph": r["graph"], "bind": r["bind"], "presets": w.presets("music", r["bind"])}
g = w.build(song, {"prompt": "folk", "lyrics": "[Verse]\nHello", "preset": "made", "seconds": 30}, 1, None)
n, k = r["bind"]["seconds"][0]
ok("a length that is only a limit does not cut the song off", r["bind"]["at_most"] and g[n]["inputs"][k] == 120 and "up to 2 min" in song["presets"][0]["title"])
r = w.read_graph(G["flux_schnell_full_text_to_image"], "picture")
ok("two text models get the same words", len(r["bind"]["prompt"]) == 2)
r = w.read_graph(G["image_qwen_image_controlnet_patch"], "picture")
ok("the size follows the picture: its limit is known", r["bind"]["area"] > 1_000_000 and "size" not in r["bind"], r["bind"])
ok("a painted mask is refused, and why", "mask" in problem(lambda: w.read_graph(G["flux_fill_inpaint_example"], "picture")))
ok("nothing saved is refused", "saves no" in problem(lambda: w.read_graph({"1": {"class_type": "KSampler", "inputs": {}}})))

# ---- files people share
f = SCRATCH / "shared.json"
f.write_text("[1, 2]")
ok("another json is refused", "not a ComfyUI workflow" in problem(lambda: w.read_file(f)))
chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))  # noqa: E731
png = SCRATCH / "shared.png"
png.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", bytes(13)) + chunk(b"tEXt", b"prompt\0" + json.dumps(G["text_to_video_wan"]).encode()) + chunk(b"IEND", b""))
ok("a workflow inside a picture", "50" in w.read_file(png) or len(w.read_file(png)) == len(G["text_to_video_wan"]))
png.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", bytes(13)) + chunk(b"IEND", b""))
ok("a picture without one", "no ComfyUI workflow" in problem(lambda: w.read_file(png)))
ok("the collection is there", len(w.gallery()) > 50 and not any(w.NOT_HERE.search(t["name"]) for t in w.gallery()))

# ---- adding, with a pretend Hugging Face
FILES = {"diffusion_models": "wan2.1_t2v_1.3B_fp16.safetensors", "text_encoders": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "vae": "wan_2.1_vae.safetensors"}
known = {x["dest"]: x["sha256"] for d in downloads.load_catalog()["downloads"] for x in d.get("files", [])}
sums = {d: known.get(f"models/comfy/{d}/{n}", "a" * 64) for d, n in FILES.items()}
wf = {"nodes": [{"models": [{"name": n, "directory": d, "url": f"https://huggingface.co/x/y/resolve/main/{d}/{n}"} for d, n in FILES.items()]}]}
cm.repo_files = lambda repo, rev: ("c" * 40, [{"path": f"{d}/{n}", "size": 3_000_000_000, "sha256": sums[d]} for d, n in FILES.items()])
w.convert = lambda x, rt: (G["text_to_video_wan"], [])
e = w.add(wf, "Small Wan", None, "video", "text_to_video_wan")
item = next(d for d in downloads.load_catalog()["downloads"] if d["id"] == e["id"])
ok("added, as a normal download", e["id"] == "wf-small-wan" and len(item["files"]) == 3 and w.get(e["id"])["gb"] == 9.0)
sums["vae"] = "b" * 64
e = w.add(wf, "Small Wan", None, "video", "text_to_video_wan")
item = next(d for d in downloads.load_catalog()["downloads"] if d["id"] == e["id"])
ok("another file with the name of one of the kit's gets its own folder", any(x["dest"] == "models/comfy/vae/wf-small-wan/wan_2.1_vae.safetensors" for x in item["files"])
   and any(v["inputs"].get("vae_name") == "wf-small-wan/wan_2.1_vae.safetensors" for v in e["graph"].values()) and len(w.mine()) == 1)
lost = json.loads(json.dumps(G["text_to_video_wan"]).replace("wan2.1_t2v_1.3B_fp16", "nowhere-to-be-found"))
w.convert = lambda x, rt: (lost, [])
ok("a file without an address is named", "nowhere-to-be-found" in problem(lambda: w.add(wf, "Broken", None, "video")) and len(w.mine()) == 1)

# ---- a job
quick = next(p for p in e["presets"] if p["id"] == "quick")
g = w.build(e, {"prompt": "a red kite", "preset": "quick"}, 11, None)
v = {k: [g[n]["inputs"][i] for n, i in e["bind"][k]] for k in ("prompt", "seed", "width", "height", "length")}
ok("the job has your words, seed and the lighter size", v["prompt"] == ["a red kite"] and v["seed"] == [11] and v["length"][0] < 33 and v["length"][0] % 4 == 1, (v, quick))
ok("the stored workflow stays as it was", w.get(e["id"])["graph"][e["bind"]["prompt"][0][0]]["inputs"]["text"].startswith("a fox"))
ok("fits: small, split, too big, AMD", [w.fit({"largest_gb": x, "gb": x}, 7, 24, a)[0] for x, a in ((3, False), (14, False), (60, False), (3, True))] == ["gpu", "split", "no", "no"])

# ---- the window
if w.comfy_version() == (0,):             # (without ComfyUI everything would count as too new for it)
    w.comfy_version = lambda: (999,)
m = window()
m.select_mode("video")
pump(0.2)
ids = [m.model_cb.itemData(i) for i in range(m.model_cb.count())]
ok("it is in the model list of its page", e["id"] in ids and ids[0] != e["id"], ids)
own = [m.preset_cb.itemData(i) for i in range(m.preset_cb.count())]
m.model_cb.setCurrentIndex(m.model_cb.findData(e["id"]))
pump(0.2)
ok("its own choices are shown", [m.preset_cb.itemData(i) for i in range(m.preset_cb.count())] == ["quick", "made"] and own != ["quick", "made"], own)
ok("and that its files are missing", "not downloaded" in m.preset_cb.itemText(0))
ok("the Agent makes videos with it too", comfy.CHOSEN.get("video") == e["id"])
m.select_mode("image")
pump(0.1)
ok("not in the list of another page", m.model_cb.findData(e["id"]) < 0)
m.select_mode("video")
pump(0.1)
ok("the choice is remembered", m.model_cb.currentData() == e["id"])

from aikit.add_media_ui import AddMediaDialog  # noqa: E402

d = AddMediaDialog(m, m.runtime, "video")
n = d.list.count()
d.find.setText("wan")
ok("searching the list", 0 < d.list.count() < n, (n, d.list.count()))
ok("nothing found says so", (d.find.setText("qqqq"), d.list.count() == 0 and "Nothing found" in d.about.text() and not d.add.isEnabled())[1])
d.find.setText("")
d.run(lambda: (_ for _ in ()).throw(w.Problem("no such thing")), lambda x: None)
pump(2, lambda: not d.busy)
ok("a problem is shown in the window", "no such thing" in d.note.text() and d.add.isEnabled())
answer["yes"] = False
d.remove()
ok("removing asks first", len(w.mine()) == 1 and dialogs[-1].startswith("Remove"))
answer["yes"] = True
real = w.DATA
w.DATA = SCRATCH           # (its files would be deleted: not the real ones)
d.remove()
w.DATA = real
ok("removed", not w.mine() and not any(x["id"] == e["id"] for x in downloads.load_catalog()["downloads"]))
AddMediaDialog.exec = lambda self: 0
m.add_media_model()
pump(0.1)
ok("the page is back to the kit's own model", m.model_cb.currentData() != e["id"] and "video" not in comfy.CHOSEN and m.preset_cb.count() == len(own),
   (m.model_cb.currentData(), comfy.CHOSEN, m.preset_cb.count(), own))
w.convert = lambda x, rt: (G["text_to_video_wan"], [])
wf["nodes"][0]["models"][0]["name"], opened = FILES["diffusion_models"], []
m.open_downloads = lambda: opened.append("window")
m.downloads = type("D", (), {"action": lambda self, i: opened.append(i)})()
AddMediaDialog.exec = lambda self: self._added(w.add(wf, "Small Wan", None, "video"))
m.select_mode("image")
pump(0.1)
A.downloaded = lambda cat, i: False
m.add_media_model()
pump(0.3)
ok("adding opens its page, chooses it and starts the download", m.mode["id"] == "video" and m.model_cb.currentData() == "wf-small-wan" and opened == ["window", "wf-small-wan"],
   (m.mode["id"], m.model_cb.currentData(), opened))
m.downloads = None
assert Qt and A
done()
