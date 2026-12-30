# SCUNet Denoise Plugin — SDD

| | |
|---|---|
| **Project** | Galileo — SCUNet Denoise Plugin |
| **Document** | SDD (Software Design Description), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-12-30 |
| **Upstream documents** | [PSD](PSD.md), [SRS](SRS.md) |
| **Downstream document** | [RTM](RTM.md) |
| **Parent project** | [Galileo Core SDD](../../SDD.md) |

---

## 1. Modules

- `__init__` — `ScunetDenoisePlugin`: registers the processor and the Options page.
- `denoiser` — tiling and the ONNX Runtime session. The model takes 256×256 only, so a picture is cut into 192-pixel squares, each with a 32-pixel surround. 256 was chosen over 512: peak memory about 0.9 GB against 3 GB, and less waste on thumbnail-sized pictures. It asks Galileo for twice the thumbnail size (`oversample = 2`), which looks like denoising at full size at a small fraction of the time. Half the processor cores are used.
- `downloads` — pinned addresses and hashes; ONNX Runtime is a wheel unpacked with `zipfile` and appended to `sys.path` when first used.
- `ui` — the Options page.
- `tools/export_model.py` — makes the ONNX file from the authors' weights (developer only).

## 2. Why ONNX Runtime

PyTorch is about 600 MB and cannot be installed by the packaged app, which has no pip. ONNX Runtime is a 17 MB download on Windows. Its output matched PyTorch's to within one 8-bit level.
