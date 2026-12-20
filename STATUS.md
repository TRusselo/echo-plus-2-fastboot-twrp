# Echo Plus 2nd Generation (`lidar`) Port Status & Progress

> **Updated:** 2026-12-20 UTC (replaces the 2026-12-19 snapshot)
> **Status:** tee1 gate re-opened. Two fixes landed in `amonet-koboreru`:
> (1) `LK_PART_NAME "nonexistent_diag"` → `"expdb"`, and (2) **all** preloader
> addresses re-derived — the lidar preloader is the **cupcake** build, not the
> donut build the addresses were copied from. `devices/lidar.h`/`lidar.c` now
> mirror `cupcake.h`/`cupcake.c` (verified by disassembly). Next: rebuild
> `tee-payload-lidar.img`, reflash `tee1` only, cold boot and read the LED
> markers (1…9 white → rainbow = fastboot). See [`TEE1-AUDIT.md`](TEE1-AUDIT.md)
> and [`UNLOCK-PLAN.md`](UNLOCK-PLAN.md).

---

## 1. Executive Summary

- **Kernel (`TRusselo/echo-plus-2-lineageos-kernel`):** Complete (`v0.1.0`), hardware-verified (audio, 7-mic TDM, buttons, Wi-Fi, Bluetooth, Zigbee router joining Z2M).
- **Firmware / Safety:** Full eMMC backup verified on Unraid. BootROM brick recovery path verified.
- **Persistent Unlock:** 100% open-source, reproducible build based on R0rt1z2's upstream `amonet-koboreru` (tee1) and `kaeru` (expdb), plus a 2019 Amazon-signed preloader (boot0).

### Decisive finding (2026-12-19)

The flashed `tee1` **does not load Kaeru**. In `amonet-koboreru/devices/lidar.h`:

```c
#define LK_PART_NAME  "nonexistent_diag"   // every sibling uses "expdb"
```

Koboreru's main loop calls `bldr_load_part("nonexistent_diag", …)`, which fails,
then calls `enter_usbdl()` (`"Entering pwned USBDL as you wish..."`). Confirmed in
the flashed artifact's strings. The observed boot — `0e8d:0003` (BROM) →
`0e8d:2000` (preloader USBDL, ~3 s) → disconnect, **no lights** — is exactly this.
Kaeru is never reached, so none of its address fixes execute and no LED markers
light.

> The Attempt-1/2 Kaeru crashes were on an *earlier* tee1 that still had
> `LK_PART_NAME "expdb"` and did load Kaeru. The tee1 was later switched to the
> diagnostic build to isolate the Koboreru stage, and has not been switched back.

### Root Cause Analysis (Kaeru crash in LK — resolved)

- In the second boot attempt, `LK_BOOT_MODE_SELECT_CALL_ADDR` correctly routed into Kaeru's `boot_mode_select()`.
- `boot_mode_select()` called `device_boot_keys()`, which called `mdelay(5)`.
- In `mt8516-lidar.h`, `MDELAY_FUNC_ADDR` was `0x41E11654`, 4 bytes past the prologue (`0x41e11650: push {r3, r4, r5, lr}`). Skipping the `push` made `mdelay`'s `pop` load uninitialized stack into `pc`, crashing the CPU.
- The same 4-byte offset existed for `ISSI_INIT_FUNC_ADDR` and `ISSI_SET_STATE_FUNC_ADDR`.

### Full Address Audit (2026-12-19) — 7 more wrong addresses found and fixed

- Every `*FUNC_ADDR` / `*_ADDRESS` in `mt8516-lidar.h` and `lidar_defconfig` was disassembled against `lk_a.bin` (LK loads at `0x41E00000`, code at file offset `0x200`), each confirmed to be the function's **first instruction** (prologue-anchored). Corrections:

  | Macro | Was | Correct |
  | --- | --- | --- |
  | `PMIC_READ_FUNC_ADDR` | `0x41E11E7C` | `0x41E11E78` |
  | `PMIC_WRITE_FUNC_ADDR` | `0x41E11C42` | `0x41E11C3E` |
  | `RTC_WRITEIF_UNLOCK_FUNC_ADDR` | `0x41E11EB0` | `0x41E11EAA` |
  | `RTC_WRITE_TRIGGER_FUNC_ADDR` | `0x41E11E96` | `0x41E11E90` |
  | `CMDLINE_APPEND_FUNC_ADDR` | `0x41E1AC9C` | `0x41E1AC98` |
  | `MT_PART_GET_DEVICE_ADDRESS` | `0x41E18E8C` | `0x41E18E84` |
  | `MT_PART_GET_PARTITION_ADDRESS` | `0x41E138CC` | `0x41E138C8` |

  Plus the three crash-causing entries: `MDELAY_FUNC_ADDR` → `0x41E11650`,
  `ISSI_INIT_FUNC_ADDR` → `0x41E1A9E0`, `ISSI_SET_STATE_FUNC_ADDR` → `0x41E1AAB0`.

  Cross-check: cupcake's `defconfig` (a working MT8516 sibling) already had
  `0x41E18E84` / `0x41E138C8` for the `mt_part_*` entries, matching the disassembly.

- **Current Kaeru binary: `lidar-kaeru.bin` SHA-256 `9f2b9148e7…`** (supersedes the earlier `56616a94…`). It contains the address fixes **and** the LED-marker instrumentation (`led_marker`, `led_ring`, `Volume keys`, `Hello from kaeru stage 1`), so once the tee1 gate opens, boot progress reads out as 1…9 white LEDs then a rainbow sweep at fastboot. `flash_unlock.py` pins `KAERU_SHA = 9f2b9148…` and matches the artifact.

---

## 2. Boot Chain Architecture

```
[Cold Boot]
   │
   ▼
BootROM (RSA-verifies preloader)
   │  PASS: 2019 Amazon Preloader (ab0869c0...) signed with production key
   ▼
2019 Preloader in SRAM
   │  1. Loads & RSA-verifies stock LK into DRAM @ 0x41E00000 (PASS)
   │  2. Loads tee1 partition containing Koboreru exploit
   ▼
Koboreru Exploit (in tee1)
   │  Exploits vulnerable check_part_overlapped in 2019 preloader
   │  Overwrites preloader's bdev->read pointer in SRAM during transfer
   │  Executes with EL3 preloader privileges:
   │    a. Patches preloader in memory (disables ARB checks, permits unsigned DAs)
   │    b. Calls bldr_load_part(LK_PART_NAME, dev, 0x41E00000):
   │       Overwrites stock LK in DRAM with lidar-kaeru.bin
   │    c. Returns -1 (read error) to preloader
   ▼
Preloader Fallback
   │  Preloader falls back to untouched stock tee2 (ATF/TEE)
   │  Preloader boots ATF/TEE, which jumps to DRAM @ 0x41E00000
   ▼
Kaeru in DRAM (0x41E00000)
   │  Stage 1 intercepts platform_init() in LK
   │  Loads Stage 2 from the embedded kaeru sub-partition in expdb
   │  Hooks LK: forces permanent unlock (0x41E01968 -> 1), disables dm-verity
   │  Hooks boot_mode_select() @ 0x41E0F9C6: evaluates FASTBOOT_PLEASE in misc
   ▼
Unlocked Fastboot (Cold-Boot Persistent)
```

> **⚠️ Current gap:** step 3b currently runs with `LK_PART_NAME =
> "nonexistent_diag"`, so the `bldr_load_part` fails and Koboreru enters USBDL
> instead of reaching Kaeru.

---

## 3. Flash History & Diagnostic Log

### Attempt 1 (2026-12-18 20:26 UTC):
- `LK_BOOT_MODE_SELECT_CALL_ADDR` was `0x41E0F9CA` (the `ldr r1, [r4]` after the `bl`). LK never called Kaeru's `boot_mode_select`, falling through to normal Android boot.

### Attempt 2 (2026-12-18 22:12 UTC):
- Corrected `LK_BOOT_MODE_SELECT_CALL_ADDR` to `0x41E0F9C6`. LK entered Kaeru's `boot_mode_select()`, which called `device_boot_keys()` → `mdelay(5)`. Crash inside `mdelay` (`MDELAY_FUNC_ADDR` 4 bytes past prologue).

### Attempt 3 (2026-12-19):
- Audited **every** function entry point in `mt8516-lidar.h` *and* `lidar_defconfig` against `lk_a.bin` disassembly; corrected the 3 crash entries plus 7 more; rebuilt (`9f2b9148…`); added LED-marker instrumentation to `board-lidar.c`.

### Attempt 4+ (2026-12-19, current):
- Flashed (19:36 run: expdb/tee1/misc already correct, boot0 2 sectors written). Cold boots stall at `0e8d:2000` → no lights. **Cause: tee1 is the diagnostic build (`LK_PART_NAME "nonexistent_diag"`), not a Kaeru failure.**

---

## 4. Next Step

1. ~~In `amonet-koboreru/devices/lidar.h`: set `LK_PART_NAME "expdb"`.~~ ✅ done (`4c55aea`)
2. ~~Audit the preloader addresses in `devices/lidar.h` against the 2019-preloader disassembly, and re-enable the two commented-out patches with correct targets.~~ ✅ done — lidar preloader identified as the **cupcake** build; `lidar.h`/`lidar.c` now mirror `cupcake.h`/`cupcake.c` (`27df686`). All addresses/patch targets verified by disassembly (see `TEE1-AUDIT.md`).
3. Rebuild `tee-payload-lidar.img`, reflash `tee1` only, cold boot.
4. Expected: white LEDs count up 1…9 → rainbow sweep = fastboot reached.
5. Optional (parallel): bring up lidar UART to replace guess-and-flash with a boot log.

Full plan: [`UNLOCK-PLAN.md`](UNLOCK-PLAN.md).
