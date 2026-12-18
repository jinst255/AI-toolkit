Exact Python package versions in each of the kit's environments (`envs/<name>`), from
`uv pip freeze`, so changes show up in git. The environments themselves ship ready-made on the USB.

Note: `voice` needs `setuptools<81`. Chatterbox's watermark library (resemble-perth) imports
`pkg_resources`, which newer setuptools removed; without it Chatterbox fails with
"'NoneType' object is not callable".

`comfy-gtx` is `comfy` with PyTorch built for CUDA 12.6 instead of 13 (same versions otherwise): CUDA 13
dropped GTX 9xx/10xx cards, and the launcher starts ComfyUI with this one when the card is a GTX. Rebuilt with
`uv pip install --extra-index-url https://download.pytorch.org/whl/cu126 -r comfy-gtx.txt`.
