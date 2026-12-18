"""Cut out the background of a picture (BiRefNet lite, ONNX, on the CPU): a PNG with a see-through background.
    python cutout.py <model.onnx> <picture> <out.png> [--mask out-mask.png]
Prints JSON: {"out", "seconds", "kept": share of the picture that is kept}."""
import json
import sys
import time

import numpy as np
import onnxruntime as ort
from PIL import Image

t0 = time.time()
model, src, out = sys.argv[1], sys.argv[2], sys.argv[3]
mask_out = sys.argv[sys.argv.index("--mask") + 1] if "--mask" in sys.argv else ""
img = Image.open(src).convert("RGB")
x = np.asarray(img.resize((1024, 1024), Image.BILINEAR), dtype=np.float32) / 255.0
x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
x = x.transpose(2, 0, 1)[None]
opts = ort.SessionOptions()
opts.intra_op_num_threads = 6
sess = ort.InferenceSession(model, opts, providers=["CPUExecutionProvider"])
pred = sess.run(None, {sess.get_inputs()[0].name: x})[-1][0, 0]
pred = 1.0 / (1.0 + np.exp(-pred)) if pred.min() < 0 or pred.max() > 1 else pred      # logits -> 0..1
mask = Image.fromarray((np.clip(pred, 0, 1) * 255).astype(np.uint8)).resize(img.size, Image.BILINEAR)
rgba = img.copy()
rgba.putalpha(mask)
rgba.save(out)
if mask_out:
    mask.save(mask_out)
print(json.dumps({"out": out, "seconds": round(time.time() - t0, 1),
                  "kept": round(float((np.asarray(mask) > 127).mean()), 3)}))
