# SCUNet Denoise Plugin — RTM

| | |
|---|---|
| **Project** | Galileo — SCUNet Denoise Plugin |
| **Document** | RTM (Requirements Traceability Matrix), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-12-30 |
| **Upstream documents** | [PSD](PSD.md), [SRS](SRS.md), [SDD](SDD.md) |
| **Parent project** | [Galileo Core RTM](../../RTM.md) |

---

Tests are in `Galileo-Plugins/scunet_denoise/tests/test_scunet_denoise.py`; they download nothing.

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `SDN-010` | P2 | SDD §1 `denoiser` | Test | `TC-SDN-010` |
| `SDN-020` | P2 | SDD §1 `downloads` | Test | `TC-SDN-020` |
| `SDN-030` | P2 | SDD §1 `downloads` | Test | `TC-SDN-030` |
| `SDN-040` | P2 | SDD §1 `denoiser` | Test | `TC-SDN-040` |
| `SDN-050` | P2 | SDD §1 `downloads` | Test | `TC-SDN-050` |
| `SDN-060` | P2 | SDD §1 `__init__` | Test | `TC-SDN-060` |
