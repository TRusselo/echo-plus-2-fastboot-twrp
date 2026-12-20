# Recovery hand-off findings (swdl / Kaeru recovery path)

Diagnosis of why a self-built recovery image written to **swdl** boot-loops when
launched through the stock-LK **recovery hand-off**, and why fixing it is
**optional**. Captured 2026-12-20 so the work is recoverable if we return to it.

See also [UNLOCK-PLAN.md](UNLOCK-PLAN.md), [STATUS.md](STATUS.md),
[PLAN.md](PLAN.md) step 2.

## TL;DR

- A recovery image in **swdl** *does* load and run through the Kaeru/stock-LK
  recovery hand-off: the kernel executes and init runs to `post-fs`.
- But **every** recovery boot loops: ring climbs to ~10 LEDs, stalls, and the
  SoC resets at **~66 s** (preloader `0e8d:2000` blip each cycle), no adb.
- **Root cause: the recovery hand-off leaves the MediaTek watchdog armed.** The
  kernel does not auto-kick it and nothing in userspace kicks it in time, so it
  fires. The *normal* boot hand-off disables the WDT, which is why the identical
  kernel+ramdisk survives for minutes via the test-boot bridge.
- **This is no longer on the critical path.** We only need a one-time OS flash;
  A/B OTA updates need no recovery, and the initial flash can use unlocked
  fastboot or the test-boot bridge. The WDT fix is a small Kaeru patch we can do
  later if we ever want a persistent on-device recovery.

## What was tested (rules out the ramdisk)

All three payloads loop the same way through the recovery hand-off:

| Image | Kernel | Ramdisk | Recovery hand-off | Test-boot bridge |
| --- | --- | --- | --- | --- |
| `lidar-twrp-prod.img` | prod (`out-lidar`) | cupcake TWRP (external) | loops ~66 s | — |
| `lidar-prodkernel-testrd.img` | prod (`out-lidar`) | our test ramdisk (external) | loops ~66 s | — |
| `lidar-t13baked-recovery.img` | `out-lidar-t13` (ramdisk **baked in**) | baked test ramdisk | loops ~66 s | reaches 12 + adb |

The last row is decisive: the **exact kernel+ramdisk that boots to 12 LEDs + adb
via the test-boot bridge** boot-loops via the recovery hand-off. So the fault is
the **hand-off**, not any ramdisk payload.

LED read on the t13-baked recovery boot (user observed): brief LK markers, a blue
ring (kernel LED driver probing), then white **climbs to 10 and stalls**, resets
at ~66 s.

## Root cause: watchdog armed by the recovery hand-off

Kernel config (`out-lidar`, same in `out-lidar-t13`):

```
CONFIG_WATCHDOG=y
CONFIG_MEDIATEK_WATCHDOG=y          # mainline mtk_wdt driver + /dev/watchdog
# CONFIG_MTK_WATCHDOG is not set           (no vendor in-kernel auto-kick thread)
# CONFIG_WATCHDOG_HANDLE_BOOT_ENABLED is not set   (core won't ping a boot-armed WDT)
# CONFIG_WATCHDOG_NOWAYOUT is not set
# CONFIG_DEVMEM is not set           (can't poke WDT regs from userspace)
```

Consequences:

- The kernel does **not** auto-kick a bootloader-armed watchdog. Survival
  depends on the WDT's enable state **at kernel entry** (set by the LK hand-off),
  or on userspace opening and kicking `/dev/watchdog`.
- The **same** kernel+ramdisk, with **no** watchdogd, survives for minutes via
  the **test-boot bridge** (normal-boot hand-off) but resets at ~66 s via the
  **recovery** hand-off. ⇒ the normal hand-off **disables** the WDT; the recovery
  hand-off **leaves it armed**.
- Corroboration (good hunch from the user): the **cupcake TWRP** ramdisk ships
  `/sbin/watchdogd` but its init **never starts it** and never touches
  `/dev/watchdog` — so cupcake TWRP loops for the same reason.

### Userspace fix attempt — did NOT work

Added to our test ramdisk `init.rc`:

```
service watchdogd /sbin/watchdogd 10 20
    seclabel u:r:recovery:s0
# in `on fs`:
    start watchdogd
```

Flashed `lidar-prodkernel-wdt.img` → **still loops at ~10 / ~66 s**. Unconfirmed
why (no adb to inspect). Candidates: init blocks inside `on boot`
(`start radiostart`/`zbstart`/`class_start`) before the kick takes hold; or the
armed WDT is not the one `/dev/watchdog` controls; or watchdogd never ran.
`CONFIG_DEVMEM` is off, so a `toybox devmem` register poke is not possible.

Because userspace couldn't reliably stop it, the **robust fix is in LK**.

## LK reverse engineering (cupcake MT8516 build)

Binary: `eplus2-newunit/local/device/lk_a.bin` (and `lk_b.bin`, identical code).
MTK GFH header is 0x200 bytes: **payload base = file offset `0x200`**, maps to
**load address `0x41E00000`**. Thumb-2. Disassemble with capstone
(`CS_ARCH_ARM`, `CS_MODE_THUMB`); file offset = `vaddr - 0x41E00000 + 0x200`.

Key addresses:

| What | Address |
| --- | --- |
| `amzn_image_verify` | `0x41e011f0` |
| verify **call** in boot-image handler | `0x41e104b4` (bridge forces the branch at `0x41e104b8`) |
| unlock gate (`UNLOCK_CHECK_FUNC_ADDR`) | `0x41e01b6c` (fixed earlier this session) |
| boot-mode dispatcher | called at `0x41e0f9c6` → `FUN_41e10044`; branches converge at `0x41e1016e` |
| boot-image handler (builds cmdline, returns) | `FUN_41e10474` |
| `CMDLINE_APPEND` | `0x41e1ac98` |
| verifiedbootstate string table (tbb) | `0x41e1040c`, selected by lock/debuggable at `0x41e10508` / `0x41e1060a` |

Watchdog (TOPRGU `@0x10007000`, `mediatek,mt8167-wdt`; DT node present in
`mt8167.dtsi`):

| Function | Address | Notes |
| --- | --- | --- |
| `wdt_kick`/restart | `0x41e11d2c` | writes `0x1971` to RESTART (`0x10007008`) |
| `wdt_mode_cfg` (disable/config) | `0x41e11d3c` | MODE key `0x22000000`, clears enable bit |
| `wdt_sw_reset` | `0x41e11dc0` | writes LENGTH `0x1209` then spins (forced reset) |

**Prime suspect for the bug** — callers of `wdt_mode_cfg` (`0x41e11d3c`), only two:

- `0x41e0f57a`
- **`0x41e1016a`** — *inside the boot-mode dispatcher*, immediately before the
  common convergence point `0x41e1016e`. This is on the path the **normal** boot
  takes but the **recovery** branch skips (recovery `b`-jumps to `0x41e1016e`
  earlier). Exactly consistent with "normal disables the WDT, recovery doesn't."

> **Not yet confirmed:** trace which dispatcher branch the recovery path takes and
> verify it bypasses `0x41e1016a`. If so, the fix is a Kaeru hook that calls
> `wdt_mode_cfg(disable)` (or forces the recovery branch through `0x41e1016a`)
> before the recovery kernel jump.

### If we fix it later (Kaeru patch)

Kaeru lives in **expdb**, so any LK patch change means **reflashing expdb** —
a sensitive write that needs explicit user go-ahead. The current expdb (Kaeru
v-fix, `lidar-kaeru-vfix.bin`) is correct for the unlock; do not reflash it
except for this deliberate recovery fix. Kaeru hook mechanisms: `PATCH_CALL`,
`FORCE_RETURN`, `WRITE32`, `NOP`. Header:
`unlock-ref/kaeru/board/amazon/include/mt8516-lidar.h`;
board file: `unlock-ref/kaeru/board/amazon/board-lidar.c`.

## Why this is optional now (strategy)

Recovery only needs to work **once**, to install the OS the first time.

- **OTA updates:** this device is **A/B**. LineageOS A/B updates are applied by
  `update_engine` to the inactive slot while running, then slots flip — **no
  recovery/TWRP**. The template's OTA (HA **Firmware** entity + BiscuitService
  pulling our GitHub releases) rides on that. So no TWRP for updates, ever.
- **Initial flash — two TWRP-free routes already working:**
  1. **Unlocked fastboot** (Kaeru rainbow, confirmed): `fastboot flash
     boot_a/system_a/vendor …`. Board code exposes `fastboot flash`
     (`FB_CMD_FLASH_FUNC_ADDR`).
  2. **Test-boot bridge** (`eplus2-newunit/src/kernel-test/run_test_boot.py`):
     boots any kernel+ramdisk to a **root adb shell with the WDT disabled**;
     `dd` images onto partitions.
  - **Caveat to check first:** if the template layout uses **dynamic partitions
    (`super`)**, bootloader-fastboot can't write logical partitions (needs
    `fastbootd`, which lives in the OS/recovery). These Echo retrofits are almost
    certainly **static-partition** (not launched-on-Android-11), so plain
    fastboot/dd should work — confirm from the GPT / template before committing.

## Reproduction / artifacts

- **Images** (in `eplus2-newunit/local/twrp/`): `lidar-twrp-prod.img`,
  `lidar-prodkernel-testrd.img`, `lidar-t13baked-recovery.img`,
  `lidar-prodkernel-wdt.img`. Built with `src/kernel-test/mkboot.py`
  (`read_stock` + `pack`), cmdline patched at offset `0x40`.
- **Flasher:** `lidar-unlock-artifacts/flash_swdl_twrp.py`. swdl is GPT
  **LBA 150528, 65536 sectors (32 MB)**. Modes: `--yolo` (write-only, no
  read-back — reliable over the flaky link; **reads** stall, writes don't),
  `--region` (verified, image-region only), `--verify-image`.
- **BootROM entry:** unplug; **hold Action *before* reconnecting power**; wait for
  `0e8d:0003`. The Kamakiri handshake over this flaky link can stall for minutes
  and the flasher's Python stdout is **block-buffered** (looks hung but isn't);
  writes are reliable. A killed/half handshake **poisons** the BootROM — re-enter
  fresh. Wait specifically for `0e8d:0003` (not the `0e8d:2000` preloader
  boot-loop blips).
- **Test-boot bridge (known-good hand-off):** `run_test_boot.py` +
  `lk_bridge_other_slot.S` — swaps the slot name table and forces the verified
  branch at `0x41e104b8`; WDT ends up disabled; reaches markers 3/6/9/10/12 + adb.
- **LED markers:** LK lights up to **9** (`device_late_init`, Kaeru
  `board-lidar.c`). Kernel/init markers come from the **test ramdisk** `init.rc`
  writing `/sys/bus/i2c/devices/0-003f/frame`: early-init=**3**, init=**6**,
  fs=**9**, `on boot`=**10**, and `on property:ro.debuggable=1` ⇒ **12** + enable
  USB + start adbd. `ro.debuggable=1` comes from the ramdisk `default.prop`, not
  the cmdline. (Cupcake TWRP has no such markers.)
