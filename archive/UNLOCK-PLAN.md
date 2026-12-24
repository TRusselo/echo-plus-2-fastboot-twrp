# Unlock — path forward (2026-12-19)

> ✅ **COMPLETE (2026-12-20).** The chain is flashed and verified on hardware:
> a cold boot reaches **rainbow = fastboot**. The plan below is kept as the
> historical record of how it was executed.
>
> The unlock is a self-built, 100% open-source chain based on R0rt1z2's
> upstream **`amonet-koboreru`** (tee1 stage) and **`kaeru`** (expdb stage),
> plus a **2019 Amazon-signed preloader** (boot0).

## Where we are

The unlock chain is three things written to eMMC, all verified present on the
device (19:36 flash run):

| Partition | Contents | State |
| --- | --- | --- |
| `boot0` | 2019 Amazon preloader (`ab0869c0…`, BootROM-signed, passes) | ✅ correct |
| `tee1` | Koboreru exploit (`tee-payload-lidar.img`) | ⚠️ **diagnostic build** |
| `expdb` | Kaeru (`lidar-kaeru.bin` `9f2b9148…`) | ✅ correct, but never loaded |
| `misc` | `FASTBOOT_PLEASE` | ✅ correct |

## The decisive finding

**The flashed `tee1` is a diagnostic build that never loads Kaeru.**

`amonet-koboreru/devices/lidar.h` currently sets:

```c
#define LK_PART_NAME  "nonexistent_diag"
```

Every working sibling sets this to `"expdb"` (`donut`, `crumpet`, `cupcake`,
`crown`, `radar`, …). With `"nonexistent_diag"`, the Koboreru main loop does
`bldr_load_part("nonexistent_diag", …)` → fails → prints
`*** Failed to load new LK ***` and calls `enter_usbdl()`
(`"Entering pwned USBDL as you wish..."`). Confirmed in the artifact strings:

```
nonexistent_diag
*** Failed to load new LK: %d ***
Entering pwned USBDL as you wish...
```

That is exactly the observed behaviour: `0e8d:0003` (BROM) → `0e8d:2000`
(preloader USBDL, ~3 s) → disconnect, **no lights**. Kaeru is never reached,
so none of the address fixes in Attempt 3 can execute, and the LED markers
never light. This is why the last ~10 test builds all behave identically —
the tee1 gate is closed, not the Kaeru addresses.

> Note: the Attempt-1/2 Kaeru crashes (wrong `LK_BOOT_MODE_SELECT_CALL_ADDR`,
> then `mdelay`) were on an *earlier* tee1 that still had `LK_PART_NAME
> "expdb"` and did load Kaeru. The tee1 was later switched to the diagnostic
> build to isolate the Koboreru stage, and has not been switched back.

## The path forward

### 1. Re-open the tee1 gate (blocking)

1. **Set `LK_PART_NAME "expdb"`** in `amonet-koboreru/devices/lidar.h`.
2. **Audit the preloader addresses** in `devices/lidar.h` against the 2019
   preloader disassembly — the *same bug class* as the Kaeru audit, but for the
   `0x002xxxxx` preloader image (loads at base `0x00200000`). Anchor every
   entry at the function's **prologue**, not a distinctive instruction past it.
3. **Re-enable the two commented-out patches** with correct targets:
   - ARB check: `patch_ret(0x0020192C, 0)` (donut `0x0020192C`, crumpet
     `0x002019B0`).
   - TEE loader: `patch_branch(0x0020DF88, bldr_load_tee_part)` (donut
     `0x0020DB50`, crumpet `0x0020E19C`).
   - Both were disabled because their targets were wrong ("mid-function",
     "a partition-header parser, not the TEE loader") — they are not on the
     *basic* unlock path (the stock signed tee2 loads fine), so they can stay
     off for the first boot. Only `patch_ret(0x002180D8, 0)` ("allow unsigned
     DAs") is on the critical path.

The minimum viable chain to test is: `patch_ret` (allow unsigned DAs) →
`bldr_load_part("expdb", …, 0x41E00000)` → return −1 (preloader falls back to
tee2) → ATF/TEE jumps to Kaeru in DRAM. The TEE-loader replacement is only
needed later, if we ever want to load a custom TEE.

### 2. Verify the Kaeru side is genuinely ready

The staged Kaeru `9f2b9148…` already contains the Attempt-3 address fixes *and*
the LED-marker instrumentation (`led_marker`, `led_ring`, `Volume keys`,
`Hello from kaeru stage 1` all present in the binary). Once the tee1 gate opens,
Kaeru should light 1…9 white LEDs through the boot stages and run the rainbow
sweep when fastboot is reached — a progress readout with no UART.

### 3. Reconcile the documentation/artifact drift

- `flash_unlock.py` pins `KAERU_SHA = 9f2b9148…` — **correct**, matches the
  artifact. No change needed.
- `STATUS.md` says the current binary is `56616a94…` — **stale**. `9f2b9148…`
  is a *later* build (audit fixes + the LED-marker work that landed at 13:30,
  built 13:31). Update STATUS.md's SHA and its "ready to flash" wording.

### 4. Rebuild, flash, observe (the tight loop)

1. Rebuild `tee-payload-lidar.img` with `LK_PART_NAME "expdb"` + corrected
   addresses.
2. Reflash `tee1` only (`flash_unlock.py` already skips boot0 and re-verifies
   expdb/misc as unchanged).
3. Cold boot. Expected: white LEDs count up through the stages → rainbow =
   fastboot reached (`fastboot devices` shows a device, or Kaeru fastboot's
   USB identity).
4. If it still stalls, use the **USBDL descriptor as a signal**: "Failed to
   load LK" in the USB product string means the Koboreru load failed (tee1
   still broken); no USBDL at all means it got past Koboreru and Kaeru is the
   failure point.

### 5. Get UART (the permanent unblocker — worth it)

The Koboreru payload already has `PRELOADER_UART_PTR` / UART console support
(`This is PL-payload by R0rt1z2 and bengris32 … running on lidar`). A UART
boot log would turn every "no lights" stall into a one-line crash location.
Research lidar's UART test pads (a sibling donut/crumpet UART boot log came
from a real unit, so the pads exist). This is optional for the
next step but eliminates the guess-and-flash loop permanently.

## Open decisions

1. **Do the tee1 audit now** (blocking, one focused session) — the only work
   standing between the current state and a Kaeru fastboot test.
2. **UART now vs. later** — I recommend bringing up UART in parallel with the
   tee1 audit; it makes every subsequent failure self-explanatory.
3. Whether to commit these docs (`STATUS.md`, this file) once the gate opens
   and fastboot is confirmed — per the "ask before pushing" rule, nothing is
   committed or pushed until you say so.

## Repo status

- `/home/user/git/echo-plus-2-lineageos` is a git repo (initial commit
  `97fcf64`), pushed to GitHub as the private `TRusselo/echo-plus-2-fastboot-twrp`.
  Tracked files: `.gitignore`, `AGENTS.md`, `DONUT-ROUTE.md`, `STATUS.md`,
  `TEE1-AUDIT.md`, `UNLOCK-PLAN.md`, `RECOVERY-FINDINGS.md`,
  `DAVIDWATTERS-UNLOCK-ANALYSIS.md`. (The full-OS `PLAN.md` was removed when this
  became the unlock-only repo; the OS build gets its own `echo-plus-2-lineageos`
  repo later.)
