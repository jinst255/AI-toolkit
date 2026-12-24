---
name: hardware-check
description: What a piece of computer hardware (old or new) can do on Linux - which driver, OpenGL/Vulkan/OpenCL/CUDA, video decoding, running AI models, what is missing in software, whether it is worth using, buying or upgrading.
---

# What can this hardware do?

1. **Name it exactly**: `lspci -nn` / `lsusb` (vendor:device ID), or the chip behind the product name (a "Radeon HD 5770" is Juniper, TeraScale 2). The
   same product name can be two chips: say so. Everything below goes by chip, not by box.
2. **Which driver, today**: look up the state now, not from memory; support ends and also comes back.
   - NVIDIA: the last driver branch for the chip (nvidia.com/en-us/drivers/unix/legacy-gpu/), and does that branch build on current kernels? Beside it: nouveau and NVK.
     Kepler 470; Maxwell, Pascal, Volta 580; Turing and newer: current.
   - AMD: `radeon` (up to HD 6000; before kernel 6.19 by default also HD 7000/R9 200) or `amdgpu`; OpenGL from Mesa r300, r600, radeonsi; Vulkan from RADV, only GCN and newer.
   - Intel: i915/xe, crocus (Gen 4-7), iris (Gen 8+), ANV and hasvk for Vulkan.
   - Versions and extensions per driver: https://mesamatrix.net. Compute: rusticl (OpenCL in Mesa), CUDA by compute capability, ROCm's own list.
3. **Hardware or software?** For each thing that does not work, say which: the chip lacks the circuit (no 64-bit floats, no tensor cores, no unified memory), or nobody
   wrote or keeps the software. Give the proof (a driver file, an issue, a merge request). That second list is what a person could work on: name the project, the place to
   start, and how big it is.
4. **AI models on it**: memory first (GB × what is free), then memory bandwidth: words per second ≈ bandwidth ÷ size of what is read per word. llama.cpp runs through CUDA,
   Vulkan 1.2+ (even old cards) or the processor; the Vulkan build needs 16-bit storage. A card that is slower than the processor's RAM is not worth its power.
5. **On this computer**: what the user has plugged in can be measured instead of looked up: the kit's Benchmark page, `vulkaninfo --summary`, `glxinfo -B`, `clinfo -l`, `vainfo`.
6. **Worth it?** Watts at idle and under load, noise, what the same money or power gives today. Used prices: browse_web on a real shop, not from memory.
7. Answer with a table (what / works / through which driver / since or until when / source), then the short verdict. No number without where it is from; what you
   could not find is "not found", not a guess.
