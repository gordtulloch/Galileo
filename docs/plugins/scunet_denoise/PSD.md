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

- SCUNet's code is Apache-2.0. **No licence is stated specifically for its trained weights** (open upstream question, cszn/SCUNet#32). The maintainer chose to publish the converted model as a release asset of Galileo-Plugins, with attribution, and to list the plugin in the marketplace. If the authors object, delete that release and unlist the plugin.
- Needs a Galileo with `PLUG-270` (newer than 0.9.14alpha).
- About 1 GB of free memory is needed while working. Speed on a Raspberry Pi has not been measured.
- Tested on Windows x64 only.
