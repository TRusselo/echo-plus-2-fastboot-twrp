# archive/ — full research trail

These are the original working documents: the full reverse-engineering logs,
every address audited, every dead end and the fix that followed. They are kept
for anyone who needs the *why* behind a specific value or decision.

For the distilled, current "what actually worked" version, read the top-level
[README.md](../README.md) and [docs/](../docs/) instead.

| File | What's in it |
| --- | --- |
| `STATUS.md` | Full port status + the unlock flash history, attempt by attempt. |
| `UNLOCK-PLAN.md` | The unlock plan and how the tee1/Kaeru gates were opened. |
| `TEE1-AUDIT.md` | The Koboreru/preloader address audit (lidar = the `cupcake` build). |
| `RECOVERY-FINDINGS.md` | The long TWRP/recovery investigation (updates 23a–23t). |
| `FASTBOOT-FLASH-RE.md` | Reverse-engineering the `fastboot flash` lock gate + verify-skip. |
| `DONUT-ROUTE.md` | The Echo Dot 3 (`donut`) sister-device route used as the template. |
| `DAVIDWATTERS-UNLOCK-ANALYSIS.md` | Analysis of davidwatters' parallel unlock kit. |

These capture a point in time; file:line citations and binary hashes may be
stale. Verify against the current tools and docs before relying on them.
