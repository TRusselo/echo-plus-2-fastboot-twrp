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

## Update 2026-12-21c — the test-boot bridge is DEAD post-unlock; the 2 s reset is NOT recovery-only

This session set out to diagnose the ~2 s recovery reset so TWRP (and the OS) can
boot. Two hard results, both change the plan. **All device state and commands
below are logged so they can be confirmed without trusting memory.**

### A. The test-boot bridge can no longer boot our kernel (blocked by the unlock)

The `run_test_boot.py` bridge was the one way to get our kernel to a root adb
shell (it enters via BootROM/DA, which disables the watchdog). **It no longer
works on the unlocked unit, and cannot be made to work by the obvious fixes.**

- Symptom (user-confirmed): after the bridge uploads the patched preloader + LK
  bridge + snapshot and sends the `0x4001` jump, the device **stays in BootROM
  (`0e8d:0003`)** — it does not leave and come back. i.e. `jump(0)` returned to
  MTKClient's stage1 loop; the preloader never took over.
- The bridge runs the **saved original preloader** (captured pre-unlock,
  `local/device/preloader-from-sram.bin`) in SRAM. Static RE showed the build,
  SRAM layout (stage1 @ `0x100A00`, clear of the bridge's `0x201000`/`0x227000`/
  `0x230000` regions), protocol (`0x4000` write ACKs, `0x4001` jump) and code are
  all **correct and unchanged** since the bridge last worked (Dec 16). The only
  change between working and failing is the **unlock** (Dec 20).
- **Root cause: `tee1` = Koboreru.** The preloader loads and verifies the TEE and
  jumps to ATF as a normal part of boot — confirmed by its own strings:
  `tee1`/`tee2`, `%s bldr load tee part ret=...`, `TEE load fail`/`TEE verify
  fail`, `%s Others, jump to ATF`, `Jump to ATF, then 0x%x and 0x%x`, plus a full
  `[ANTI-ROLLBACK]` block reading RPMB. The bridge's `lk_bridge_other_slot.S`,
  after patching LK, **calls back into the bypassed preloader function**
  (`ldr pc,=0x20e199`) — it does **not** skip the TEE/ATF handoff. Pre-unlock
  `tee1` was stock Amazon TEE (benign, returns to LK), so the bridge reached our
  kernel. Post-unlock `tee1` is **Koboreru**, an exploit payload that hijacks the
  boot (it chains into Kaeru). So when the bridge's preloader loads `tee1`,
  Koboreru runs and the bridge never cleanly hands to our LK.
- **Why "port the bridge to the 2019 preloader" does NOT fix it.** The live boot0
  2019 preloader (`lidar-unlock-artifacts/lidar_2019_preloader_downgrade_boot0.bin`,
  GFH at file `0x800`, load `0x200d00`, same MT8167 family as the original) was
  analysed. The 3 bridge patches do mostly port:
  - Patch 1 (orig `0x2153D0`) → 2019 `0x214fb0` (identical context, same skip).
  - Patch 3 (orig `0x20E5B4`, the LK-handoff hook) → 2019 **`0x20e486`** (the
    `bl 0x20e0d8` in `mov.w r2,#0x340; bl fn; bl fn2; add sp,#0x128; pop{…pc}`);
    the lk_bridge return constants would become `0x20e0d9`/`0x20e48b`.
  - Patch 2 (orig `0x20E290`) — the 2019 build reorganised this region; not yet
    located.
  But **both** preloaders load the same hijacked `tee1`, so a ported bridge would
  still be hijacked by Koboreru. The only real fixes would be a NEW preloader
  patch that skips the TEE/ATF load (deep RE, and arm64 LK likely won't boot
  without ATF setting up EL3→EL1), or temporarily restoring stock `tee1` (undoes
  the unlock, needs explicit per-write go-ahead). **Conclusion: abandon the
  bridge as a kernel-boot/capture path on the unlocked unit.** This retires the
  earlier updates' repeated recommendation to capture `/proc/last_kmsg` + the MTK
  RAM-console reset reason "via a test-boot bridge" — that route is gone.

### B. A plain NORMAL boot of `boot_b` (test14) also resets at ~2 s — needs reconciliation

Because the bridge is dead, we tried to capture the reset reason via the
follow-on **normal** boot (recovery is a one-shot; the next boot is normal), then
read the RAM console over adb. In setting this up we observed the key fact:

- **`fastboot` oem toolbox** (Kaeru 2.0.0, `kernel: lk`): `oem print-bcb`,
  `oem flags`, `oem mem read|write <addr> [len]`, `oem reload-bcb`,
  `oem partitions`, `oem idme`, `oem append-cmdline`, `oem reboot-recovery`,
  `oem reboot-wmfk`, `oem relock`.
  - `oem print-bcb` is the **authoritative** active-slot source. `getvar
    current-slot` is **unreliable** (reported `a` while `print-bcb` showed
    `Active slot: b` right after `fastboot --set-active=b` returned OKAY; the BCB
    boot_ctrl magic is `0x42424100`, Slot B prio=15 success=1).
  - `oem mem read` **hangs the flaky USB link** (timed out, needed a device
    re-enumerate to recover). Not usable for a RAM-console read in practice.
  - `getvar` state at the time: `secure: yes`, `unlock_status: false`,
    `rpmb_state: 1`, `antirback_{pl,tee,lk}_version: 0xffff`,
    `pl_build_desc: 2b6f82c-20190926_195940` (the 2019 preloader),
    `lk_build_desc: 6f7225e-20230407_030004`.
- **Slot + pin changes made (confirmed, not inferred):**
  - `fastboot --set-active=b` → `oem print-bcb`: **Active slot: b** (our custom
    adb kernel test14 lives on `boot_b`). This also removes the stock-boot trap:
    a normal boot now lands on our kernel, not stock `boot_a`.
  - Cleared the fastboot pin over BootROM with `set_bcb.py --command ""`
    (mtkclient `.venv` python; stage1/stage2 from `brom-payload/`): misc sector
    51200 command field `'fastboot_please'` → `''`, **read-back verified**. Only
    the 32-byte command field changed; boot_ctrl untouched.
- **The observation (user's eyes + bus watcher):** a plain normal **cold** boot
  of slot b, pin cleared, went: **~10 white LEDs → held ~2 s → self-reboot →
  flash white ring → rainbow (fastboot).** The USB watcher saw only `0e8d:2000`
  (preloader) then the fastboot gadget — **no adb ever enumerated.** So the custom
  kernel on `boot_b` reaches userspace (~marker 10) on a REAL boot and resets at
  ~2 s, **before** USB/adb (marker 12) — the **same signature as the recovery
  hand-off.**
- **This conflicts with the standing belief that "the custom kernel normal-boots
  fine with no 2 s reboot,"** and the conflict is now the crux. Possible
  reconciliations (unresolved — needs the device owner's history):
  1. the known-good normal-booting kernel is a **different build** than
     `boot_b`/test14 (a newer "last week" kernel elsewhere / another slot);
  2. "works on normal boot" was actually seen **via the bridge** (DA disables the
     WDT), not a real preloader→Kaeru→LK boot;
  3. `boot_b` was changed/corrupted during the earlier experiments.
- **Implication if B holds as observed:** with the bridge dead **and** a real
  normal boot resetting at ~2 s before adb, there is currently **no way to reach
  an adb shell / dmesg / the RAM console on this unit** via the proven chain. The
  "read the reset reason on the follow-on normal boot" plan then cannot work,
  because that normal boot itself never reaches adb. Settling this needs either
  the kernel/slot reconciliation above, or a **UART serial console** (ground
  truth, unlock-independent; UART pads not yet wired).

### C. Leading hypothesis (device owner's insight): custom kernel ↔ 2019 preloader incompatibility

The custom kernel was built and all its "working" testing was done **before** the
boot0 preloader was downgraded to the 2019 build for the unlock. Crucially, the
custom kernel (unsigned) has **only ever** been booted via the **test-boot
bridge**, which (a) runs the **saved *original* preloader**
(`preloader-from-sram.bin`, pre-downgrade) in SRAM, and (b) enters via the **DA,
which disables the watchdog**. So the kernel has **never** run on a real boot
under the 2019 preloader, and **never** with its own WDT-handling actually
exercised (the DA always pre-disabled the WDT in testing).

A real cold boot now is `BootROM → 2019 preloader → Koboreru → Kaeru → LK →
kernel`, with nothing disabling the WDT. That exact path had never succeeded until
the post-unlock attempts — which reset at ~2 s (both recovery and, per **B**, a
plain normal boot of `boot_b`/test14). So the ~2 s reset is consistent with a
**kernel-vs-2019-preloader bring-up incompatibility**, not a recovery-specific
bug. This resolves the apparent conflict in **B**: "normal boot works" was true
only under the *original* preloader via the bridge (WDT disabled by the DA); a
real boot under the 2019 preloader is a different, previously-untested case.

Candidate mechanisms:
1. **Watchdog (prime suspect).** The 2019 preloader arms the TOPRGU WDT; the
   kernel's `mtk_wdt_probe()`/`mtk_wdt_stop()` is supposed to disable it but was
   **never exercised on a real (non-DA) boot**. A ~2 s reset is watchdog-shaped.
   This un-"disproves" the earlier WDT dismissal, which assumed the kernel's stop
   works. (Note: does not contradict the DTB IRQ analysis — the question is
   whether the stop *holds* against what the 2019 preloader armed, and what
   timeout the 2019 preloader uses.)
2. **EMI/DRAM/clock/memory-layout** differences between the 2019 (older) and
   original preloaders in what is handed to LK/kernel.

**Cannot swap the preloader** — the 2019 build is required for the Koboreru
unlock. So any fix must make the **kernel** (or a Kaeru LK hook) survive the 2019
preloader's bring-up; most likely a robust early WDT disable on a real boot.

**Next investigations (offline, binaries in hand):** RE the WDT arming/timeout the
2019 preloader writes to TOPRGU (`0x10007000`) vs the original
(`preloader-from-sram.bin`); compare the EMI/memory-layout each hands off. Then,
on-device, build a kernel (or Kaeru hook) that force-disables the WDT very early
and test a real cold boot of `boot_b` (watch the ring past ~2 s). This is also the
remaining way to settle **B**: whether the issue is the WDT specifically or a
broader preloader bring-up mismatch.

#### C.1 — WDT RE done 2026-12-21c: the preloader watchdog is RULED OUT

Disassembled the TOPRGU WDT-arm in both preloaders (capstone, bodies carved at GFH
`0x800` / file `0x300`, load base `0x201000`):

- 2019 arm function @ `0x218318`, original @ `0x21876c` — **byte-identical logic**:
  `mov.w r2,#0x5000` → `str r2,[LENGTH 0x10007004]`; `movw r3,#0x5008`
  (`0x5000|key 0x08`); then MODE `0x10007000` |= `0x59000000` (key) | `2` (enable).
- **Timeout = 10 s.** Kernel `mtk_wdt.c` encodes `reg = (timeout<<6)<<5 | 0x8`, so
  `timeout = reg>>11`; `0x5000>>11 = 10`. (`WDT_MAX_TIMEOUT = 31`.)
- So **both** preloaders arm an identical **10 s** TOPRGU watchdog. A 10 s WDT
  **cannot** cause the observed ~2 s reset, and the 2019 downgrade did **not**
  change the WDT arming. **The TOPRGU watchdog is ruled out as the 2 s reset
  cause** — consistent with earlier updates' suspicion of a non-TOPRGU reset.

Caveat for the broader compatibility question: the two preloaders are nonetheless
**different builds** (only ~6% byte-identical in the common prefix; sizes 145716
orig vs 144004 2019). So a kernel↔2019-preloader incompatibility is still possible
in **other** bring-up (PMIC / clocks / EMI / memory handoff) — just not the WDT.

**New leading candidate for the 2 s reset: the PMIC (MT6392).** Our kernel has
`# CONFIG_MTK_PMIC is not set` (cupcake's kernel drives mt6392). MTK PMICs commonly
have a boot/long-press reset timer that must be serviced; a different-build 2019
preloader configuring the PMIC + a kernel that never services it fits a fast
(~2 s) reset that reaching userspace (~marker 10) does not prevent. **Decisive
test (on-device):** build a kernel with `CONFIG_MTK_PMIC`/mt6392 enabled, flash to
`boot_b`, real-boot, watch the ring past ~2 s. Offline corroboration: compare
PMIC-wrapper (PWRAP) init between the two preloaders. (Still gated on the **B**
reconciliation — confirm `boot_b`/test14 is the same image believed to normal-boot
cleanly, or a different build/slot.)

### Device state left at end of session

Sitting in **rainbow fastboot**; **active slot = b**; **misc command field is
EMPTY** (FASTBOOT_PLEASE was cleared and **not yet restored**). Resting-state rule
(keep `misc = FASTBOOT_PLEASE`) is therefore currently **not satisfied** — restore
with `set_bcb.py --command fastboot_please` over BootROM before relying on the
device. Unlock chain (boot0/tee1/expdb) untouched; nothing written to any slot.

## Update 2026-12-21d — reset-cause read from Kaeru fastboot (`oem mem`)

Goal: before committing to a (heavy) PMIC bring-up, read the hardware reset-cause
registers directly from Kaeru fastboot to confirm/deny the watchdog theory.

### `oem mem` works on MMIO, HANGS on DRAM (new capability + limit)

- `fastboot oem mem read <addr> <len>` returns a hexdump for **memory-mapped
  registers** (fast, reliable). The earlier belief that `oem mem` is unusable was
  wrong — it was the **DRAM** target that hung, not the command.
- Any **DRAM** read (`0x40000000`, and `0x44400000` the ram_console base) **hangs**
  (client RC=124). Kaeru's `oem mem` does not map DRAM / it is behind the secure
  window. The hang does **not** poison the link — an MMIO read works again right
  after (no re-enumerate needed).

### TOPRGU WDT block @ `0x10007000` (read live, in fastboot)

| off | reg | value | meaning |
| --- | --- | --- | --- |
| 0x00 | MODE | `0x5d` | WDT **enabled** (EN+EXRST+IRQ+AUTO_START+DUAL) |
| 0x04 | LENGTH | `0xf000` | timeout `0xf000>>11` = **30 s** (fastboot) |
| 0x0c | **STATUS** | **`0x00000000`** | **no reset latched** |
| 0x20 | NONRST_REG | `0x0` | kernel backs up WDT_STATUS here on restart — empty |
| 0x24 | NONRST_REG2 | `0x0` | boot-reason bits — empty |
| 0x30 | REQ_MODE | `0x00380003` | thermal/SPM reset-request bits set (see below) |

So: live `WDT_STATUS = 0`, timeouts are 10 s (preloader) / 30 s (fastboot) — never
2 s. **TOPRGU watchdog is confirmed ruled out** as the 2 s reset, now from the live
silicon, not just RE. (`WDT_STATUS` is consumed by the preloader each boot into the
ram_console `off_lpl.wdt_status`, so the live 0 is expected either way.)

### Why the positive cause can't be read from fastboot

The real reset reason is recorded in the **MTK ram_console in DRAM @ `0x44400000`**
(`CONFIG_MTK_RAM_CONSOLE_DRAM_ADDR`; the DTS reserves `ram_console@44400000`;
`CONFIG_MTK_RAM_CONSOLE_ADDR=0xF912D000` is only the ioremap vaddr). Two fields
would settle it — `off_lpl.wdt_status` (preloader-captured HW reset status) and
`off_linux.exp_type` (`0xaeedead1`=HW-WDT-timeout, `…2`=kernel-panic/KE,
`…3`=nested panic). **Both are in DRAM, which `oem mem` cannot read.** pstore is
also DRAM (`0x44410000`). No fastboot route to either on the current chain.

### Code review of `drivers/watchdog/mtk_wdt.c` (what the kernel does to the RGU)

- `mtk_wdt_probe()` calls **`mtk_wdt_stop()`** → the kernel **disables** the
  preloader/LK-armed TOPRGU WDT early in boot. After probe there is no TOPRGU WDT
  reset until userspace starts `/dev/watchdog`. Reinforces "not TOPRGU".
- The probe then **enables the SCP + thermal_controller reset request in
  "reset directly" mode** (`WDT_REQ_MODE |= (1<<18)|(1<<0)`, IRQ bits cleared) —
  i.e. a **thermal trip resets the SoC immediately in hardware**. The
  `REQ_MODE = 0x00380003` we read live is this probe's write, which **proves the
  kernel's `mtk_wdt` ran** before the 2 s reset (consistent with reaching
  ring-marker 10 = userspace `on boot`).
- `mtk_reset_handler` (restart notifier, prio 128) does every kernel-initiated
  reboot via `while(1){ WDT_SWRST }`, first copying `WDT_STATUS`→`NONRST_REG`.

### Revised candidate ranking for the ~2 s reset

Reaching ring-marker 10 means the kernel booted **into userspace init** before
resetting, so an early driver-probe panic is unlikely. Remaining, in order:

1. **Thermal direct-reset** (newly surfaced): the kernel's `mtk_wdt` probe arms the
   HW thermal-reset path; an uncalibrated/bogus MTK thermal-controller/auxadc read
   in the real-chain environment would reset the SoC in ~hardware-time. Config:
   `CONFIG_MTK_AUXADC=y`, `CONFIG_THERMAL=y`, `donut_thermal_zones.dtsi`. **Cheaper
   to test than PMIC** — build a variant that does **not** enable the thermal
   reset-direct bits (or disables the MTK thermal controller) and see if the 2 s
   reset stops.
2. **Kernel panic / MTK aee KE** → `mtk_reset_handler` fast-reboot. Would set
   `exp_type=0xaeedead2` in the (unreadable) ram_console.
3. **PMIC (MT6392)** — not driven by our kernel. NB the mainline `mtk-pmic-wrap.c`
   supports only mt8135/mt8173 (no mt8167) and `mt6397-core`/`-regulator` are for
   MT6397; real MT6392 support is the **vendor** `CONFIG_MTK_PMIC` subsystem
   (`drivers/misc/mediatek/power`, `.../mt8167/.../upmu_sw.h`) — a heavy, entangled
   bring-up, **not** a config flip. Enabling it is the most expensive test.

### Recommendation

Test **thermal direct-reset first** (smallest kernel change) before the PMIC
subsystem. Definitive alternative: add a Kaeru `oem` command that dumps the
ram_console reboot-reason (needs an `expdb`/Kaeru reflash — per-write go-ahead),
which would read `exp_type` and end the guessing in one boot.

Device still in rainbow fastboot, active slot b, misc empty (see above).

## Update 2026-12-21e — thermal-variant kernel built + flashed to boot_b

Testing candidate #1 from Update 2026-12-21d (thermal direct-reset). Built a
one-change variant of the kernel and flashed it to `boot_b` for a real cold boot.

- **Change** (`drivers/watchdog/mtk_wdt.c`, probe tail): the stock code arms the
  scpsys + thermal_controller RGU requests in **reset-directly** mode
  (`WDT_REQ_MODE |= (1<<18)|(1<<0)`). The variant instead **clears** those
  `WDT_REQ_MODE` bits and **sets** the matching `WDT_REQ_IRQ_EN` bits, so a
  thermal trip raises `mtk_wdt_isr` (a `WARN`, no reset) instead of resetting the
  SoC in hardware. Nothing else changed — same ramdisk (toybox + the 3 freshly
  built MT7668/BT modules), so the only delta from test14 is this.
- **Build**: kernel repo `~/git/echo-plus-2-lineageos-kernel`, `build.sh --out
  out-thermal` two-pass (pass 1 → `Image.gz` + modules; `mkboot.py
  --ramdisk-cpio` with those modules; pass 2 `--test-ramdisk <cpio>`). Clean
  (`Built 4.4.22+`). Packed with `mkboot.py --stock-boot boot_a-live.bin
  --image-gz … --toybox … --modules …` → `local/kbuild/boot-thermal.img`
  (sha `703699c9…`, 16287744 B, 5 lidar DTBs).
- **Flash**: `fastboot flash boot_b boot-thermal.img` → **`Writing 'boot_b'
  OKAY`** (0.9 s). So `fastboot flash` is **currently open** (gatefix `4e96cd6f`
  live in expdb). misc still EMPTY, so a cold boot attempts to boot slot b.

### Expected discriminator (pending hardware cold boot)

- If the ~2 s reset **stops** (ring reaches all 12 white / stays up / or hangs at
  ~10 with no reset) → the **thermal direct-reset path was the cause**.
- If it still shows **~10 white → ~2 s → reboot → fastboot** → thermal is **not**
  the cause; move to candidate #2/#3 (kernel panic/aee, or PMIC).

### RESULT (hardware cold boot, 2026-12-21e): still resets at ~2 s

The thermal variant **still shows ~10 white → ~2 s → reboot → fastboot**. So the
**thermal direct-reset path is NOT the cause** (candidate #1 eliminated,
empirically).

Config facts that also weaken the *kernel-panic* candidate (#2):

- `CONFIG_MTK_AEE_FEATURE`/`AED`/`IPANIC` are **all off** — no MTK exception
  engine doing a fast secure reboot.
- `CONFIG_PANIC_ON_OOPS=y` with **`CONFIG_PANIC_TIMEOUT=5`** — a kernel panic
  reboots **5 s** after the panic, not ~2 s. The observed ~2 s timing does not
  match a standard panic→reboot.

So both software paths we can cheaply reason about (thermal, panic) are weak.
The evidence now points to a **fixed ~2 s hardware / secure-world reset**.

### New leading hypothesis: the Koboreru fake-TEE (tee1)

The only boots that ever reached adb were via the **BootROM bridge, pre-unlock**,
i.e. with the **original/real tee1** (and the DA path). Every boot on the
**post-unlock real chain** (tee1 = **Koboreru**, a minimal exploit payload, not a
real secure OS) 2 s-resets. Koboreru is the standout environmental difference. A
real MTK TEE services the secure monitor / SMC calls (and possibly a secure
watchdog) that the kernel makes a few seconds into boot; Koboreru may not, so an
unhandled SMC / secure fault ~2 s in could reset the SoC. This fits "worked
pre-unlock, fails post-unlock" better than thermal/panic/PMIC.

### Revised candidate ranking

1. **Koboreru fake-TEE / secure-world** (new #1) — biggest environmental delta
   vs the known-good bridge boots. Hard to test without TEE work (and Koboreru is
   required for the unlock).
2. **PMIC (MT6392)** — now lower confidence: the kernel's PMIC WDT refs are the
   **charger** watchdog (`RG_CHRWDT_*`), and lidar is mains-powered. Heavy vendor
   bring-up.
3. Kernel panic — weak (aee off, panic_timeout=5 ≠ 2 s).
4. TOPRGU WDT, thermal — eliminated.

Cheap next discriminators (fast build pipeline + open `fastboot flash` now
proven): (a) **minimal/idle userspace** (no modules/toybox → no radiostart/zbstart)
to confirm the reset is independent of our userspace; (b) **slow the boot**
(`boot_delay=`/`initcall_debug`) to see if the reset moves to an earlier marker
(= fixed hardware timer) or stays ~2 s after marker 10 (= code/event-triggered).

### Update 2026-12-22a — secure-call probe (maxcpus=1 cpuidle.off=1), flashed

Testing the #1 hypothesis (Koboreru fake-TEE can't service a secure/SMC call the
kernel makes ~2 s in). The kernel's earliest secure-world traffic is **PSCI
CPU_ON** for SMP secondary bring-up and **MTK cpuidle → SPM** secure calls when a
CPU first goes idle (~when userspace/idle starts, i.e. around marker 10 — matches
the observed timing). If removing those stops the 2 s reset, the cause is the
secure path, not the kernel.

No rebuild needed: `CONFIG_SMP=y`, `CONFIG_CPU_IDLE=y` + `CONFIG_CPU_IDLE_GOV_MTK=y`
are already built in, and `maxcpus=1 cpuidle.off=1` disable them **at runtime via
cmdline**. `CONFIG_CMDLINE_EXTEND=y` is set, and the Android boot header carries a
cmdline LK passes to the kernel. So the probe image is just `boot-thermal.img`
with those two args appended to the header cmdline field ([64:576]), **every other
byte identical** (`local/kbuild/boot-probe-smcoff.img`, 16287744 B). The thermal
edit it still carries is a proven no-op for this reset, so it does not confound.

- Header cmdline now: `bootopt=64S3,32N2,64N2 buildvariant=user veritykeyid=id:… maxcpus=1 cpuidle.off=1`
- `fastboot flash boot_b` → OKAY (write 0.882 s). Active slot = b. Device was in
  fastboot (serial confirmed).

**Expected reads on cold boot:**
- Reaches rainbow / marker 12 / adb (SURVIVES) → secure CPU-on/idle call was the
  trigger → Koboreru/secure-world confirmed, and we likely regain adb (degraded:
  1 CPU, no idle) for live debugging. Big.
- Resets at ~10 as before (DIES) → neither SMP CPU_ON nor cpuidle SPM is it.
  Caveat: `maxcpus=1` only blocks bring-up **at boot**; MTK hotplug could still
  online a CPU later — if so a die here doesn't fully clear PSCI. Next probe then:
  slow-boot (`boot_delay`, needs `CONFIG_BOOT_PRINTK_DELAY=y` — not currently set,
  so a rebuild) to split fixed-timer vs code/event.

RESULT (2026-12-22): **DIED — same 10-white / 2-3 s / reset.** So `maxcpus=1
cpuidle.off=1` did not help → **SMP secondary CPU_ON (PSCI) and MTK cpuidle→SPM
secure calls are eliminated** as the trigger. (Caveat per above: `maxcpus=1` only
blocks boot-time bring-up; but `cpuidle.off=1` fully disables idle SPM calls, so
the idle path is cleanly out.) Also note: a 1-CPU (slower) boot still reached
marker 10 before dying, weakly suggesting the death point is tied to a boot
*event* around marker 10 rather than a fixed wall-clock timer.

Device behaviour clarified by user: with `misc` empty, Kaeru attempts the boot_b
kernel every cold boot (the 10-white / 2-3 s), the boot fails, and Kaeru's
fail-fallback drops to rainbow fastboot (the fast ring-climb → rainbow on the
retry). So unplug-replug currently = brief kernel attempt → fastboot. Expected
given empty misc; not a separate fault.


### Update 2026-12-22b — MTEE secure-client probe (initcall_blacklist), flashed

The maxcpus/cpuidle result eliminated the two *generic* secure paths, so the next
suspect is the **MTK in-house TEE client** (`CONFIG_MTK_IN_HOUSE_TEE_SUPPORT=y`,
`CONFIG_TRUSTY` not set → the direct-`smc #0` MTEE path, x0=`0x72000008`). All six
`smc` sites in `drivers/misc/mediatek/mtee/tz_system.c` funnel through
`tz_service_call`. The boot-time TEE SMCs come from these initcalls, and the two
`late_initcall`s match the marker-9→10 death point exactly:

- `tz_ndbg_init` (late_initcall) → spawns `entropy_thread` → loops on
  `KREE_CreateSession(TZ_TA_NDBG_UUID / TZ_TA_MEM_UUID)` = TEE SMC.
- `tz_client_cma_alloc_init` (late_initcall) → `KREE_TeeTriggerChunkmemAllocation()`
  = synchronous TEE SMC.
- `tz_client_init` (arch_initcall) → registers the tz driver (earlier; less likely).
- `tzmem_blkdev_init` (device_initcall).

These call into a secure OS that **Koboreru is not** (Koboreru is the minimal
unlock payload in tee1, not an MTEE/Trusty secure OS), so the SMC should fault →
candidate for the ~2 s reset. Hypothesis: a real TEE answered these on the
pre-unlock bridge boots; Koboreru does not.

Test needs **no rebuild**: `CONFIG_KALLSYMS=y`, so the kernel honours
`initcall_blacklist=<fn,fn,...>` on the cmdline to skip those initcalls by name.
Probe image = `boot-thermal.img` (clean original cmdline, maxcpus dropped) with
`initcall_blacklist=tz_ndbg_init,tz_client_cma_alloc_init,tz_client_init,tzmem_blkdev_init`
appended to the header cmdline field, every other byte identical
(`local/kbuild/boot-probe-teeoff.img`, sha 70db4d12…). `fastboot flash boot_b` →
OKAY (write 0.853 s), active slot b.

**Expected reads on cold boot:**
- Survives past 2-3 s (ring climbs past 10 toward 12, stays up / reaches adb) →
  the MTEE boot SMCs were the trigger → Koboreru/secure-world confirmed; narrow to
  the single initcall next, and we likely regain adb for live debugging.
- Resets at ~10 as before → the MTEE client is not it (or m4u/gcpu
  `mtk_pseudo_init`/`gcpu_init`, which also call KREE but earlier, is — test those
  next), OR it is a fixed hardware timer independent of these initcalls.

RESULT (2026-12-22): **DIED — same 10-white / 2-3 s / reset.**
 So the MTEE
client initcalls are **not** the trigger. Crucial reinterpretation this unlocked:

### Marker semantics corrected — the reset is in USERSPACE

The light-ring markers 3/6/9/10/12 are lit by the **test ramdisk `init.rc`** at
stages `early-init` / `init` / `fs` / `boot` (on-boot), and 12 just before adbd
(kernel-test README lines 44-46). So **reaching marker 10 means the kernel has
fully booted and userspace init reached "on boot"** — *every* kernel initcall
(arch/subsys/device/late, including all the MTEE/TEE SMC calls and atf_logger)
already ran successfully. That is why blacklisting the TEE initcalls changed
nothing: they are not where it dies. **The reset happens in userspace, ~2-3 s into
the "on boot" service startup** (radiostart → module load, zbstart, toward adbd).

### Reset-cause registers read live in fastboot (just after a 2-3 s reset)

Via `oem mem read` (MMIO works): TOPRGU `STATUS 0x1000700c = 0x00000000` (no WDT
reset latched), `NONRST/NONRST2 = 0`. `MODE=0x5d`, `LENGTH`→30 s, `REQ_MODE=0x00380003`
are Kaeru's *current fastboot* config, not the kernel's. `oem flags` = usr_flags
0x0; `oem print-bcb` = slot B prio=15 **tries=0 success=1** (so the fastboot
landing is NOT A/B retry exhaustion). **STATUS=0 means the reset was not a
TOPRGU-sourced event** (TOPRGU latches STATUS on HW-timeout / SW-WDT / thermal /
SPM / security). Consistent with a **PMIC (MT6392) watchdog** (a PMIC reset is a
full power-cut, doesn't touch TOPRGU STATUS) armed by the **2019 preloader** — the
one untested environmental delta: the working pre-unlock boots went through the
BootROM **DA, which disabled the WDT**, and bypassed the preloader entirely, so
the custom kernel has never faced the 2019 preloader's watchdog setup until now.

### Revised candidate ranking

1. **Fixed hardware timer / non-TOPRGU watchdog (PMIC MT6392), preloader-armed** —
   fits STATUS=0, the DA-disabled-WDT clue, and 2019-preloader-is-new-territory.
2. **Userspace "on boot" action** (module load / radio / zigbee service) that
   faults only under Koboreru — fits the userspace timing.
3. Koboreru secure-world fault from a *non-initcall* path.
- Eliminated: TOPRGU WDT, thermal, SMP CPU_ON, cpuidle SPM, all MTEE boot initcalls.

### Update 2026-12-22c — slow-boot (boot_delay) probe, flashed

Splits #1 vs #2. Built a pristine kernel (thermal edit reverted) with
`CONFIG_BOOT_PRINTK_DELAY=y` added (`out-bootdelay/`, Image.gz sha fbf02733…,
reused `test-thermal.cpio` — vermagic unchanged so baked modules still match),
packed via mkboot and cmdline-patched `boot_delay=50`
(`local/kbuild/boot-bootdelay.img`, sha 456084c0…). `fastboot flash boot_b` → OKAY.
`boot_delay=50` busy-waits 50 ms after every printk, stretching the kernel phase
to >10 s.

**Expected reads on cold boot:**
- Resets **early, before the ring reaches 3** (during the slow kernel phase, well
  before userspace) → **fixed ~2-3 s timer from boot start = a watchdog (PMIC)**.
  Next: raw-PWRAP MT6392 WDT disable early in the kernel.
- Ring still climbs to ~10 (slowly) then resets → **not a fixed-from-boot timer**;
  it is triggered by the userspace "on boot" work. Next: minimal-userspace build
  (reach "on boot", start no services) to confirm, then bisect the service.

RESULT (2026-12-22): **NO CHANGE — "went to 10 white almost immediately, 2-3 s,
reboot", whole 2-boot cycle under 20 s, identical to every prior boot.** The
`boot_delay=50` had NO visible effect on boot timing.

### Two possible reasons — and a caveat that reopens the cmdline probes

`boot_delay` showing no effect means one of:
1. **`boot_delay` was gated out by loglevel.** `boot_delay_msec()` returns early for
   any message with `level >= console_loglevel && !ignore_loglevel`. If this kernel's
   console is quiet, boot_delay delays *nothing*. Fix: add `ignore_loglevel`.
2. **The boot-image HEADER cmdline is not reaching the kernel at all.** Kaeru (LK)
   may not pass the Android boot-header cmdline field; the kernel may take its args
   from the DTB `/chosen/bootargs` and/or `CONFIG_CMDLINE` (CMDLINE_EXTEND=y) only.

**If (2) is true, the `maxcpus=1 cpuidle.off=1` and `initcall_blacklist` probes were
no-ops, so SMP/cpuidle/MTEE are NOT actually eliminated.** (The thermal probe was a
*code* change, so it still stands as eliminated.) Must verify the cmdline channel
before trusting any cmdline-based result.

### Update 2026-12-22d — cmdline-channel + boot_delay retest (ignore_loglevel)

Re-patched the SAME out-bootdelay kernel's header cmdline to
`ignore_loglevel boot_delay=50` (`local/kbuild/boot-bootdelay-v2.img`, sha
86ac94d4…) and flashed boot_b. `ignore_loglevel` forces boot_delay to delay on
every message, so this tests the cmdline channel and boot_delay together.

**Expected reads on cold boot:**
- **Boot now visibly SLOWS** (ring stays dark many seconds before it climbs) → the
  header cmdline DOES reach the kernel → prior cmdline probes were valid, AND we get
  the timer-vs-event read: reset while ring still dark = fixed ~2-3 s timer
  (watchdog); slow climb to ~10 then reset = userspace-event.
- **Still no change** (10 almost immediately, 2-3 s, reset) → header cmdline is NOT
  reaching the kernel → maxcpus/cpuidle/MTEE eliminations are void; switch to a
  guaranteed channel (rebuild with args baked into `CONFIG_CMDLINE`, or test via
  code edits), and redo the key probes there.

RESULT (2026-12-22): **Still no change** — "10 almost immediately, 2-3 s, reset",
identical. → The boot-image **HEADER cmdline is NOT reaching the kernel** (branch 2
confirmed). The `maxcpus=1 cpuidle.off=1` and `initcall_blacklist` probes were
**no-ops**, so SMP / cpuidle / MTEE client are **NOT eliminated**. (Thermal, a code
change, still stands eliminated.) Need a guaranteed cmdline channel — see 2026-12-22e,
which found one already live on the device: `oem append-cmdline`.

### Update 2026-12-22e — R0rt1z2 repo survey + live Kaeru/LK read: the model was wrong

Surveyed R0rt1z2's repos (he authored Kaeru + amonet-koboreru, our chain). Chased
`dump_pllk_log`, then read our live Kaeru and its source. Several prior assumptions
turned out wrong.

**`dump_pllk_log` does not apply as-is.** The tool just sends the fastboot command
`oem dump_pllk_log`; our LK answers `FAILED (remote: 'unknown command')`. Kaeru's
real equivalent is **`oem dmesg`** (reads MediaTek *log_store*: PL + LK ring buffers,
incl. the preloader's latched boot/reset reason). It is **not wired for lidar**:
`lidar_defconfig` has `CONFIG_LK_LOG_STORE` unset and no `LOG_STORE_HEADER_PTR_ADDR`
/ `LOG_STORE_DRAM_BASE_ADDR` (only mt8183/mt8696/mt8169 variants define them; the
MT8516 sibling `donut` also has it off — MT8516 may not populate log_store at all).
Enabling it = RE the MT8516 addresses from our PL/LK dumps + rebuild Kaeru + **reflash
expdb** (per-write go-ahead; risky). Lower priority than the targeted read below.

**Live `fastboot oem help` on our device:** `reboot-wmfk, append-cmdline,
reboot-recovery, relock, flags, reload-bcb, print-bcb, partitions, idme, mem, help,
kaeru-version`. → **`oem append-cmdline` is the guaranteed cmdline channel** 2026-12-22d
said we needed — it calls the stock LK `cmdline_append()`, which also runs
automatically in `board_late_init` on every boot, so appended args reach the real
kernel. No reflash required to use it.

**Flashed build = `kaeru v2.0.0-g14af1c2-dirty`** (upstream `14af1c2` + *uncommitted*
changes). The committed local tree `/mnt/nvme1/git2/work/unlock-ref/kaeru @ cbd2180`
does **NOT** match it (that tree lacks append-cmdline/reboot-wmfk/relock/flags and has
an `oem env` that isn't live). **The exact source of the flashed bootloader is not
cleanly reproducible yet** — must locate the real dirty tree before any Kaeru rebuild,
or accept building a fresh known-good LK and re-verifying it reaches fastboot (which
risks the unlock). Artifacts: `/mnt/nvme1/git2/work/lidar-unlock-artifacts/`
(lidar-kaeru-gatefix.bin is the current good one).

**Marker correction (supersedes the "markers are userspace init.rc" note).** On the
post-unlock cold-boot path, light-ring markers **2–9 are Kaeru/LK stages**, from
`board-lidar.c` + `board-mt8516-common.c`:
`2` late_init entry · `3` past `mtk_detect_pmic_just_rst` (PMIC reset flag read **and
cleared** here) · `4` past preloader boot-arg dispatch · `5` past misc boot-command ·
`6` past volume-keys · `7` boot_mode_select done · `8` returned · `9` late_init done
(past `cmdline_append`). **Only 10+ come from the kernel's baked ramdisk.** So "10
almost immediately" = Kaeru's 2–9 flash by, kernel reaches ramdisk marker 10, sits
2–3 s, resets.

**`boot-reason: RTC` → the 2-boot dance is not a fail-fallback.** Kaeru's
`boot_mode_select` lands in fastboot when the **RTC_PDN1 FAST_BOOT bit** (0x2000 @
PMIC reg 0x802C) **or WDT_NONRST_FASTBOOT** (bit 2 @ 0x10007024) is set, and it
*clears* that flag when it consumes it. The live `boot-reason` is **RTC**, so:
- Cold boot A: flags clear → Kaeru boots the kernel → ~2-3 s → **reset that leaves a
  fastboot flag set**.
- Cold boot B: Kaeru sees the flag → clears it → lands in fastboot (rainbow),
  boot-reason RTC.

This matches "unplug-replug enters fastboot" and the observed two-boot cycle exactly.
The reset path itself arms a fastboot flag — classic MTK **preloader abnormal-reset /
KPOC** behaviour, or the kernel's own reboot path. Either way it is **environmental**,
not an A/B retry fallback. Prior reset-cause registers can't be re-read live now:
TOPRGU STATUS already 0, and the PMIC reset flag + fastboot flag are cleared by
`boot_mode_select` before we reach the prompt.

**Kaeru already has the primitives to name the reset source:**
`mtk_detect_pmic_just_rst()` (@0x41E1179C), `pmic_read/write`, `RTC_PDN1`, and the
`WDT_NONRST` reg — it just clears them before fastboot. A tiny Kaeru patch at marker 3
could read+report `WDT_NONRST` + `RTC_PDN1` + the pmic-just-rst return *before*
clearing → the reset source, directly.

### Next experiments (ranked: signal / risk)

1. **No reflash, available now — `oem append-cmdline` + boot from fastboot.** Append
   `boot_delay=50 ignore_loglevel`, then boot the active slot's kernel from this
   fastboot session (`fastboot continue`). Two reads: (a) if `continue` does **not**
   reproduce the 2-3 s reset → the reset is **cold-boot / preloader-specific** (big
   clue); (b) if it does, is the pre-reset window now **slowed** (fixed-from-boot timer
   = watchdog) or **not** (userspace event)? Finally runs the boot_delay timer-vs-event
   test through a channel that actually reaches the kernel. Active slot is `boot_b` =
   our test kernel, so this boots the test kernel, not stock Fire OS.
2. **Reflash (needs go-ahead + exact source) — Kaeru reset-source probe.** Patch Kaeru
   to report `WDT_NONRST` + `RTC_PDN1` + pmic-just-rst at marker 3 before clearing.
   Direct answer to PMIC-vs-other. Blocked on locating the `14af1c2-dirty` source.
3. **Reflash, more RE — port `oem dmesg` to lidar** (RE MT8516 log_store addresses).
   Full PL+LK log. Lowest priority; MT8516 may not populate log_store.

### Update 2026-12-22f — `oem append-cmdline` + `continue` test (confounded) → pivot to CONFIG_CMDLINE cold boot

Queued `boot_delay=50 ignore_loglevel` via the live **`oem append-cmdline`** (accepted:
"APPEND KERNEL CMDLINE" → OKAY) onto the boot_delay kernel already on boot_b, then
`fastboot continue`. Device booted, reset, returned to fastboot (~18 s; no adb).

**Confounded — do not trust for timer-vs-event.** Per the user, `fastboot continue`
triggers a **reboot** (normal), so the long dark stretch in the capture is the reboot,
not a boot_delay-slowed kernel. The post-reboot kernel attempt showed **no 2-3 s
pause** ("white to ~10 fast, then rainbow"), but because `continue` reboots, this is
not a clean repro of the cold-boot failure (likely warm-reboot vs cold-power-on
differs in preloader/PMIC state). `append-cmdline` also does NOT survive a cold boot
(in-RAM, per LK session), so it can't inject into the real failing cold-boot path.

**Clean test now building:** bake `boot_delay=50 ignore_loglevel` into **`CONFIG_CMDLINE`**
(proven to reach the kernel — the kernel's built-in `selinux=permissive` applies and
Kaeru explicitly does NOT add it, see `board_early_init` `FORCE_RETURN(SELINUX_CMDLINE…,0)`),
flash boot_b, **cold boot**. Incremental build in `out-bootdelay` (CMDLINE +=
boot_delay/ignore_loglevel; BOOT_PRINTK_DELAY=y, CMDLINE_EXTEND=y, same test cpio).
Read: ring stays **dark/slow before markers** = cmdline reached kernel; reset **while
still dark** = fixed-from-boot timer (watchdog) · slow climb to ~10 then reset =
userspace event. This also validates CONFIG_CMDLINE as the channel to redo the
maxcpus/cpuidle/MTEE probes that the dead header channel invalidated.

RESULT (2026-12-22, flashed boot-cmdline-bootdelay.img sha 529a728b…, cold boot):
**Pause at 10 white, ~2-3 s — unchanged from without boot_delay** (user confirmed).
boot_delay in CONFIG_CMDLINE did not move the pre-reset window. **The LED ring is too
coarse to resolve this** (confounded by off-time, Kaeru-vs-kernel markers, continue
reboots) — stop LED-timing probes. The one robust signal: reach early userspace
(marker 10) → ~2-3 s → reset, invariant to boot_delay. That is the signature of a
**watchdog armed around the preloader→kernel handoff that the kernel never services**.

### Update 2026-12-22g — watchdog config smoking gun + pivot to visibility

Kernel config (`lineage_donut_defconfig`): **`CONFIG_MEDIATEK_WATCHDOG=y`** (mainline
TOPRGU driver) but **`CONFIG_MTK_WATCHDOG` / `CONFIG_MTK_WATCHDOG_COMMON` NOT set** —
the stock MediaTek watchdog subsystem, with its **kernel-side WDK kicker thread** that
keeps the dog alive from early boot until userspace, is **gone**. The mainline
`mtk_wdt.c` instead relies on `mtk_wdt_stop()` **in its probe** to disable the HW WDT;
`CONFIG_WATCHDOG_HANDLE_BOOT_ENABLED` is **not set**, so the watchdog core will NOT
ping a boot-enabled dog either. So the HW WDT is tamed **only if `mtk_wdt` probes in
time**. If probe is delayed / the DT node or compatible doesn't match / the culprit is
the **PMIC MT6392** watchdog (which the TOPRGU driver doesn't manage), nothing stops it
→ it fires ~timeout after the bootloader's last kick = at early userspace = our 2-3 s
reset. Strong, testable root-cause candidate.

**We are blind — that's the actual blocker.** No serial, no adb on the failing boot,
LED ring too coarse. Two ways out:
1. **UART (best).** MT8516 has a UART; Kaeru already prints to it (`drivers/uart/mtk_uart.c`).
   A USB-UART on the board's UART-TX pad gives the **full kernel log with timestamps** —
   we'd read the exact reset/panic/WDT line. This is the real version of what
   `dump_pllk_log` was a workaround for.
2. **No-hardware decisive test:** build a kernel that force-disables the watchdog(s)
   **unconditionally and early** (TOPRGU via direct MMIO at 0x10007000 clearing
   `WDT_MODE_EN` with `WDT_MODE_KEY`; and/or the MT6392 PMIC WDT). If the 2-3 s reset
   **vanishes** → watchdog confirmed and fixed (progress). If it **persists** →
   not a watchdog (a panic/crash); rule it out and capture the panic instead. Binary
   answer, one cold boot.

### Update 2026-12-22h — ROOT CAUSE found via R0rt1z2's mt8167 TWRP tree (watchdog never serviced)

Examined `R0rt1z2/twrp_device_amazon_echo-mt8167` — a TWRP recovery that **boots on our
exact SoC** (covers crumpet/cupcake/**donut**/sapphire; donut = our sibling Echo Dot 3).
Each device ships a prebuilt kernel. Fingerprinted `donut/prebuilts/Image.gz-dtb`:
`Linux version 4.4.22+ (build@5f867697ce2d) gcc 4.9 ... #1 SMP PREEMPT Fri Mar 6 2026` —
a **custom** 4.4.22 kernel (same base family as ours, not stock Amazon). Its strings
contain **`WdK`** (MediaTek WatchDog **Kicker**), **`aee_rr_*`** (AEE ram_console),
`mtk-wdt`, `mtk_wdt.nowayout/timeout`, `RT Watchdog Timeout`, `WATCHDOG` → the **full
MTK watchdog subsystem (CONFIG_MTK_WATCHDOG) + AEE are ENABLED**.

**Our kernel:** `CONFIG_MTK_WATCHDOG` / `CONFIG_MTK_WATCHDOG_COMMON` **not set**, all AEE
off, only `CONFIG_MEDIATEK_WATCHDOG=y` (mainline TOPRGU driver). The mainline driver
tames the HW WDT only via `mtk_wdt_stop()` **in probe**, and it matches DT
`compatible = "mediatek,mt6589-wdt"` / `mt8173-wdt` — **our in-kernel device trees have
NO MediaTek watchdog node** (only `mt8167-pinfunc.h` pin defs). So the mainline driver
**almost certainly never probes**, `mtk_wdt_stop()` never runs, and `HANDLE_BOOT_ENABLED`
is unset → **nothing in our kernel ever touches the preloader-armed watchdog.** It fires
~2-3 s after the bootloader's last kick = at early userspace. **This is the root cause,
and it is in our kernel.** (It also explains why the pre-unlock BootROM bridge boots
worked: the DA disabled the WDT, so our kernel never had to.)

The working donut kernel proves a 4.4.22 kernel on this SoC boots fine **when the dog is
serviced**. Fix is in OUR kernel; keep our kernel (it has the lidar peripherals). Options:
- **Minimal/robust (recommended first):** add an `early_initcall` that unconditionally
  disables the TOPRGU WDT via direct MMIO (base 0x10007000: `WDT_MODE = (read & ~EN) |
  0x22000000` key; also clear IRQ/EXT-reset) — the same thing `mtk_wdt_stop()` does, but
  with no DT/probe dependency. One build, one cold boot: reset gone = fixed.
- If a second (PMIC MT6392) dog remains, disable that next; or enable CONFIG_MTK_WATCHDOG
  to get the kicker like the working kernel.
- The mt8167-echo tree is also the template for building a **lidar TWRP** once boot is fixed.

### Update 2026-12-22i — TOPRGU disable ruled out; "Full MTK watchdog" unbuildable; PMIC WDT is the suspect

**TOPRGU WDT disable FLASHED + cold-booted → STILL RESETS at marker 10 ~2-3 s.** Added an
`early_initcall` to `mtk_wdt.c` that clears `WDT_MODE_EN` at 0x10007000 (exactly what
`mtk_wdt_stop()` does), built, flashed boot_b (sha acecdc67), cold boot. Host dmesg of the
cycle (user-captured): `0e8d:2000 MT65xx Preloader` (boot1) → [10 white, 2-3 s] → reset →
`0e8d:2000 Preloader` (boot2) → `0bb4:0c01 Android` (Kaeru fastboot). Full SoC reset each
time (preloader re-runs). **early_initcall runs long before userspace/marker 10, so TOPRGU
was definitely disabled — this is a REAL elimination (code change). The reset is NOT
TOPRGU.** (early_initcall reverted afterward.)

**"Full MTK watchdog 1:1" is NOT buildable in our tree.** The in-house MTK watchdog source
was stripped from lineage_donut: `drivers/watchdog/mediatek/wdt/` has only `Kconfig` (no
`.c`, no `Makefile`), there is **no `wdk/`** dir, AEE is `dummy.c` only — 0 source files.
`CONFIG_MTK_WATCHDOG=y` would not build. This is why lineage uses mainline
`CONFIG_MEDIATEK_WATCHDOG`. Matching donut 1:1 requires porting the whole in-house
watchdog+WDK+AEE subsystem from the donut/stock kernel source.

**New prime suspect: the MT6392 PMIC watchdog.** The decisive clue: pre-unlock BootROM
bridge boots worked *because the DA disabled the watchdog* — and the DA disables ALL
watchdogs, not just TOPRGU. We disabled only TOPRGU and it still reset → the killer is a
watchdog the DA also killed but we didn't. A PMIC (MT6392) watchdog is a full power-cut
reset (fits TOPRGU STATUS=0 and the preloader re-running / full reset each cycle).

**Visibility asset confirmed:** `CONFIG_MTK_RAM_CONSOLE=y` (DRAM 0x44400000, size 0x10000)
+ `CONFIG_PSTORE/_CONSOLE/_PMSG=y`; DTB has `ram_console@44400000` + `pstore@44410000`
reserved-memory. The dying kernel log is captured there and survives a *warm* reset (lost
only on a true power-cut). Could be read via the DA during the post-crash preloader window
to get the exact reset reason — definitive, but fiddly and DRAM may be gone if it's a
power-cut.

Next options: (1) targeted **MT6392 PMIC watchdog disable** early in the kernel (indicated
fix, one build); (2) **read ram_console** last_kmsg via the DA (see the actual reason);
(3) **port the in-house MTK watchdog** from donut kernel source (true 1:1, big).

### Update 2026-12-22j — complete TOPRGU kill (counter + EXRST + REQ sources): BUILT + FLASHED

The first TOPRGU disable was **incomplete** — it cleared only the watchdog counter
(`WDT_MODE_EN`). The TOPRGU block has two more reset paths that `WDT_MODE_EN` does NOT
gate: the **external-reset-to-PMIC** bit (`WDT_MODE_EXRST_EN`, bit 2 → drives the MT6392
`WDTRST` power-off) and the **reset-request sources** (`WDT_REQ_MODE` 0x30 /
`WDT_REQ_IRQ_EN` 0x34: thermal / SPM / sysrst / debug), which can trigger a reset with the
counter off. So "not TOPRGU" from update 2026-12-22i was not a complete elimination.
(Driver confirms: `mtk_wdt_start()` arms exactly `DUAL_EN|IRQ_EN|EXRST_EN|EN`.)

Rebuilt the `early_initcall` to close **all three doors**: clear EN|EXRST_EN|IRQ_EN|DUAL_EN
in `WDT_MODE`, then write key-only to `WDT_REQ_MODE`/`WDT_REQ_IRQ_EN` (all request enables
off). Logs MODE/STATUS/REQ before+after. Built incremental in `out-bootdelay` (needs
`HOSTCFLAGS="-DOPENSSL_ENGINE_STUBS -fcommon"` for the modern host — extract-cert/dtc).
Image.gz sha **fcb44e66** (clean cmdline, no boot_delay; `__initcall_lidar_wdt_disableearly`
present). Packed `boot-wdtfull.img` sha **bf8bd4b5** (5 DTBs), flashed boot_b OKAY (0.782s).

This is the **decisive watchdog test**: if a cold boot STILL resets at marker 10 with every
TOPRGU reset path closed, the reset is **not a watchdog** (→ panic / SMC fault under
Koboreru), and we pivot to reading the ram_console crash log. RESULT: _pending cold boot._

### Update 2026-12-22k — it's a SOFTWARE reboot-to-bootloader, not a watchdog

Cold boot of the complete-TOPRGU-kill kernel: user reports it got **past marker 10** (vs
stuck/reset AT 10 before), but the host dmesg still shows preloader → preloader → fastboot,
i.e. one reset still happened and it landed in fastboot. (Caveat: the USB signature is
identical to the prior run and "past 10" is not yet pinned to a specific LED count — not
documented as a confirmed TOPRGU win.)

**The reset is almost certainly a software `reboot("bootloader")`, not a HW watchdog.**
Reasons:
- Kaeru lands in fastboot because a *fastboot/boot-reason flag* was armed. A watchdog
  expiry does NOT set that flag — something has to *write* it.
- `mtk_wdt.c` `mtk_wdt_restart_handler()` is exactly that writer: on `reboot("bootloader")`
  it sets `BOOT_REASON_BOOTLOADER` in `WDT_NONRST_REG2` (0x24), calls `mtk_misc_mark_fast()`
  (the fast/fastboot flag), then resets via **`WDT_SWRST`** (0x14, key 0x1209) — a register
  my disable never touched, and a path unaffected by clearing `WDT_MODE`/`WDT_REQ_MODE`.
- So "all watchdog doors closed" never covered this path. Android init issues
  `reboot("bootloader")` on a fatal error (crashing critical service, failed mount, etc.).
  The SAME test ramdisk reaches adb on the pre-unlock bridge boot, so under Kaeru the
  environment (cmdline / androidboot.* / slot / mounts / secure world) makes init bail.

**Live `oem mem` probe (device in fastboot, no power cycle):**
- `oem mem read <addr> <len>` works (direct pointer hexdump, max 0x400/call, ~0.003s).
- MMIO read 0x10007000 OK: live WDT `MODE=0x5d` (Kaeru's own re-armed WDT: EN|EXRST|IRQ|
  AUTO_START|DUAL), `REQ_MODE=0x00380003`, `NONRST_REG2=0` (Kaeru cleared the boot-reason).
- **DRAM read 0x44400000 FAILS**: `usb_read failed: Protocol error`, device briefly drops
  off USB then recovers. Kaeru's MMU does not map the ram_console/pstore DRAM window → the
  live crash log is unreadable via `oem mem`. (Confirms the old "hangs on DRAM" note.)

**Next: discriminating "reboot-trap" kernel build.** Trap the reboot syscall: log cmd+arg
and PARK the calling thread (don't reset), keeping the kernel + the ramdisk's adbd/nc-root
alive so we can `adb` in and read `dmesg` for init's messages before the reboot. Set
`panic=0` so a genuine panic hangs (ring frozen) instead of rebooting — distinguishing
userspace-reboot (boots to adb) vs panic (hangs) vs HW (still resets). RESULT: _pending._

### Update 2026-12-22l — reboot-trap FAILED; secure-world (PSCI cpuidle) reset is a HYPOTHESIS

Cold boot of the reboot-trap kernel (Image.gz da33b418, boot-rebootrap.img 7e047e90,
flashed boot_b): **still went to fastboot.** So the reset is **not a userspace `reboot()`
syscall** (that specific path was trapped+parked and did not fire). This does NOT yet
eliminate every in-kernel restart path (a direct `machine_restart()`/`emergency_restart()`
or a kernel-thread `kernel_restart()` is not the syscall) — and the result is only
meaningful if the flashed image is the one that ran, which is NOT yet proven (no positive
control). `panic=0` not hanging argues against a clean panic, with the same caveat.

**Correction to the earlier root-cause claim:** the stock Amazon DTBs that mkboot appends
(from boot_a-live.bin) DO contain `toprgu@10007000` with `compatible =
"mediatek,mt8167-wdt","mediatek,mt6589-wdt"` — the mainline `mtk_wdt` driver matches
`mt6589-wdt`, so **it DOES probe** (my "never probes" claim rested on the kernel-tree dts,
not the DTB the device runs). But probe (`mtk_wdt_probe`) calls `mtk_wdt_stop()` — it
disables the HW WDT, does not re-arm it — and registers the restart handler. So the TOPRGU
is genuinely off; it is not a re-armed HW WDT.

**New prime suspect: PSCI `CPU_SUSPEND` into Koboreru.** The stock DTB cpus use
`enable-method = "psci"` with `cpu-idle-states`, an `idle-states` node `entry-method =
"arm,psci"` (`arm,psci-suspend-param = 0x10000` / `0x2010000`), `psci` compatible
`arm,psci-0.2`; kernel has `CONFIG_CPU_IDLE=y` + `CONFIG_CPU_IDLE_GOV_MTK=y`. So the first
time a CPU idles (~2-3 s into userspace, when the system first has nothing to do) the kernel
issues a PSCI `CPU_SUSPEND` SMC to the secure monitor — which post-unlock is **Koboreru**
(a minimal unlock payload in tee1, not the real ATF). If Koboreru doesn't implement
`CPU_SUSPEND` for these idle states, the core never resumes → reset. Fits ALL evidence:
not syscall, not panic, lands in fastboot, ~2-3 s in, and it worked pre-unlock (the bridge
ran under the real secure monitor).

There IS a real MTK cpuidle driver (`cpuidle-mt81xx_v2.o` built; `psci_cpu_suspend_enter`,
`psci_suspend_ops`, `cpu_psci_cpu_suspend` all in System.map), so idle really does make a
secure call — the theory stands, but is unproven.

### Update 2026-12-23a — breadcrumb channel found; building an instrumented kernel

Two blockers, per review: (1) no **positive control** — nothing has proven the flashed
image is the one running (reaching ring 10 only shows *some* kernel+ramdisk ran; an older
image on another slot would void every elimination); (2) no visibility into *where* it dies
(oem mem can't read the DRAM crash log).

**Breakthrough:** `WDT_NONRST_REG` at **0x10007020** is a reset-surviving, Kaeru-readable,
kernel-writable MMIO word. Verified live: wrote `0xA5A5A5A5`, `fastboot reboot-bootloader`
(full preloader→Kaeru cycle, ~11 s), read back `0xA5A5A5A5` — **survived.** This is an
exfiltration channel across the crash-reset.

**Instrumented "breadcrumb" build** (no fix yet — pure diagnosis). Pack into 0x10007020:
`[31:24]=0xB1` magic (positive control), `[23:16]`=last stage (overwrite), `[15:8]`=sticky
flag bits (OR), `[7:0]`=idle-entry counter. Stages: 0x01 early_initcall, 0x05 late_initcall,
0x10 cpuidle enter, 0x11 cpuidle exit. Flags: panic, machine_restart, emergency_restart,
reboot-syscall, mtk_wdt_start(arm), cpuidle-enter. HW WDT stays disabled (so a hang stays a
hang, not a WDT reset); `panic=2` so a panic still reaches fastboot for readout; the
reboot-syscall trap no longer parks (just flags + reboots) so we always reach fastboot.
After a cold boot, read 0x10007020 in fastboot: magic present = image ran; last stage = how
far; flags = which path; counter = idles survived. RESULT: after cold boot, 0x10007020 read back **0x00000000** —
the 0xB1 magic is ABSENT. Ambiguous: either (a) the kernel never wrote it (positive-control
fail: wrong image / crash before early_initcall / ioremap issue) or (b) the crash-reset
CLEARS 0x20 (a power-cutting reset, unlike the warm `reboot-bootloader` that preserved it).
WDT_NONRST_REG offset confirmed = 0x20. Pivoting to assess the R0rt1z2 unlock-chain sources
(he authored both Kaeru and Koboreru) for the secure-monitor / PSCI question before more
device builds.

### Update 2026-12-23b — ROOT-CAUSE CANDIDATE from R0rt1z2's own Kaeru source: pstore/ram_console

Going back to R0rt1z2 (he wrote both Kaeru and Koboreru) paid off. His Kaeru board code
carries this comment on the two boards that needed it (board-mt8169-common.c:298, fuller
version; board-sunstone.c:340):

> "A crash leaves the watchdog to reset the board, and the boot after that runs LK's crash
> dumper, which spends the better part of a second pushing everything into expdb and then
> resets us a second time... **The same function also hands the kernel its ramoops region
> on every boot. Without it pstore has no backend, and the kernel locks up the first time
> it writes to the pstore console.** So only drop the branch into the dump and let the rest
> of it run."

i.e. on these Amazon MT8xxx boards, **pstore/ramoops is a known hard-lockup trigger** when
its DRAM backend is not correctly set up. mt8169 NOPs only the crash-dump branch (keeps the
ramoops handoff); sunstone FORCE_RETURNs the whole function.

**lidar's Kaeru has NO handling of that function at all** (grep of board-lidar.c /
board-mt8516-common.c: no kedump/dump/ramoops/crash FORCE_RETURN) — so whatever stock
MT8516 LK does with the ramoops region is untouched, and may not populate it the way our
kernel expects.

**Corroborating:** our live `oem mem read 0x44400000` FAULTED (usb_read Protocol error,
device dropped off USB) — the MTK ram_console / pstore DRAM window is NOT normally
accessible under this chain (likely secure-world protected). Our kernel config has
**`CONFIG_MTK_RAM_CONSOLE=y` (DRAM 0x44400000), `CONFIG_PSTORE_RAM=y`, `CONFIG_PSTORE_CONSOLE=y`,
`CONFIG_PSTORE_PMSG=y`** — all writers into that fault-prone window, hit early in boot (every
printk → ram_console; pstore console mirrors the console). A write into a protected/invalid
region → synchronous abort / secure-world reset → board resets ~2-3 s in and lands in
fastboot. This fits ALL prior negatives: not a petted watchdog, not a reboot syscall, not a
clean panic — a fault on a bad memory write, bypassing every path we trapped.

**PLAN (next build, low-risk, approved boot_b path):** rebuild our kernel with the DRAM-log
writers OFF — `CONFIG_MTK_RAM_CONSOLE=n`, `CONFIG_PSTORE_RAM=n`, `CONFIG_PSTORE_CONSOLE=n`,
`CONFIG_PSTORE_PMSG=n` (keep the complete WDT kill; drop the breadcrumb instrumentation).
Flash boot_b, cold boot. If it boots past the ~2-3 s reset → root cause CONFIRMED, and we
have a booting kernel. (Longer-term, if we want pstore back, the proper fix is on the Kaeru
side — port mt8169's "keep the ramoops handoff" patch to lidar — but that needs a Kaeru
rebuild + expdb reflash, higher risk; not needed just to boot.) RESULT: **still resets to fastboot.** pstore/ram_console ELIMINATED
(kernel 741b9e69, boot-nopstore.img d3d2b30b, MTK_RAM_CONSOLE + PSTORE_RAM/CONSOLE/PMSG all
off, verified absent from vmlinux). Cold boot still hits the ~2-3 s reset → fastboot.

Positive-control check: `fastboot getvar current-slot` = **b**, slot-count 2. So the active
slot is boot_b, which is exactly where every flash this session went — cold boot runs our
image, and reaching ring 10 (our baked ramdisk's stage) corroborates it. BUT current-slot only shows which slot LK *picks*, NOT that our kernel executed — that
remains **UNPROVEN**. The only direct test (the breadcrumb) came back empty, and every
kernel-side change (boot_delay, WDT kill, reboot trap, breadcrumbs, no-pstore) changed
nothing observable — which is also what we'd see if the crash happens *before* kernel entry
(in LK/Kaeru or the hand-off). Positive control must be established before trusting any
kernel-side elimination.

### Update 2026-12-23c — POSITIVE CONTROL: the kernel NEVER RUNS. The crash is pre-kernel.

Decisive test (no build — the no-pstore image still carries the breadcrumb code; no user
needed, `fastboot reboot` cycles the crash itself):
1. read 0x10007020 → `00000000`
2. `oem mem write 0x10007020 0xA5A5A5A5`
3. `fastboot reboot` → device boots boot_b → ~2-3 s → reset → back in fastboot (~11 s)
4. read 0x10007020 → **`A5A5A5A5`** (sentinel intact)

Interpretation (per the advisor's table): the sentinel SURVIVED the crash-reset AND was
never overwritten by the kernel's `early_initcall` (which would have made it `0xB1……`).
Therefore **our kernel does not execute** — the reset happens BEFORE kernel entry, in
Kaeru/LK or the LK→kernel hand-off. This also means the register is NOT wiped by the crash
(so the first breadcrumb's `0x00` = kernel never wrote it, consistent).

**This voids every kernel-side "elimination" in this doc** (WDT kill, reboot-syscall trap,
panic=0, pstore/ram_console) — they were all no-ops because the kernel never got control.
It also explains why NOTHING we changed in the kernel ever moved the symptom, and fits the
note that stock recovery and test14 reset the same way: it's the **chain/hand-off**, not a
kernel config. NB: the post-unlock Kaeru path booting a full kernel has in fact never been
proven — the kernel was only ever verified via the pre-unlock BootROM *bridge* (a different
boot path: DA disables WDT, LK name-swap), never through Kaeru's own kernel hand-off.

Next: determine whether Kaeru can hand off to ANY kernel — minimal arm64 stub Image that
writes a magic to 0x10007020 and spins (`b .`); and/or analyze the LK load address vs
decompressed Image size vs Kaeru @ 0x41E00000 / its stage-2 for an overlap. RESULT: see below.

### Update 2026-12-23d — stub-kernel test: hand-off suspect (with confounders to close)

Offline address check (no build): our kernel loads at `kernel_addr=0x40080000`, decompresses
to `image_size=0x123d000` → ends ~`0x412bd000`, well below Kaeru @ `0x41E00000`. NO overlap.
boot hdr: ramdisk_addr=0x44000000, tags_addr=0x4e000000. So it's not a load/overlap collision.

Marker audit: `device_led_marker(n)` lights exactly n white LEDs; Kaeru's MAX marker for lidar
is **9**, in `device_late_init()` ("board_late_init completed, past cmdline_append") — i.e.
BEFORE the kernel load+jump. So the crash is after marker 9: in LK's boot_linux (load/jump) or
at kernel entry. ("10 white" is 1 past Kaeru's max — either a miscount, the fastboot ring
animation thread, or genuine very-early kernel; unresolved.)

Stub kernel: assembled a minimal 64 KiB arm64 Image (valid header, `b +0x40` to code that at
the very first instruction writes magic 0xB2B2B2B2 to 0x10007020 then WDT_SWRST). Packed with
stock DTBs (boot-stub.img abeb9a06), flashed boot_b, cleared 0x20, `fastboot reboot`, ~10 s
crash cycle back to fastboot, read 0x20 → **`00000000`** (no magic). So the stub did not run
either → consistent with the hand-off being broken BEFORE kernel entry.

**TWO CONFOUNDERS must be closed before trusting this (do NOT yet call the kernel exonerated):**
1. MMU state: the stub's MMIO write assumes MMU-off at kernel entry (arm64 protocol). If
   Kaeru hands off with MMU still on, the write faults and we'd read 0 even though the stub
   got control. → Next stub should SPIN only (no MMIO) and be judged by TIMING (hang/long-WDT
   reset = ran; 2-3 s reset = didn't).
2. Trigger path: `fastboot reboot` may go straight back to fastboot WITHOUT attempting a
   kernel boot, in which case neither breadcrumb nor stub ever gets a chance — making both
   "never ran" results meaningless. The REAL symptom is on a USER COLD BOOT (power cycle),
   which must be used to validate. (The ~10-11 s two-preloader "crash dance" after `fastboot
   reboot` suggests it DID attempt a boot, but this is unconfirmed.)

Eliminated so far (all on the real, booting image): TOPRGU HW watchdog (counter+EXRST+REQ),
userspace reboot() syscall, clean kernel panic, pstore/ram_console DRAM writes. Still open:
a secure-world SMC fault other than PSCI core — prime suspect now the **MTK deep-idle / SPM
secure calls** (cpuidle-mt81xx_v2: mt_dpidle/soidle/mcidle enter → SPM SMC), testable cheaply
with `cpuidle.off=1`; or another driver touching a protected region.


### Update 2026-12-23e — hand-off mechanism; 64-bit flag checked (NOT the bug)

How lidar's Kaeru boots a kernel: it does NOT implement boot_linux. It PATCH_CALL-hooks
functions INSIDE the stock LK (addresses 0x41E0xxxx–0x41E3xxxx in mt8516-lidar.h) and lets
stock LK's own boot_linux load+jump the kernel. Kaeru only hooks get_active_slot,
fastboot_init, get_boot_part, the bootimg cmdline print, and boot_mode_select. Marker 9
(device_late_init) = "board_late_init done" — still BEFORE stock LK loads/jumps the kernel. So
the crash is in stock LK's boot_linux (load/jump) or at kernel entry. (The pre-unlock bridge
booted via a different path — stock LK name-swap + verified branch — which is why our kernel
booted there but not through Kaeru.)

64-bit flag (checked, NOT the bug): board-mt8516-common.c comment "Stock LK always boots a
32-bit kernel"; Kaeru's bootimg_cmdline_hook forces the 64-bit flag (0x41E3B340) ONLY if the
boot image cmdline has bootopt=…64 (cmdline_kernel_bits; marker at offset 0x12 of "bootopt=").
If missing, LK would jump our arm64 kernel as AArch32 → instant crash. BUT our boot image's
cmdline (header offset 64, preserved verbatim by mkboot pack() from stock) IS
"bootopt=64S3,32N2,64N2 …" — identical to stock, +0x12 = "64". So the marker is present and
Kaeru should set 64-bit. Open risk: whether the hook actually fires/reads this exact cmdline on
our boot path (unverified without the stock LK binary).

Next (decisive, confounder-free): COLD-BOOT (power-cycle) the already-flashed arm64 stub with
0x10007020 cleared to 0. If the stub runs in arm64 it writes 0xB2B2B2B2 and SWRSTs INSTANTLY
(ring climbs to 9 then immediate reset, no 2-3 s pause); read-back 0x20 = B2B2B2B2 ⇒ kernel
GETS CONTROL in 64-bit ⇒ the real kernel's early code is the bug. If 0x20 stays 0 and the ring
still pauses 2-3 s ⇒ stub did not run as arm64 ⇒ hand-off fails or 32-bit-mode mismatch.
RESULT: pending cold boot.

### Update 2026-12-23f — COLD BOOT confirms kernel crashes at entry; mode test next

Cold boot (real power cycle, user-watched, confounder-free) of the arm64 stub: ring climbed to
~10 white then reset INSTANTLY (vs the big kernel's 2-3 s pause). Read-back 0x10007020 = 0 (no
magic). Reconciliation: the 2-3 s pause for the full kernel is LK DECOMPRESSING ~18 MB before
the jump; the 64 KB stub decompresses instantly so an immediate crash looks instant. So in BOTH
cases LK decompresses + jumps to the kernel and it crashes at the FIRST instruction — the arm64
code never executes. This is confounder-free (real cold boot; ring confirmed a genuine kernel
attempt, not a straight-to-fastboot).

Leading cause now: CPU-MODE MISMATCH — the kernel is entered in AArch32, so our arm64 first
instruction is garbage → instant crash. Despite bootopt=64 being in the header cmdline, the
64-bit flag may not actually be getting set on our boot path.

Test built: an ARM32 (A32) stub — pure ARM code at offset 0 writing 0xB2B2B2B2 to 0x10007020 +
SWRST (boot-stub32.img, llvm-mc armv7). Flashed boot_b, register cleared. On the next COLD BOOT:
  - 0x20 = B2B2B2B2 ⇒ kernel entered in 32-bit ⇒ 64-bit flag not set ⇒ fix the flag (boot_b/
    mkboot/cmdline side — no Kaeru reflash).
  - 0x20 = 0 ⇒ ARM32 stub didn't run either ⇒ the jump/hand-off itself is broken (not a mode
    issue) ⇒ different root cause.
RESULT: pending cold boot.

### Update 2026-12-23g — ROOT CAUSE: Kaeru never skips the boot-image verify (amzn_image_verify)

ARM32 stub cold boot: 0x10007020 = 0 (no magic) — same as the arm64 stub. So BOTH an arm64 and
an arm32 stub fail to execute → NOT a CPU-mode mismatch (a 32-bit stub would have run if the
kernel were entered 32-bit). The kernel code at 0x40080000 never runs in EITHER mode → LK is
not reaching the jump. The reset timing scaling with image SIZE (2-3 s for 18 MB, instant for
64 KB) fits LK HASHING the boot image for signature verification, failing, and resetting.

Root cause (matches this repo's own documented "donut route", DONUT-ROUTE.md:59, and the RE in
Update …193-199): lidar's Kaeru does NOT bypass the boot-image verify. On a normal/cold boot,
stock LK's boot-image handler (FUN_41e10474) calls amzn_image_verify (0x41e011f0) and branches
on the result via a `cbnz r0` at 0x41e104b8; an unsigned image takes the fail branch → reset.
The BootROM test bridge (lk_bridge_other_slot.S) boots our kernels precisely BECAUSE it patches
that halfword (0xb978 `cbnz r0` → 0xe00f `b 0x41e104da`, the verified-success path) — reaching
markers 3/6/9/10/12 + adb. Kaeru applies no such patch, so every custom kernel fails verify.

This EXPLAINS the entire session: the kernel never ran, so WDT/pstore/reboot/mode changes were
all no-ops; the "pause at 10" = LK hashing then resetting, not the kernel. The post-unlock Kaeru
kernel hand-off was in fact NEVER proven — only the bridge (different path) booted kernels.

FIX (the documented route): make Kaeru apply the bridge's patch — WRITE16(0x41E104B8, 0xE00F) +
icache flush — during board_early_init, so unsigned boot images cold-boot. This is SURGICAL:
only the boot-image handler branch; it does NOT touch boot_mode_select / the fastboot entry
path (what the earlier `vfix` broke, FASTBOOT-FLASH-RE.md). Deploy constraints: (a) F9 — a
from-source Kaeru rebuild is NOT reproducible as the proven rainbow (risk class that bit vfix),
so prefer a surgical binary edit of the PROVEN/gatefix base; (b) rebuild/patch Kaeru + reflash
expdb = SENSITIVE, needs explicit per-write user go-ahead, with the proven 9f2b9148 rollback
staged and cold-boot rainbow re-verified before any test. Current expdb = gatefix (4e96cd6f).

Confidence: HIGH. A/B is clean — bridge (does the 0x41e104b8 skip) boots our kernels; Kaeru (no
skip) does not; amzn_image_verify + branch addresses are RE-confirmed; timing/mode evidence all
fit verify-fail-before-jump. Next decision is the user's: build + deploy the verify-skip Kaeru.

### Update 2026-12-23h — verify-skip Kaeru BUILT (surgical binary patch of the proven gatefix)

Per F9 (from-source rebuild not reproducible as the proven rainbow), built the fix as a 2-byte
binary edit of the CURRENT proven base (gatefix), so rainbow + flashing are preserved exactly.

Mapping: the Kaeru/expdb image has a 512-byte (0x200) MTK header, so runtime 0x41E1xxxx = file
offset + 0x200. The verify branch: file 0x106b4 = 0xfd9cf7f0 (`bl amzn_image_verify`), file
0x106b8 = 0xb978 (`cbnz r0`) = runtime 0x41E104B8. Patched 0x106b8: `78 b9` -> `0f e0` (0xe00f
= `b 0x41e104da`, the verified-success path). Disasm confirms `b #30` -> 0x41e104b8+4+30 =
0x41e104da. Identical patch to lk_bridge_other_slot.S, which boots our kernels.

Artifact: `lidar-unlock-artifacts/lidar-kaeru-gatefix-vskip.bin` (sha 4219fb98), 237112 B, EXACTLY
2 bytes off the deployed gatefix (4e96cd6f). = rainbow + fastboot-flash + unsigned-kernel boot.

DEPLOY (expdb, SENSITIVE — per-write go-ahead; requires user BootROM entry, Action+power):
  .venv/bin/python flash_expdb_kaeru.py --image lidar-kaeru-gatefix-vskip.bin \
      --expect lidar-kaeru-gatefix.bin --region-only            # dry-run first
ROLLBACK (to current known-good):
  .venv/bin/python flash_expdb_kaeru.py --image lidar-kaeru-gatefix.bin \
      --expect lidar-kaeru-gatefix-vskip.bin --region-only
TEST after deploy: (1) cold-boot, confirm rainbow still reached (safety) BEFORE anything else;
(2) flash arm64 stub to boot_b, clear 0x10007020, cold boot, read it — 0xB2B2B2B2 proves the
kernel now gets control (verify skipped + 64-bit flag OK); (3) then flash a real kernel ->
expect markers to 10/12 + adb (full boot). Rollback staged; gatefix remains the fallback.

### Update 2026-12-23i — verify-skip DEPLOYED to expdb (read-back verified)

Flashed lidar-kaeru-gatefix-vskip.bin (4219fb98) to the expdb Kaeru region over BootROM/kamakiri
(flash_expdb_kaeru.py --expect lidar-kaeru-gatefix.bin --region-only). Dry-run first confirmed
live expdb == gatefix and "would change 1/464 sectors". Real flash: 1/464 sectors written +
read-back + full-partition verify SUCCEEDED. Live region backed up to
backups/expdb_region_20261223_181914/. Note: a first real-flash attempt failed in the kamakiri
HANDSHAKE (pre-eMMC, no write) because the device wasn't in a clean BootROM — it had cold-booted
into the verify-crash loop (USB re-enumeration churn). NOT a link problem: the dry-run and the
successful flash both enumerated instantly and ran kamakiri clean. Retry with a clean 0e8d:0003
succeeded. expdb now = verify-skip; rollback = lidar-kaeru-gatefix.bin (4e96cd6f).

Next: (1) cold boot, CONFIRM rainbow still reached (safety — verify-skip must not break the
fastboot path like vfix did); (2) flash arm64 stub to boot_b, clear 0x10007020, cold boot, read
it — 0xB2B2B2B2 proves the kernel now gets control. RESULT: pending cold boot.

### Update 2026-12-23j — *** VERIFY-SKIP CONFIRMED WORKING: the kernel now executes ***

Cold boot with verify-skip expdb: ring **HANGS at 10 white ~60 s, then watchdog-reboots**, in a
loop. dmesg: 0e8d:2000 preloader every ~63 s (2.5 s each), ~60 s hang between. This is a
DECISIVE change from every prior cold boot (instant reset / hash-fail, kernel never ran). The
kernel now GETS CONTROL and runs — it only hangs because boot_b still holds the wrong-mode ARM32
test stub (arm64 CPU executing arm32 bytes = garbage → hang → WDT reboot). **The amzn_image_verify
skip is the fix; our earlier RE and diagnosis were correct.** It also did NOT break the chain
catastrophically (unlock chain still runs to the kernel), though cold-boot rainbow wasn't
reached because boot_b hangs instead of crashing cleanly to fastboot.

State: device reboot-looping on the bad stub, recoverable via BootROM. Recovery lever:
set_bcb.py --command fastboot_please (forces BOOTMODE_FASTBOOT; installer-proven). Ready real
arm64 kernels: eplus2-newunit/local/kbuild/boot-nopstore.img, and lidar-prodkernel-testrd.img.
Plan: BootROM → force fastboot → flash a REAL arm64 kernel to boot_b → clear BCB → cold boot →
expect full boot (markers 10/12 + adb) instead of a hang. Rollback expdb = gatefix (4e96cd6f).

### Update 2026-12-23k — *** END-TO-END SUCCESS: custom kernel boots via Kaeru + verify-skip ***

Recovered the hang-loop to fastboot with set_bcb.py --command fastboot_please (misc was confirmed
empty before = loop was normal boots). Flashed the KNOWN-GOOD test14 kernel (boot-test14.img,
baked test ramdisk) to boot_b via fastboot, then `fastboot continue`:

  adb: <serial>  recovery
  uname: Linux localhost 4.4.22+ #1 SMP PREEMPT Wed Dec 16 19:33:17 CST 2026 armv8l Toybox
  uptime ~28 s, id = uid=2000(shell)

So the custom kernel BOOTS end-to-end through the persistent unlock chain now: preloader ->
Koboreru -> Kaeru (with the amzn_image_verify skip) -> stock LK boot_linux -> OUR unsigned kernel
-> userspace + adb. `armv8l` confirms 64-bit entry. The verify-skip 2-byte expdb patch
(0x41E104B8 cbnz->b) was the fix; nothing in the kernel config ever mattered.

Boot path note: booted via `fastboot continue` (BCB currently = fastboot_please, kept as a
safety net so any kernel hang recovers to fastboot instead of looping). A pure power-on cold
boot to the kernel just needs the BCB cleared to empty (set_bcb --command ""); the earlier loop
already proved normal cold boot reaches boot_linux, so cold-boot-to-kernel is expected to work
identically (verify-skip is applied in board_early_init on every boot). expdb rollback =
gatefix (4e96cd6f). Device state now: test14 running, adb (uid 2000) + nc root shell on tcp 4444.

### Update 2026-12-23l — TRUE POWER-ON COLD BOOT CONFIRMED

Cleared the BCB (set_bcb --command "", misc 'fastboot_please' -> '' read-back verified), then a
plain physical power-on (NO Action button, NO fastboot continue): adb came up at t≈8 s,
uname = Linux 4.4.22+ armv8l Toybox, uptime ~14 s (fresh), uid=2000(shell). So on a normal cold
boot the chain now runs preloader -> Koboreru -> Kaeru (verify-skip) -> stock LK boot_linux ->
OUR unsigned custom kernel -> userspace + adb, unconditionally. The persistent-unlock custom-
kernel boot path is fully proven. Device now cold-boots to boot_b (test14); to reach fastboot
again, re-arm fastboot_please via set_bcb over BootROM. expdb = verify-skip (4219fb98); rollback
= gatefix (4e96cd6f).

### Update 2026-12-23m — TWRP needs a FUNCTION-level verify bypass (recovery uses a different call site)

Retested recovery on the live verify-skip expdb (gatefix-vskip, 4219fb98): flashed
lidar-twrp-prod.img to swdl, `fastboot reboot recovery`. **Still a ~2 s reset**:
preloader (t≈5 s) → gone (reset) → back to rainbow fastboot (t≈11 s), no TWRP adb.
So the single-branch verify-skip (0x41E104B8 cbnz→b, in the normal-boot handler
FUN_41e10474) does NOT cover the recovery hand-off — recovery calls amzn_image_verify
from a different site.

Grounded in the R0rt1z2 sister-device chain (/mnt/nvme1/git2/work/unlock-ref/kaeru,
full upstream tree): the mt8516 family (board/amazon/include/mt8516-{donut,cupcake,
lidar}.h) **never defines IMAGE_VERIFY_FUNC_ADDR** — donut/cupcake boot unsigned
images via FORCE_RETURN(UNLOCK_CHECK_FUNC_ADDR,1) alone (LK gates verify on lock
state). lidar's UNLOCK_CHECK is 0x41E01968 (donut/cupcake 0x41E0196C) and on our
hardware forcing it did NOT skip verify, hence the branch hack. The robust fix is the
pattern board/amazon/board-mt8696-common.c uses: `FORCE_RETURN(IMAGE_VERIFY_FUNC_ADDR,0)`
— neuter the verify FUNCTION so all callers pass.

**RE correction:** the verify function entry is **0x41e00ff0**, not the 0x41e011f0 this
doc recorded earlier — that figure was off by exactly 0x200 (the MTK header size added to
a runtime address). Proof: the verify `bl` at 0x41e104b4 (hw f7f0 fd9c) targets 0x41e00ff0,
whose prologue is `push.w {r4-r8,lr}` (2de9f041) — a real entry; 0x41e011f0 is mid-code
(a560 02e0). FORCE_RETURN(addr,0) = PATCH_MEM(addr, 0x2000, 0x4770) = bytes `00 20 70 47`
(movs r0,#0; bx lr) at file offset 0x11f0 (= 0xff0 + 0x200 header).

Built **lidar-kaeru-gatefix-vskip-recov.bin** (sha a0d23eef, 237112 B) = gatefix +
branch-vskip + function-level FORCE_RETURN(amzn_image_verify@0x41e00ff0,0). Pending deploy
to expdb (region-only, --expect 4219fb98) and a recovery re-test. Rollback = 4219fb98.

### Update 2026-12-23n — recovery hand-off NEVER runs the loaded image (not verify, not bitness)

With the function-level verify bypass live, used the now-working normal boot (root adb) + Kaeru
`oem mem` (MMIO; /dev/mem is STRICT_DEVMEM-blocked) to breadcrumb the recovery path. Flashed a
tiny stub kernel to swdl that writes 0xB2B2B2B2 to WDT scratch 0x10007020 then SWRST, cleared the
scratch via `oem mem write` first, `fastboot reboot recovery`, then read it back in fastboot:

  - arm64 stub via recovery: scratch = 00000000 (did NOT run)
  - arm32 stub via recovery: scratch = 00000000 (did NOT run); user saw it HANG at ~10 white

So NEITHER bitness runs. This RULES OUT the 32/64-bit-flag theory (a 32-bit recovery jump would
have run the arm32 stub). Combined with: cupcake's own known-good TWRP also 2s-resets on lidar
(not our image/kernel), and the function+branch verify bypass doesn't help recovery (not verify) —
the lidar recovery hand-off reaches Kaeru's last pre-jump marker (~10 white) and then **never
transfers control to the loaded swdl image**. The fault is lidar's stock-LK recovery dispatch
branch (the one that diverges from the normal-boot handler FUN_41e10474) — its load/jump, not the
payload. NORMAL boot (boot_b) runs our kernel fine, so the normal hand-off is intact.

### Update 2026-12-23o — sister-chain RE: 23n's conclusion is UNDER-DETERMINED; decisive test identified

Re-read the full R0rt1z2 Kaeru tree (/mnt/nvme1/git2/work/unlock-ref/kaeru) focusing on the
recovery path, per the "make lidar behave like the working sister" directive. Findings:

**1. In Kaeru, recovery == normal boot except the partition name.** `get_boot_part_hook`
(board/amazon/board-mt8516-common.c:501) returns `RECOVERY_PARTITION` ("swdl") instead of the
active slot *only when* `get_bootmode()==BOOTMODE_RECOVERY`; otherwise it calls stock `get_boot_part`.
Everything downstream — the partition read, stock `boot_linux`, amzn_image_verify (now bypassed),
`bootimg_cmdline_hook`/64-bit flag, and the jump — is the **same stock-LK code** that already boots
test14 on a normal boot_b boot. There is **no separate recovery dispatch inside Kaeru**. So a
lidar-native known-good image in swdl, with recovery correctly entered, MUST boot through the same
path that already works.

**2. Recovery entry is delegated to STOCK LK.** `fastboot reboot recovery` → `cmd_reboot_wrapper`
(arg "-recovery") → `cmd_oem_reboot_recovery("")` which (mt8516-common.h:33) calls **stock Amazon LK**
at `FB_CMD_REBOOT_RECOVERY_FUNC_ADDR=0x41E1D601` to persist the recovery request and reboot. On the
next boot, `boot_mode_select` detects it via `read_and_set_bootmode_from_message` (misc "boot-recovery"),
the WDT_NONRST_RECOVERY flag, or RTC. We have NOT verified that stock 0x41E1D601 + detection actually
set BOOTMODE_RECOVERY post-unlock — if it doesn't, get_boot_part returns the **active slot (boot_b)**,
not swdl, and whatever is in boot_b runs instead.

**3. lidar_defconfig does NOT enable CONFIG_RECOVERY_CMDLINE_PATCH.** So `handle_recovery_boot()`
(flip verifiedbootstate green→orange) is not compiled/hooked for lidar — in recovery, adbd/fastbootd
would see a locked state and refuse (no adb). That's a no-adb symptom, not a reset, but it matters
once we DO boot a recovery ramdisk. cupcake/donut don't set it either, yet their TWRP works, so it's
not the blocker — noting it for the adb-in-TWRP step.

**4. "10 white" is Kaeru marker 9, not a kernel stage.** board-lidar.c `device_late_init()` lights
`device_led_marker(9)` as its LAST act before stock LK loads+jumps the image. The ring stays at 9
("~10") through the jump unless the booted image repaints it. So "hang at ~10 white" for a *stub*
means only "Kaeru finished and jumped; nothing repainted after" — consistent with the image
running-and-hanging OR the jump failing. It does NOT prove the jump failed.

**Why 23n's "recovery jump is broken" is under-determined:** (a) cupcake's own TWRP resetting on lidar
is EXPECTED (foreign native kernel for different hardware) — no evidence about the path; (b) the
arm64/arm32 stubs may be garbage to lidar's CPU at entry regardless of path; (c) we never confirmed
recovery mode was entered / swdl selected; (d) the only lidar-native known-good image (test14) was
never placed in swdl and booted via recovery.

**Decisive, non-destructive test (reframes the RE-vs-recovery-as-boot choice):** flash **test14** (the
proven-good lidar kernel+test-ramdisk, boots fully on normal boot_b) to **swdl**, `fastboot reboot
recovery`, watch the ring / adb.
  - Ring climbs past 9 + adb (uid 2000) ⇒ recovery path is INTACT; the real problem is TWRP image
    geometry (our lidar-twrp-prod: ramdisk@0x44000000, tags@0x4e000000) → rebuild TWRP around the
    proven kernel with correct load addrs.
  - ~2 s reset ⇒ recovery path genuinely broken ⇒ RE stock LK's recovery dispatch (0x41E1D601 +
    boot-mode detection) / recovery-as-boot.
Partitions swdl+boot_b are freely writable (no protected-partition go-ahead); `fastboot reboot
recovery` is non-destructive. RESULT: pending user go-ahead + cold/warm boot.

### Update 2026-12-23p — *** ROOT CAUSE FOUND: `fastboot reboot recovery` never enters recovery; Kaeru misc-detection WORKS ***

Ran the test. THREE device experiments, all on test partitions (boot_b/swdl/misc), device stayed on
the live function-verify-bypass expdb (a0d23eef):

**(1) test14 → swdl, `fastboot reboot recovery`:** booted to adb (`G2A0U204945701JC recovery`,
product:lidar). **No 2 s reset.** But boot_b also held test14, so ambiguous. `/proc/cmdline` (via root
rsh) showed `...init=/init skip_initramfs root=/dev/dm-0 dm="system ... android-verity ..."
slot_suffix=_b` — a **NORMAL slot-B boot** signature (skip_initramfs present, no androidboot.mode,
no rdinit).

**(2) ERASE swdl, `fastboot reboot recovery`:** still booted to adb (test14). An EMPTY swdl cannot
boot — so the device did NOT select swdl; it normal-booted the active slot (boot_b). **DEFINITIVE:
`fastboot reboot recovery` does NOT enter recovery mode on lidar.** It falls back to a normal boot of
the active slot. This OVERTURNS 23n ("recovery hand-off never transfers control") — swdl was never
even selected; there was nothing wrong with the load/jump because it never ran.

**(3) Write `boot-recovery` into misc (p8, offset 0) from the root shell, repopulate swdl=test14
(dd boot_b→swdl), PLAIN `adb reboot`:** booted to adb, and `/proc/cmdline` now reads
`...init=/init root=/dev/dm-0 dm="system ..."` — **`skip_initramfs` is GONE** = a RECOVERY-boot
cmdline (stock LK drops skip_initramfs for recovery; lidar is recovery-as-boot). misc read back
**all-zero** afterwards — Kaeru's `set_bootmode_from_message` **consumed** the command. So Kaeru DID
enter BOOTMODE_RECOVERY, `get_boot_part_hook` returned swdl, and swdl booted.

**Conclusion / root cause:** Kaeru's recovery *detection* (`read_and_set_bootmode_from_message`
reading misc "boot-recovery" in `boot_mode_select`, board-mt8516-common.c:413) works perfectly on
lidar, and the swdl→recovery load+jump works (it's the same path as normal boot). The ONLY broken
link is that `fastboot reboot recovery` → `cmd_reboot_wrapper` ("-recovery") → `cmd_oem_reboot_recovery`
→ **stock LK `FB_CMD_REBOOT_RECOVERY_FUNC_ADDR=0x41E1D601` fails to persist the request into misc
where Kaeru reads it** (wrong addr / wrong persistence format / no-op post-unlock). The sister
(cupcake/donut) works because its stock reboot-recovery addr is correct for its LK; lidar's is not.

**FIXES (two independent routes):**
- *Works NOW, no Kaeru rebuild:* put TWRP in swdl, write misc "boot-recovery" (root `dd` to p8, or
  host set_bcb.py over BootROM), plain reboot → recovery → TWRP loads from swdl. misc p8=mmcblk0p8,
  swdl=mmcblk0p12, boot_b=mmcblk0p11; command[32] at misc offset 0; one-shot (Kaeru clears it).
- *Permanent fix (sister-grounded):* patch Kaeru `cmd_reboot_wrapper` so the "-recovery" case calls
  Kaeru's own `write_reboot_recovery()` (lib/bootloader_message.c:71) to write misc "boot-recovery",
  instead of trusting stock LK 0x41E1D601. Closes the loop entirely inside Kaeru. Needs an expdb
  reflash (user go-ahead per write). Could also just correct 0x41E1D601 if the addr is wrong, but the
  misc-write approach is robust and addr-independent.

Next: boot a real TWRP via the works-now route to confirm TWRP itself runs (then decide on the
permanent Kaeru fix).

### Update 2026-12-23q — TWRP userspace BOOTS via misc-recovery (our kernel + TWRP ramdisk); ~11 s reset remains

Built **twrp-t14k.img** (scratchpad/twrprepack/): our PROVEN test14 kernel (MTK-wrapped `KERNEL`,
11.3 MB) + the lidar TWRP ramdisk extracted from lidar-twrp-prod (gzip cpio, has /sbin/recovery,
init.recovery.mt8167.rc, a lidar-specific etc/recovery.fstab referencing swdl/boot_a/b/system_a/b),
repacked with mkbootimg at test14 geometry (kaddr 0x40080000, raddr 0x44000000, tags 0x4e000000, ps
2048, cmdline `bootopt=64S3,32N2,64N2 androidboot.selinux=permissive buildvariant=eng`).

Flashed twrp-t14k → swdl, wrote misc "boot-recovery" (root dd to p8), plain reboot. Host dmesg:
preloader → **18d1:d001 "AEOLR" adb gadget UP for ~11 s** → reset → settles in Kaeru fastboot. So our
kernel brings up TWRP's USB/adb (the ramdisk's `service recovery /sbin/recovery` ran far enough to
configure the USB gadget — dmesg "USB configured" at ~7.8 s), then something reboots it at ~11 s and
it lands in fastboot. ro.secure=0 / ro.debuggable=1 in the ramdisk, so adb needs no auth; the adb
window is only ~3 s though, hard to catch.

**Kernel question answered (NOT the blocker):** the exploit chain ships no kernel; the sister's
twrp-cupcake.img bundles cupcake's NATIVE kernel (raw gzip 1f8b, 5.9 MB, tags 0x48000000).
lidar-twrp-prod bundled an MTK-wrapped ~6.1 MB kernel (≈ lidar stock recovery kernel) that crashed
almost instantly. OUR test14 kernel runs TWRP userspace 11 s — the best of the three. So lidar TWRP
needs OUR kernel, not the sister's; the kernel is ours to rebuild (watchdog / recovery DTB / pstore).

**~11 s reset — leading hypotheses (to confirm via recovery.log / last_kmsg):**
1. MT8167 hardware watchdog (TOPRGU @0x10007000) not petted — test14's ramdisk stays up indefinitely
   (nc root shell), so test14 keeps the WDT happy; TWRP may not. ~11 s is watchdog-timeout-like.
2. TWRP /sbin/recovery exits: Kaeru CONSUMES misc "boot-recovery" in boot_mode_select BEFORE the
   kernel runs, so TWRP sees an EMPTY misc command → tries interactive GUI → no framebuffer (headless
   Echo) → exits → init reboots. (Check how sister cupcake, also screenless, drives TWRP — likely
   adb/sideload-only, or a misc arg that survives.)
3. A kernel feature TWRP needs but the test config lacks.

**WDT-flag recovery route is UNRELIABLE:** writing WDT_NONRST_RECOVERY (bit1 @0x10007024) via
`fastboot oem mem write 0x10007024 0x10000002` then `fastboot reboot` did NOT reliably enter recovery
— the preloader appears to reset 0x10007024 to 0x10000000 on a clean reboot, so the flag is gone
before Kaeru reads it (indistinguishable from Kaeru consuming it). Only the **misc "boot-recovery"**
route reliably enters recovery. Catching the reset cause needs: a kernel with pstore/ramoops +
console-ramoops (so last_kmsg survives the reset) OR a fast adb grab of /tmp/recovery.log inside the
~3 s window.

Device state after session: fastboot, swdl=twrp-t14k, boot_b=test14 (active slot b), misc=empty,
expdb=a0d23eef (function verify bypass). twrp-t14k.img in scratchpad (not yet saved to artifacts).

### Update 2026-12-23r — *** TWRP WORKS ON LIDAR *** (ramdisk was clobbering the kernel's reserved ramoops/ram_console)

Pstore can't help (the preloader wipes DRAM on reset — a clean `adb reboot` loses the console marker,
last_kmsg stays 70 B, pstore empty), but chasing that revealed the real bug via the LOAD ADDRESSES:

**ROOT CAUSE of the ~11 s reset: the TWRP ramdisk overlapped the kernel's reserved memory.** The donut
defconfig reserves ram_console @0x44400000 (0x10000) and pstore ramoops @0x44410000 (0xe0000). Our
twrp-t14k put the ramdisk at raddr **0x44000000**; at 13.8 MB it runs to 0x44d39ca5 — covering ALL of
ram_console + pstore. The bootloader drops the ramdisk blob straight onto those reserved regions, so
ramoops/ram_console init corrupts (or is corrupted by) it → crash/reset at ~11 s, and inconsistent
boots (sometimes USB came up, sometimes it crashed before USB). This ALSO explains the empty pstore.

**FIX (sister-grounded, no kernel rebuild): move the ramdisk below 0x44400000.** The working sister
cupcake TWRP loads its ramdisk at **0x43478000** — deliberately below the reserved region. Rebuilt
**twrp-t14k-sgeo.img** (sha 0f302c16) = test14 kernel (MTK-wrapped, 11.3 MB) + cupcake's TWRP ramdisk,
mkbootimg with `--ramdisk_offset 0x03478000` (raddr 0x43478000, ends 0x441b1ca5 — clear of
ram_console/pstore), tags 0x4e000000, cmdline `bootopt=64S3,32N2,64N2 androidboot.selinux=permissive
buildvariant=eng`. Flashed to swdl, wrote misc "boot-recovery" (root dd to p8), `adb reboot`.

**RESULT: TWRP 3.7.0_9-0 boots and STAYS UP** (adb state `recovery` stable, no reset):
  - `adb shell id` → **uid=0(root)** context u:r:su:s0 — full root TWRP shell.
  - recovery.log: "Starting TWRP 3.7.0_9-0-662f2536", `TW_NO_SCREEN_UI := true`, "No screen, skipping
    brightness detection" — this cupcake TWRP is built headless-aware, perfect for the screenless Echo.
  - Partitions detected + mountable from the lidar fstab: /system_root (stock system, 1167 MB, 893 MB
    used), /data (4717 MB), /cache, /persist, /boot, boot_a/b, system_a/b, expdb, lk_a/b visible under
    /dev/block/by-name. Only /usb-otg unavailable (no OTG device — expected).
  - `/sbin/twrp` openrecoveryscript CLI present — adb-driven install/backup/restore/sideload, exactly
    what a headless recovery needs.

Artifacts (in lidar-unlock-artifacts/): **twrp-t14k-sgeo.img** (the working image), twrp-t14k.img (pre-
fix, overlaps reserved mem), twrp-t14k-sgeo-recovery.log (full boot log).

**How to enter TWRP today** (until the permanent Kaeru fix): from a booted OS with root, write
"boot-recovery" to misc (`dd` to mmcblk0p8 offset 0) or host set_bcb.py over BootROM, then reboot;
Kaeru enters recovery and boots swdl. `fastboot reboot recovery` does NOT work on lidar (see 23p).

**Remaining polish (not blockers):**
1. ~~Permanent recovery entry~~ ✅ **DONE + hardware-verified (23s/23t)**: Kaeru `cmd_reboot_wrapper`
   now calls `write_reboot_recovery()` itself, so `fastboot reboot recovery` → TWRP with no host
   misc-write. expdb = `9719c68a` (rebootfix Kaeru).
2. Exercise TWRP operations (adb sideload / backup / `twrp` CLI install) to confirm end-to-end.
3. Optional: give lidar its own TWRP device tree/props (currently reports product "cupcake"); the
   cupcake ramdisk already carries a lidar-correct fstab, so functionally fine.

Device state after this update: in TWRP (recovery, root adb), swdl=twrp-t14k-sgeo, boot_b=test14

### Update 2026-12-23s — permanent recovery-entry fix BUILT + verified (host-side; expdb flash pending)

Implements polish item #1 above. `fastboot reboot recovery` never entered recovery on lidar
(23p root cause) because the shared `cmd_reboot_wrapper` (board-mt8516-common.c) calls the stock
LK `cmd_oem_reboot_recovery` (`FB_CMD_REBOOT_RECOVERY` @ `0x41E1D601`), which — on lidar — does
not persist a recovery request that Kaeru's `boot_mode_select` reads back. (The sister cupcake/donut
use the *same* Kaeru source; their stock LK's reboot-recovery works, so the fix is device-specific.)

**The fix (sister-faithful, address-independent):** in the `-recovery` branch, write the
`boot-recovery` BCB command to `misc` ourselves via Kaeru's own `write_reboot_recovery(true)`
(lib/bootloader_message.c → `write_bootloader_command("boot-recovery", true)`, the exact BCB that
Kaeru's detection reads — proven in 23p), then do a plain `cmd_reboot`. We do NOT call the broken
stock function (which could clobber misc). One-line source change in
`board/amazon/board-mt8516-common.c`.

**Build + verification (all host-side, zero device writes):**
- Toolchain: `arm-none-eabi-gcc` 16.2.0 + `liblk` (venv w/ pyasn1). `CROSS_COMPILE=arm-none-eabi-`
  (the Makefile default `arm-linux-gnueabihf-` is absent here). Reproduced from kaeru tree
  `cbd2180` (`./build.sh lidar <stock lk_a.bin>` → `utils/patch.py` injects into the stock LK).
- The build is NOT byte-reproducible vs the proven base (`9f2b9148`, built 12-20 w/ a different
  gcc): all 21 494 byte diffs are confined to the compiled-payload region (≥ `0x33e56`); the entire
  **stock-LK region `[0, 0x33c34)` is byte-identical**, incl. the gatefix/vskip/verify patch sites.
- So the 9 proven stock-region deltas (gatefix @ `0x11f0`+`0xe020` = FORCE_RETURN `00207047`,
  vskip branch @ `0x106b8` = `0fe0`, etc. — all < `0x33c34`, 0 in payload) re-apply cleanly by
  offset. New recov image = rebuilt base + those deltas.
- Disasm proof (`kaeru.o`): `cmd_reboot_wrapper` `-recovery` path = `movs r0,#1; bl
  write_reboot_recovery; … bl/bx cmd_reboot (0x41e1d725)`. Payload grew exactly +8 bytes vs the
  unfixed rebuild (the one change); clean link (no undefined ref).

**Artifacts** (`/mnt/nvme1/git2/work/lidar-unlock-artifacts/`):
- `lidar-kaeru-gatefix-vskip-recov-rebootfix.bin` — sha `9719c68a`, 236 792 B. **The image to flash.**
  Stock-LK region byte-identical to live `a0d23eef`; all gatefix/vskip/verify patches present;
  payload = recompiled w/ the reboot-recovery fix.
- `lidar-kaeru-rebootfix-base.bin` — sha `67ef4f99` (base w/ fix, pre verify-patches; for the record).
- kaeru tree `board/amazon/board-mt8516-common.c` left modified (dirty → version string carries
  `-dirty`; cosmetic, shows in `getvar kaeru-version`). Not yet committed.

**Flash plan (NOT yet done — needs device in BootROM + user go-ahead for the expdb write):**
`flash_expdb_kaeru.py --image lidar-kaeru-gatefix-vskip-recov-rebootfix.bin --expect
lidar-kaeru-gatefix-vskip-recov.bin [--region-only] --reboot`. The tool zero-clears a region
covering both the old (237 112) and new (236 792) payload lengths (no stale bytes from the 320-byte
shrink), gates on the live expdb currently holding `a0d23eef`, backs it up, and does per-sector
write + read-back + full verify. **Rollback:** reflash `a0d23eef` the same way (or restore stock
expdb from the Unraid full-dump via BootROM). Test after: cold boot → rainbow fastboot still
works, then `fastboot reboot recovery` → TWRP (no host misc-write needed).

### Update 2026-12-23t — *** PERMANENT RECOVERY-ENTRY FIX FLASHED + HARDWARE-VERIFIED ***

Flashed `lidar-kaeru-gatefix-vskip-recov-rebootfix.bin` (`9719c68a`) to `expdb` over BootROM with
`flash_expdb_kaeru.py --expect lidar-kaeru-gatefix-vskip-recov.bin --region-only --reboot`:
- Safety gate passed (live expdb region held the proven `a0d23eef`); live region backed up to
  `backups/expdb_region_20261223_231442/expdb-region-live.bin` (`c215cfb6`).
- 49/464 region sectors changed (the payload diff), written + per-sector read-back + full-region
  verify all SUCCEEDED. tee1/Koboreru, boot0/preloader and misc left untouched.

**Cold boot of the new chain works:** power-on → normal boot of the active slot (test14 kernel,
boot_b), adb uid 2000, `misc` command field all-zero → confirms the rebuilt Kaeru boots the full
chain cleanly. `getvar kaeru-version` = `2.0.0-gcbd2180-dirty` (our build), `product` = `LIDAR`.

**DECISIVE TEST — `fastboot reboot recovery` now enters recovery:**
1. Wrote `fastboot_please` to misc (test14 root shell), rebooted → rainbow fastboot (`0bb4:0c01`).
2. `fastboot reboot recovery` → "Rebooting into recovery OKAY".
3. Device booted straight into **TWRP 3.7.0_9-0** — adb `recovery`, `uid=0(root)` `context=u:r:su:s0`,
   `/sbin/twrp` + `/sbin/recovery` present. **No host-side misc write was needed** (contrast 23p/23r,
   where this command normal-booted and recovery needed a BootROM `set_bcb.py boot-recovery`).
4. After TWRP came up, misc command field = all-zero again → Kaeru's `set_bootmode_from_message`
   consumed `boot-recovery` one-shot, so the next cold boot is a normal boot. Self-cleaning.

So `fastboot reboot recovery` → TWRP now works on lidar exactly like the sister, with no host
intervention. Recovery entry is a single fastboot command. The 23p root cause is permanently closed.

Device state after this update: in TWRP (recovery, uid 0 root), swdl=twrp-t14k-sgeo, boot_b=test14
(active slot b), misc=empty (consumed), expdb=`9719c68a` (rebootfix Kaeru). Stock `a0d23eef` preserved
as an artifact + its live region backed up; rollback is a BootROM reflash.