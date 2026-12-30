# SCUNet Denoise Plugin — PSD

| | |
|---|---|
| **Project** | Galileo — SCUNet Denoise Plugin |
| **Document** | PSD (Project Scope Document), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-12-30 |
| **Downstream documents** | [SRS](SRS.md), [SDD](SDD.md), [RTM](RTM.md) |
| **Parent project** | [Galileo Core PSD](../../PSD.md) |

---

## Goal

Cleaner Library thumbnails for people who want them, as an optional plugin, without adding weight to Galileo itself.

## In scope

Session and color-image thumbnails, denoised in the background with SCUNet's `color_real_psnr` network through ONNX Runtime, downloaded on request.

## Not in scope

Changing any FITS image; full-size or finished images; GPU inference.

## Constraints and open points

- SCUNet's code is Apache-2.0. **No licence is stated for its trained weights**, so the exported model must not be published until the author agrees. Until then the plugin is left out of the marketplace and the model is chosen from a file.
- About 1 GB of free memory is needed while working. Speed on a Raspberry Pi has not been measured.
- Tested on Windows x64 only.
