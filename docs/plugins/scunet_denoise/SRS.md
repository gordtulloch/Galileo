# SCUNet Denoise Plugin — SRS

| | |
|---|---|
| **Project** | Galileo — SCUNet Denoise Plugin |
| **Document** | SRS (Software Requirements Specification), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-12-30 |
| **Upstream document** | [PSD](PSD.md) |
| **Downstream documents** | [SDD](SDD.md), [RTM](RTM.md) |
| **Parent project** | [Galileo Core SRS](../../SRS.md) |

---

## Requirements — `SDN`

| ID | Requirement | Priority |
|---|---|---|
| SDN-010 | The plugin shall denoise a mono or colour picture of any size, returning one of the same size. | P2 |
| SDN-020 | The plugin shall obtain ONNX Runtime and the model without pip, from pinned addresses, verify each by SHA-256 before use, and keep them in Galileo's data folder outside the plugin's own. | P2 |
| SDN-030 | Nothing shall be downloaded until the user asks and accepts the size shown; the download shall run in the background with progress and be cancellable. | P2 |
| SDN-040 | The user shall be able to switch denoising off; it shall not run until everything it needs is present. | P2 |
| SDN-050 | The user shall be able to supply the model from a file (accepted only if it is the pinned one) and to remove what was downloaded. | P2 |
| SDN-060 | The plugin shall register a thumbnail processor (`PLUG-270`) and declare no pip requirements. | P2 |
