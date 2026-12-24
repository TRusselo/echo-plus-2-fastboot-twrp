# Echo Plus 2nd Generation (`lidar`) Port Status & Progress

> **Updated:** 2026-12-20 UTC (replaces the 2026-12-19 snapshot)
> **Status:** ✅ **Persistent unlock complete and verified on hardware.**
> The corrected `tee1` (Koboreru) payload was flashed and the device cold-boots
> to unlocked fastboot (rainbow). Two fixes landed in `amonet-koboreru`:
> (1) `LK_PART_NAME "nonexistent_diag"` → `"expdb"`, and (2) **all** preloader
> addresses re-derived — the lidar preloader is the **cupcake** build, not the
> donut build. `tee1` was reflashed (7 sectors changed, read-back verified) and
> the cold boot reached **rainbow = fastboot** (`kaeru-version 2.0.0`,
> `product LIDAR`). See [`TEE1-AUDIT.md`](TEE1-AUDIT.md) and
> [`UNLOCK-PLAN.md`](UNLOCK-PLAN.md).

> ⚠️ **The proven `expdb` Kaeru is `lidar-kaeru.bin` (`9f2b9148…`), NOT
> `lidar-kaeru-vfix.bin` (`ec4c6495…`).** The vfix build (a recovery-image
> experiment) was flashed into `expdb` on 2026-12-20 and **broke cold-boot
> fastboot** for ~32 h (cold boot looped at 10 white instead of rainbow). It was
> restored 2026-12-21 by re-running `flash_unlock.py` (49 expdb sectors reverted;
> `current-slot` came back as `b`). Never leave the vfix build in `expdb`; if
> fastboot disappears, re-run `flash_unlock.py` first. Full write-up:
> [`RECOVERY-FINDINGS.md`](RECOVERY-FINDINGS.md) (top section).

> ✅ **2026-12-21 — `fastboot flash` now works (lock gate removed).** Rainbow
> fastboot previously refused every write with `the command you input is
> restricted on locked hw`. The gate was reverse-engineered to the LK
> command-restriction predicate `FUN_41e0de20` and neutered with a 3-byte patch
> (`movs r0,#0; bx lr`) in the Kaeru image: **`lidar-kaeru-gatefix.bin`**
> (sha `4e96cd6f`, built from proven `9f2b9148`). Flashed to `expdb` (region-only,
> read-back verified), cold-boots to rainbow intact, and
> `fastboot flash recovery <twrp>` writes to `swdl` with OKAY. **This is the Kaeru
> now live in `expdb`.** Rollback = reflash proven `9f2b9148` (or the region
> backup) via `flash_expdb_kaeru.py --region-only`. Full RE +
> hardware-confirmation: [`FASTBOOT-FLASH-RE.md`](FASTBOOT-FLASH-RE.md) (F10→F13).

> 🎉 **2026-12-23 — custom kernel boots end-to-end through the unlock.** The
> last blocker (a custom kernel reached marker 10 then reset) was Kaeru not
> skipping `amzn_image_verify`, so unsigned boot images were rejected before the
> kernel ran. A 2-byte `expdb` patch (`0x41E104B8` `cbnz`→`b`, the same branch
> the BootROM test bridge uses) fixes it: `lidar-kaeru-gatefix-vskip.bin`
> (`4219fb98…` = rainbow + fastboot-flash + unsigned-kernel boot), now live in
> `expdb`. Verified on hardware — a plain power-on cold boot runs preloader →
> Koboreru → Kaeru → stock LK → our unsigned kernel → userspace + adb
> (`4.4.22 armv8l`, uid 2000). Rollback = `lidar-kaeru-gatefix.bin` (`4e96cd6f`).
> Full write-up: [`RECOVERY-FINDINGS.md`](RECOVERY-FINDINGS.md) (updates 23g–23l).

---

## 1. Executive Summary

- **Kernel (`TRusselo/echo-plus-2-lineageos-kernel`):** Complete (`v0.1.0`), hardware-verified (audio, 7-mic TDM, buttons, Wi-Fi, Bluetooth, Zigbee router joining Z2M).
- **Firmware / Safety:** Full eMMC backup verified on Unraid. BootROM brick recovery path verified.
- **Persistent Unlock:** ✅ **DONE and verified** (2026-12-20). 100% open-source, reproducible build based on R0rt1z2's upstream `amonet-koboreru` (tee1) and `kaeru` (expdb), plus a 2019 Amazon-signed preloader (boot0). A cold boot reaches unlocked fastboot (rainbow).
- **Custom kernel boot:** ✅ **DONE** (2026-12-23). The verify-skip `expdb` patch lets unsigned custom kernels boot through the chain; confirmed on a true power-on cold boot (adb up, `4.4.22`, uid 2000). TWRP on `swdl` and the LineageOS port are now unblocked.
- **TWRP on `swdl`:** ✅ **BOOTS** (2026-12-23). TWRP 3.7.0 (root adb, headless-aware, all lidar partitions mountable, `twrp` CLI) boots from `swdl` via `twrp-t14k-sgeo.img` (our test14 kernel + cupcake's TWRP ramdisk, ramdisk relocated to 0x43478000 so it stops clobbering the kernel's reserved ramoops/ram_console at 0x444xxxxx). Two findings made it work: `fastboot reboot recovery` did not enter recovery on lidar, and the ramdisk load address had to move below the reserved region (sister-style). **Permanent recovery-entry fix now flashed + hardware-verified (2026-12-23, 23s/23t):** Kaeru `cmd_reboot_wrapper` writes the `boot-recovery` BCB to misc itself (`write_reboot_recovery()`) — `fastboot reboot recovery` → TWRP in one command, no host misc-write, self-cleaning (one-shot). expdb = rebootfix Kaeru `9719c68a` (stock `a0d23eef` preserved; BootROM rollback). Remaining polish: exercise TWRP operations. Full write-up: [`RECOVERY-FINDINGS.md`](RECOVERY-FINDINGS.md) (updates 23o–23t).

### ✅ Resolved: unlock confirmed on hardware (2026-12-20)

The corrected `tee1` was flashed and the full chain cold-boots to fastboot:

- **Flash (2026-12-20, ~21 min over BootROM/Kamakiri):** `tee1` reflashed with
  `tee-payload-lidar.img` (SHA-256 `188d732d…`). Only **7/10240 sectors**
  changed (the corrected addresses + `LK_PART_NAME` string), all written and
  read-back verified. `expdb` (Kaeru `9f2b9148…`) and `misc`
  (`FASTBOOT_PLEASE`) verified unchanged; `boot0` (2019 preloader) already
  correct and skipped.
- **Boot result:** cold boot → white LEDs 1…9 → **rainbow = fastboot**.
  `fastboot devices` enumerates the device.
- **`fastboot getvar all` confirms:** `product: LIDAR`,
  `pl_build_desc: 2b6f82c-20190926_195940` (the 2019 lidar preloader),
  `kaeru-version: 2.0.0-g14af1c2-dirty` (custom LK running),
  `antirback_*_version: 0xffff` (anti-rollback pinned), `secure: yes` +
  `unlock_status: false` (signature bypass, not an official flag flip —
  expected), `current-slot: a`, `slot-count: 2`, `boot-reason: BCB` (forced by
  `misc=FASTBOOT_PLEASE`). (`serialno`/`tu_code`/`unlock_code` withheld —
  private, per repo rules.)

This closes the "no persistent unlock" blocker. The analysis
below is retained as the historical record of how the two bugs were found and
fixed.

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

> **✅ Resolved (2026-12-20):** step 3b now runs with `LK_PART_NAME = "expdb"`
> and the corrected preloader addresses, so `bldr_load_part` loads Kaeru and
> the chain reaches fastboot (verified on hardware).

---

## 3. Flash History & Diagnostic Log

### Attempt 1 (2026-12-18 20:26 UTC):
- `LK_BOOT_MODE_SELECT_CALL_ADDR` was `0x41E0F9CA` (the `ldr r1, [r4]` after the `bl`). LK never called Kaeru's `boot_mode_select`, falling through to normal Android boot.

### Attempt 2 (2026-12-18 22:12 UTC):
- Corrected `LK_BOOT_MODE_SELECT_CALL_ADDR` to `0x41E0F9C6`. LK entered Kaeru's `boot_mode_select()`, which called `device_boot_keys()` → `mdelay(5)`. Crash inside `mdelay` (`MDELAY_FUNC_ADDR` 4 bytes past prologue).

### Attempt 3 (2026-12-19):
- Audited **every** function entry point in `mt8516-lidar.h` *and* `lidar_defconfig` against `lk_a.bin` disassembly; corrected the 3 crash entries plus 7 more; rebuilt (`9f2b9148…`); added LED-marker instrumentation to `board-lidar.c`.

### Attempt 4+ (2026-12-19):
- Flashed (19:36 run: expdb/tee1/misc already correct, boot0 2 sectors written). Cold boots stall at `0e8d:2000` → no lights. **Cause: tee1 is the diagnostic build (`LK_PART_NAME "nonexistent_diag"`), not a Kaeru failure.**

### Attempt 5 (2026-12-20): ✅ SUCCESS — fastboot reached

- Rebuilt `tee-payload-lidar.img` (SHA-256 `188d732d…`) with `LK_PART_NAME
  "expdb"` + cupcake-verified addresses (the `27df686` fix). Reflashed `tee1`
  only: 7/10240 sectors changed, all read-back verified; expdb/misc verified
  unchanged; boot0 already correct (skipped).
- Cold boot: white LEDs 1…9 → **rainbow = fastboot**. `fastboot devices`
  enumerates; `getvar` shows `kaeru-version 2.0.0`, `product LIDAR`.

---

## 4. Next Step

Unlock is done (a cold boot reaches unlocked fastboot). Remaining in this
repo's scope:

1. ~~Persistent unlock.~~ ✅ **DONE (2026-12-20)** — cold boot reaches unlocked fastboot.
2. ~~Open `fastboot flash`.~~ ✅ **DONE (2026-12-21)** — the `restricted on locked
   hw` gate is removed; TWRP already *writes* to `swdl` over fastboot
   ([`FASTBOOT-FLASH-RE.md`](FASTBOOT-FLASH-RE.md), F13).
3. **Boot TWRP on lidar** — the image is now on `swdl`; the remaining blocker is
   the recovery hand-off ~66 s boot-loop. See
   [`RECOVERY-FINDINGS.md`](RECOVERY-FINDINGS.md).
4. Optional: lidar UART — useful for kernel/boot bring-up.

The LineageOS **OS port** itself (fork `jxlarrea/lineageos-echo-kiosk-satellite`,
bring up `sources/device/amazon/lidar` from donut) lives in the separate
`echo-plus-2-lineageos` repo (not yet created). Full unlock plan:
[`UNLOCK-PLAN.md`](UNLOCK-PLAN.md).
