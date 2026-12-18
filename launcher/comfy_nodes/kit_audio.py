"""The AI kit's own ComfyUI node: mark which seconds of a song to make again.

ComfyUI's SetLatentNoiseMask expects a picture-shaped mask, which does not fit a song's latent
(channels x time). This node builds the mask along time instead, so the sampler keeps the rest of
the song and only (re)makes the marked part: "continue" marks the new seconds at the end, "redo"
marks a stretch in the middle. Soft edges blend the new part into the old one.

The launcher loads this folder with --extra-model-paths-config (custom_nodes); ComfyUI itself is
left unchanged.
"""
import torch

FRAMES_PER_SECOND = 48000 / 1920   # ACE-Step 1.5: 25 latent frames per second


class KitAudioMask:
    CATEGORY = "latent/audio"
    RETURN_TYPES = ("LATENT",)
    FUNCTION = "run"
    DESCRIPTION = "Mask a stretch of an ACE-Step 1.5 audio latent (seconds) so only that part is made again."

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "samples": ("LATENT",),
            "start": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 10000.0, "step": 0.01}),
            "end": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 10000.0, "step": 0.01,
                              "tooltip": "0 = to the end"}),
            "fade": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 10.0, "step": 0.01,
                               "tooltip": "Seconds of soft edge on each side"}),
        }}

    def run(self, samples, start, end, fade):
        x = samples["samples"]
        length = x.shape[-1]
        t = torch.arange(length, dtype=torch.float32) / FRAMES_PER_SECOND
        a = float(start)
        b = float(end) if end > 0 else length / FRAMES_PER_SECOND + 1.0
        if fade > 0:
            rise = ((t - (a - fade)) / fade).clamp(0, 1) if a > 0 else torch.ones_like(t)
            fall = (((b + fade) - t) / fade).clamp(0, 1)
            m = torch.minimum(rise, fall)
        else:
            m = ((t >= a) & (t < b)).float()
        out = samples.copy()
        out["noise_mask"] = m.reshape(1, 1, length)
        return (out,)


NODE_CLASS_MAPPINGS = {"KitAudioMask": KitAudioMask}
NODE_DISPLAY_NAME_MAPPINGS = {"KitAudioMask": "Audio mask by seconds (AI kit)"}
