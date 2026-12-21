# Recovery hand-off findings (swdl / Kaeru recovery path)

Diagnosis of why a self-built recovery image written to **swdl** boot-loops when
launched through the stock-LK **recovery hand-off**, and why fixing it is
**optional**. Captured 2026-12-20 so the work is recoverable if we return to it.

See also [UNLOCK-PLAN.md](UNLOCK-PLAN.md) and [STATUS.md](STATUS.md).

## ⚠️ Fastboot regression & recovery — read this first (2026-12-21)

**If a cold boot stops reaching rainbow fastboot and loops at ~10 white LEDs
instead, the most likely cause is a bad `expdb` Kaeru payload — re-run
`flash_unlock.py` to restore the proven chain. Do not re-debug misc, the
watchdog, the bridge, or volume keys first.**

What happened (cost ~32 h before it was spotted): during the recovery/TWRP
experiments above, `expdb` was reflashed with `lidar-kaeru-vfix.bin`
(SHA `ec4c6495…`) via `flash_expdb_kaeru.py` (its default `--image`). That
**vfix** build was made for a recovery-image `amzn_image_verify` bypass and
**does not cold-boot to fastboot** — it falls through to a normal/recovery
kernel boot (ring climbs to 10 and loops). Because the symptom (10-white loop)
looked identical to the recovery hand-off bug, it was misdiagnosed as a
watchdog/bridge/misc problem. It was none of those:

- `misc = FASTBOOT_PLEASE` was present and correct the whole time (verified by
  `set_bcb.py` and by `flash_unlock.py`'s read-back).
- Volume-down cold boot (`HAVE_BOOT_KEYS`, `GPIO_KEY_VOLUME_DOWN`) also failed —
  because the **wrong Kaeru** was the thing ignoring every fastboot trigger.
- The one real change since fastboot last worked was the `expdb` Kaeru swap.

**Proof the vfix swap was the regression:** the displaced region saved by
`flash_expdb_kaeru.py` at
`lidar-unlock-artifacts/backups/expdb_region_20261220_085351/expdb-region-live.bin`
hashes to exactly the **proven** Kaeru `9f2b9148…` — i.e. the vfix overwrote the
good payload.

**The recovery that worked (2026-12-21):** re-ran the proven installer
`lidar-unlock-artifacts/flash_unlock.py` over BootROM (mtkclient `.venv` python).
It pins `KAERU_SHA = 9f2b9148…`, `TEE1_SHA = 188d732d…`, boot0 `ab0869c0…`, and
restored the chain with read-back verification:

- `expdb (Kaeru)`: **49/20480 sectors changed** — vfix → proven `9f2b9148` ← the fix
- `tee1 (Koboreru)`: 0/10240 changed (already `188d732d`)
- `misc (FASTBOOT_PLEASE)`: 1/8 changed
- `boot0`: skipped (already the 2019 preloader)

Cold boot (no button) → white 1…9 → **rainbow**; `fastboot devices` enumerates.
(`current-slot` came back as **b**, flipped from the original `a` during the
experiments — harmless; `misc=FASTBOOT_PLEASE` forces fastboot regardless of
slot. Flip back with `fastboot --set-active=a` only if a future step needs it.)

**Rule going forward:** the proven, rainbow-producing `expdb` Kaeru is
`lidar-kaeru.bin` (**`9f2b9148…`**), *not* `lidar-kaeru-vfix.bin`. Never leave
the vfix build in `expdb`. Any `expdb` experiment that doesn't restore
`9f2b9148` before a cold boot will kill fastboot. To recover, always re-run
`flash_unlock.py` (not `install_lidar_bootchain.py`, which pins different,
older hashes). The vfix build remains **unproven** for cold-boot fastboot and
should only ever be tested with a way to roll back in the same BootROM session.

## TL;DR

- A recovery image in **swdl** *does* load and run through the Kaeru/stock-LK
  recovery hand-off: the kernel executes and init runs to `post-fs`.
- But **every** recovery boot loops: ring climbs to ~10 LEDs, stalls, and the
  SoC resets at **~66 s** (preloader `0e8d:2000` blip each cycle), no adb.
- ~~**Root cause: the recovery hand-off leaves the MediaTek watchdog armed.**~~
  **DISPROVEN 2026-12-21 (source + live-DTB evidence).** The kernel binds the
  watchdog driver and disables the WDT itself, early in boot, regardless of the
  hand-off:
  - `drivers/watchdog/mtk_wdt.c` is built in (`CONFIG_MEDIATEK_WATCHDOG=y`;
    `CONFIG_MTK_WATCHDOG` is **not** set, so there is no competing vendor RGU
    driver). `mtk_wdt_probe()` calls `mtk_wdt_stop()` (clears `WDT_MODE_EN`)
    before registering, i.e. during `device_initcall`, **before** userspace
    writes any LED marker.
  - The **live DTB** carved from `local/device/boot_a-live.bin` *and* from
    `lidar-t13baked-recovery.img` has
    `toprgu@10007000 { compatible = "mediatek,mt8167-wdt", "mediatek,mt6589-wdt";
    interrupts = <0 0xc6 2>; }`. The driver's `mtk_wdt_dt_ids` matches the
    `mt6589-wdt` fallback, so it **binds**, and the `interrupts` property is
    present so probe does **not** bail before `mtk_wdt_stop()`.
  - `WDT_MAX_TIMEOUT = 31` s, so the TOPRGU HW watchdog cannot by itself produce
    a ~66 s reset once the driver has stopped it that early.
  - Since the recovery boot *reaches* marker 10 (userspace `on boot`), the kernel
    was long past watchdog probe, so the WDT was already disabled. The ~66 s
    reset is therefore **not** the TOPRGU watchdog. The LK RE of `wdt_mode_cfg`
    below is still accurate about what *LK* does, but it does not explain the
    loop, because the kernel overrides it.
  - **True cause: still unidentified.** It is ramdisk-independent (stock cupcake
    TWRP, our test ramdisk, and the baked-in test ramdisk all loop identically),
    so it is in the stock-LK recovery hand-off *environment* (cmdline / boot
    args / memory / a non-TOPRGU reset source such as a PMIC or thermal reset),
    not in the kernel's WDT handling. Pinning it needs on-device evidence — the
    MTK reset reason read on a bridge boot taken right after a recovery reset, or
    an LK/serial log — which we have not captured.
- **CORRECTION 2026-12-20: TWRP _is_ needed for the template's OTA.** An earlier
  draft said A/B OTA uses `update_engine` and needs no recovery — that is wrong
  for this template. jxlarrea's updater
  (`common/dot/biscuit-service/SystemUpdate.java` + `twrp-update.sh`) offers no
  update unless `twrp-update.sh` is present, then writes an `openrecoveryscript`,
  `reboot("recovery")`, and block-flashes `system` **inside TWRP 3.7.0_9-0**
  (it checks `ro.twrp.version` exactly). So a template-faithful OTA needs TWRP
  booting from `swdl`, and this WDT boot-loop is back on the path — **for OTA,
  not for the first flash.**
- **What is _not_ blocked:** the one-time **initial** OS install — it can use
  unlocked fastboot or the test-boot bridge (`dd` the inactive slot). So the repo
  fork, device tree, Docker build and first install all proceed now; only
  release N→N+1 OTA needs TWRP.
- **Fix path (updated 2026-12-21):** there is **no kernel WDT fix to make** — the
  kernel already binds the driver and disables the WDT (see the disproven root
  cause above), and an expdb/Kaeru WDT patch would not address the real cause.
  Settling the TWRP/OTA path now requires genuine re-diagnosis of the recovery
  hand-off from on-device evidence (reset reason / serial), not a WDT patch.
  Because TWRP only gates release N→N+1 (not the first install), the pragmatic
  order is: do the repo/device-tree/build/first-install work first, then
  re-diagnose recovery with a proper reset-reason capture. The last-resort
  alternative remains rewriting the shared updater to flash from Android (no
  recovery), at the cost of an upstream-merge conflict on every sync.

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
a sensitive write that needs explicit user go-ahead. **Correction (2026-12-21):**
the expdb Kaeru that cold-boots to fastboot is `lidar-kaeru.bin` (`9f2b9148…`),
**not** `lidar-kaeru-vfix.bin` (`ec4c6495…`). The vfix build was flashed here
during the recovery experiments and **broke cold-boot fastboot** (see the
regression section at the top). If a recovery-oriented Kaeru is rebuilt, it must
preserve the cold-boot fastboot path, and any test must be able to restore
`9f2b9148` (via `flash_unlock.py`) in the same BootROM session before power-cycling.
Kaeru hook mechanisms: `PATCH_CALL`,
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

## Update 2026-12-20 — cupcake chain fully traced + normal cold boot ALSO loops

Two findings this session that change the picture:

**1. A NORMAL cold boot loops too — not just the recovery hand-off.** After the
`misc` write (slot B active, command field zeroed = normal boot), a buttonless
cold boot of slot B (test kernel 14, baked ramdisk) looped at **~66 s**, ring at
**10**, preloader `0e8d:2000` blip each cycle (user's dmesg: device #63→66, 66 s
apart). So the loop is **not** recovery-specific.

This undermines the earlier "normal hand-off disables the WDT, recovery doesn't"
conclusion: that was inferred from the **test-boot bridge** surviving — but the
bridge enters via **BootROM/DA, and the DA disables the WDT** (mtkclient logs
"Disabling Watchdog…"). So the bridge survives because **DA** killed the WDT, not
because the normal LK path does. The real normal cold boot (preloader→Kaeru→LK,
no DA) **loops like recovery.** ⇒ on every *real* boot the WDT is armed and Kaeru/
LK does **not** disable it; only the DA path does.

**2. Full cupcake-chain trace (Koboreru → Kaeru → kernel → TWRP):**

- **Kaeru board:** `board/amazon/board-lidar.c` includes `mt8516-common.h` — lidar
  runs the **same** Kaeru common board as cupcake (`board-mt8516-common.c`). That
  common file's only WDT refs are the `WDT_NONRST_REG` (0x10007024) boot-flag
  scratch register; it **never calls `mtk_wdt_disable()`** before the kernel jump.
  Kaeru *has* a disable (`drivers/wdt/mtk_wdt.c: mtk_wdt_disable()` clears
  `MODE_ENABLE`; some boards e.g. realme call it) but the Amazon MT8516 path does
  not. So Kaeru leaves the WDT as the preloader armed it, for **both** cupcake and
  lidar.
- **Kernel:** lidar `drivers/watchdog/mtk_wdt.c` `mtk_wdt_probe()` **does** call
  `mtk_wdt_stop()` (line 478, clears `WDT_MODE_EN`) before registering. So the
  kernel *does* try to disable it early — yet the device still resets at ~66 s
  after reaching userspace (marker 10). Either the stop doesn't stick against the
  preloader's arming, or something re-arms it, or the ~66 s reset isn't TOPRGU.
- **Cupcake TWRP ramdisk:** its init **never starts `watchdogd`** and never opens
  `/dev/watchdog` (confirmed across all its `init*.rc`). On real cupcake hardware
  it boots fine — so on cupcake the kernel's probe-time disable **is** sufficient.
- **Our test ramdisk:** DOES `start watchdogd` at `on fs` (added earlier as a
  *fix* to kick the WDT). It is **still looping**, so watchdogd is **not**
  successfully kicking it. `default.prop` has `ro.debuggable=1`, so marker 12
  *should* fire — on the bridge boot it does and stays up; on cold boot the device
  resets before/around marker 12.

**Net:** the contest is between (a) userspace watchdogd arms-but-fails-to-kick vs
(b) the kernel's probe-disable not holding against the preloader-armed WDT vs
(c) a non-TOPRGU reset (PMIC/thermal). Cupcake proves its kernel's disable holds;
ours apparently doesn't, or watchdogd re-arms it. **Only on-device evidence
decides.**

### Decisive capture (now identified, not yet run)

The kernel has **`CONFIG_MTK_RAM_CONSOLE=y`** (DRAM `0xF912D000`), which records
the **reset reason** and the **previous boot's kernel log**, both surviving the
reset. So a **test-boot bridge** (`run_test_boot.py`, WDT disabled by DA → stays
up with adb), taken **right after a cold-boot loop**, can read:

- `/proc/last_kmsg` — the looping boot's kernel log up to the instant it died
  (ends in a WDT IRQ / panic ⇒ software/WDT; cuts off clean ⇒ hard reset).
- the MTK RAM-console **reset reason** (`/sys/fs/pstore/*` or `/proc/mtk_ram_console`
  / a dmesg "last reboot reason" line), which names WDT vs SW vs PMIC.
- the current boot's `MTK_WDT_NONRST_REG(%x)` probe print and `/proc/cmdline`.

This is the exact evidence the TL;DR flagged as never captured. Run it next,
before any Kaeru/kernel WDT patch — the fix differs per reset cause.

## Update 2026-12-20b — "what is different from cupcake?" narrowed to OUR kernel

Controlling for the shared parts, the difference is **the kernel**:

- **Preloader = the cupcake build** (per git log "lidar preloader is the cupcake
  build"), and **Kaeru LK is the shared `mt8516-common`** (board-lidar includes
  it; it never disables the WDT). So preloader and LK are **not** the difference.
- cupcake runs its **native** kernel; we run a **donut-ported** kernel on lidar.
  cupcake's kernel survives a Kaeru cold boot; ours loops. ⇒ the fault is our
  kernel's early bring-up on lidar.
- cupcake's kernel has **no embedded config** (no IKCONFIG), so no direct diff;
  its strings show the **same mainline** `mediatek,mt8167-wdt` / `mt6589-wdt`
  TOPRGU driver we use — so the *driver* isn't the difference, its *outcome on
  lidar* is.

**Leading hypothesis (kernel-local, lidar-specific):** our `mtk_wdt_probe()`
disables the WDT via `mtk_wdt_stop()` **only if it gets past `request_irq()`**
(line 457 → on failure `return err` at 460, **before** the stop at 478). If the
toprgu interrupt doesn't bind on lidar (`request_irq` fails, or the node binds
differently than on cupcake), the preloader-armed TOPRGU stays armed →
dual-mode IRQ+reset ≈ 2×31 s ≈ the **~66 s loop**. The **test-boot bridge hides
this**: the DA disables the watchdog before the kernel runs, so we have **never
exercised our kernel's own WDT path on a real boot** until this cold boot.
Secondary candidate: `# CONFIG_MTK_PMIC is not set` in our defconfig, so a
PMIC-side (MT6392) reset would go un-disarmed; cupcake's kernel has mt6392.

**IRQ hypothesis REFUTED offline (2026-12-20b, DTB inspection).** Carved the 5
lidar DTBs from `boot-test14.img` and decompiled. The `toprgu@10007000` node:
`interrupts = <0 198 2>` (3-cell), inherits the top-level `interrupt-parent =
<0x01>` = `intpol-controller@10200620` (`mediatek,mt6577-sysirq`, `#interrupt-
cells = 3`, parent = GIC `arm,gic-400` phandle `0x0e`). This is the **same**
interrupt path and format as the `mmc@11120000/11130000` controllers
(`<0 0x4e 8>` / `<0 0x4f 8>`) which **work** (the device reaches userspace). So
`irq_of_parse_and_map` + `request_irq` **succeed**, `mtk_wdt_stop()` **runs**, and
the kernel **does** disable the TOPRGU. ⇒ the loop is **not** a failed-IRQ /
armed-TOPRGU. This matches the original "DISPROVEN" note and the fact that the
reset is ~66 s **after** reaching marker 10 (long past WDT probe).

Residual contradiction to resolve on-device: ~66 s = 2×31 s is a TOPRGU dual-mode
*signature*, yet the kernel disables TOPRGU and nothing opens `/dev/watchdog`
(no watchdogd) to re-arm it. So either something re-arms TOPRGU after probe, or
it is a **non-TOPRGU** reset whose timing is ~66 s (PMIC MT6392 — our defconfig
has `# CONFIG_MTK_PMIC is not set`; cupcake's kernel has mt6392). The DTB cannot
settle this; it needs the on-device dmesg below.

**The one check that settles it** (uses the known-good bridge, no serial): bridge
-boot to adb and `dmesg | grep -i wdt`:
- `Watchdog enabled (timeout=31 …)` ⇒ probe succeeded, WDT stopped ⇒ **not**
  TOPRGU (look at PMIC/thermal).
- `mtk_wdt_probe : failed to request irq` / no such line ⇒ probe failed ⇒ TOPRGU
  left armed ⇒ that's the loop; fix is our kernel's WDT IRQ/DTB bring-up.

Note: the earlier "remove watchdogd" idea is **moot** — boot-test14's baked
init.rc does **not** start watchdogd (the lone `watchdogd` string in the kernel
is the SELinux label `u:r:watchdogd:s0`), and Kaeru has **no `fastboot boot`**
command (only flash/erase/reboot/oem), so a RAM-boot test isn't available.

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

## Update 2026-12-21b — recovery re-tested on the PROVEN chain (gatefix expdb)

With the lock gate removed (`fastboot flash` now works, see
[FASTBOOT-FLASH-RE.md](FASTBOOT-FLASH-RE.md) F13) and the **proven** Kaeru
`9f2b9148` + gatefix in expdb, the recovery hand-off was re-exercised entirely
over fastboot (no BootROM needed — `fastboot reboot recovery` self-returns to
rainbow in a few seconds). New facts, none previously written down:

**1. The symptom is NOT the old ~66 s hang. It is a ~2 s self-reboot.** A recovery
boot now runs: preloader → LK → kernel to **~10 white LEDs**, holds **~2 s**, then
**reboots itself back to rainbow fastboot** — it does *not* hang/loop at 66 s. The
old 66 s loop was the vfix-in-expdb regression (top of this doc); on the proven
chain the behaviour is different and cleaner. Confirmed identical for **both**
`lidar-twrp-prod.img` (our kernel + cupcake TWRP ramdisk) **and**
`lidar-t13baked-recovery.img` (our kernel + baked test ramdisk + root adb) — so
the **ramdisk is ruled out again**. The fault is the recovery **boot/hand-off
environment**, not the payload.

**2. Recovery mode-selection WORKS (two independent routes).** Both set
`BOOTMODE_RECOVERY` and load swdl:
   - `set_bcb.py --command boot-recovery` (writes misc command field, sector 0,
     `BOOTLOADER_MESSAGE_OFFSET_IN_MISC = 0`), and
   - `fastboot reboot recovery` (Kaeru `cmd_reboot_write_message` →
     `write_bootloader_command("boot-recovery", overwrite=true)`).
   `boot-recovery` is **not sticky and not for-ramdisk** (`lib/recovery.c`), so
   `set_bootmode_from_message` **consumes/clears it after one boot** — recovery is
   a **one-shot**; the next boot is NORMAL and returns to fastboot. This is why a
   single `fastboot reboot recovery` shows two preloader cycles (recovery boot,
   then the normal→fastboot boot).

**3. TWO fastboot-pin mechanisms; misc `FASTBOOT_PLEASE` is the robust one.**
Supersedes the earlier "sticky FASTBOOT_PLEASE pins fastboot" theory AND the
first draft of this finding (which wrongly said the RTC flag alone pins it).
   - **RTC/boot-flag (cold boot only):** Kaeru reports `boot-reason: RTC` (via
     `fastboot getvar boot-reason`) when misc is empty and the device cold-boots —
     `boot_mode_select` step 4 (`read_rtc_mode(RTC_PDN1_FAST_BOOT)` /
     `read_boot_flag(WDT_NONRST_FASTBOOT)`, only if bootmode is still NORMAL). The
     cold-boot chain (BootROM→preloader→Koboreru) re-arms this flag each cold boot.
     The cupcake installer pins fastboot this way (`modules/main.py` step 11
     `device.set_fastboot_flag()`, stage2 opcode `0x6000`) and leaves misc clear.
   - **misc `FASTBOOT_PLEASE` (sticky, always):** `boot_mode_select` step 2,
     overrides nothing below it and survives every boot. Our lidar installer wrote
     this (found by `set_bcb.py`).
   - **CAUTION — the RTC flag does NOT survive a warm `fastboot reboot`.** Proven
     the hard way 2026-12-21: with misc command **empty** (FASTBOOT_PLEASE had been
     overwritten by recovery-mode tests and not restored) and the active slot set
     to `a`, a plain `fastboot reboot` **normal-booted slot a = stock Fire OS**
     (user saw the "amazon / AEOLR" splash; `0e8d:2008` on the bus). The RTC flag
     is re-armed only by the cold-boot chain, not by an LK-initiated warm reboot,
     so with empty misc a warm reboot falls through to a normal boot of the active
     slot. Letting stock Fire OS boot reflashes the Zigbee RCP (undoes our router
     firmware; recoverable from the saved GBLs — see the Zigbee memory note).
   - **RULE:** keep `misc = FASTBOOT_PLEASE` as the resting state. If a recovery
     test consumes/overwrites it, **restore it** (`set_bcb.py --command
     fastboot_please`, misc sector 0 only, read-back verified — does not touch the
     unlock chain) before any warm reboot or `--set-active`. Recovery from a stock
     boot: power off, enter BootROM (not a normal boot), run that restore, then
     cold-boot to rainbow fastboot.

**4. The reset happens BEFORE USB bring-up (not a host-attach race).** A 0.15 s
`lsusb` + `adb devices` poller armed before `fastboot reboot recovery` saw **only
the preloader (`0e8d:2000`) per cycle and never any adb/MTP/Google gadget**. So
recovery userspace dies ~2 s after `on boot` (marker ~10), **before** marker 12
(USB enable + adbd). The user's "needs a host hook like BROM" idea is therefore
not an enumeration-timing race — nothing enumerates to attach to.

**5. Stock lidar `swdl` is ENTIRELY ZERO — Amazon shipped lidar with an empty
recovery partition.** (`full-dump-2026-12-16/swdl.bin`, 32 MB, all `0x00`.) lidar
stock recovery is **recovery-as-boot**: stock `boot_a` ramdisk contains
`/sbin/recovery` and `init.recovery` (selected by Amazon's `rdinit=sbin/multi_init`),
with **no** `system_root` / `skip_initramfs` / `force_normal_boot`. So stock lidar
never booted anything from `swdl`; we are the first to put a bootable image there.

**6. Cupcake is NOT structurally different — same layout, same method.**
`gpt-cupcake.bin` has the identical A/B set (`boot_a boot_b swdl system_a
system_b …`), and `fastboot-step.sh` is exactly our two commands
(`fastboot flash recovery twrp` + `fastboot reboot recovery`). So partition
scheme and method are **not** the difference between cupcake-works and
lidar-resets.

**7. cmdline / load base are not the differentiator.** All boot/recovery images
share `base = 0x40078000`, `pagesize = 2048`. Cupcake TWRP and our TWRP have the
**byte-identical** cmdline `bootopt=64S3,32N2,64N2 androidboot.selinux=permissive
buildvariant=eng`. (Stock fireos `boot_a` cmdline is `… buildvariant=user` + a
`veritykeyid`.) The LK `CMDLINE_APPEND` at runtime is not yet captured.

**Net / still open:** recovery routing and flashing are solved; the lone remaining
unknown is **why the recovery kernel resets ~2 s into a REAL (non-DA) boot**, where
cupcake's native kernel survives and ours (donut-ported) does not. The one check
that names the cause is still uncaptured: **test-boot bridge right after a recovery
reset → `/proc/last_kmsg` + MTK RAM-console reset reason** (the bridge survives
because the DA disables the WDT; recovery itself never gives adb). The gatefix now
lets us iterate recovery images over fastboot without BootROM, but the reset-reason
capture itself still needs one BootROM/bridge boot.
