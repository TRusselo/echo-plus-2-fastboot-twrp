# Fastboot flashing + TWRP reference — `lidar`

Everything the unlock needs to be *useful*: opening `fastboot flash`, booting
unsigned images, getting TWRP onto `swdl`, and making `fastboot reboot recovery`
work. Distilled "what worked"; full logs in
[`../archive/FASTBOOT-FLASH-RE.md`](../archive/FASTBOOT-FLASH-RE.md) and
[`../archive/RECOVERY-FINDINGS.md`](../archive/RECOVERY-FINDINGS.md).

All four changes below live in the **Kaeru image** (`expdb`). They are applied to
the proven Kaeru binary and deployed with
[`../tools/flash_expdb_kaeru.py`](../tools/flash_expdb_kaeru.py)
(`--region-only`, read-back verified). Rollback is always: reflash the previous
Kaeru the same way.

## 1. Open `fastboot flash` (lock-gate removal)

Rainbow fastboot first refused every write with
`the command you input is restricted on locked hw`. The gate is **not**
`unlock_status`; it is the LK command-restriction predicate **`FUN_41e0de20`**
(one caller: the dispatcher at `0x41e1cea8`). Neuter it so it always returns 0
("never restricted"):

- **File offset `0x0e020`** (vaddr `0x41e0de20`, the prologue): replace
  `push.w {…}` (`2d e9 f3 47`) with **`00 20 70 47`** = `movs r0,#0 ; bx lr`.

After this, `fastboot flash recovery <img>` writes to `swdl` with `OKAY`.

## 2. Boot unsigned images (verify-skip)

A custom (unsigned) kernel reached userspace then reset: stock LK's
`amzn_image_verify` rejected it. Two branch/return patches make verify pass:

- **Normal boot:** file offset `0x106b8` (vaddr `0x41e104b8`), `cbnz` → `b`
  (`0f e0`) — the same branch the BootROM test bridge takes.
- **Recovery boot:** recovery uses a different call site, so also force the
  function-level verify at file offset `0x11f0` (vaddr `0x41e00ff0`) to return 0
  (`00 20 70 47`).

With both, a true power-on cold boot runs preloader → Koboreru → Kaeru → stock
LK → **our unsigned kernel** → userspace + adb.

## 3. TWRP on `swdl`

`swdl` is lidar's recovery partition (LK's "recovery" name maps to it; it is
**not** in the normal boot path, so writing it cannot brick the unit). The
working recovery image is **our kernel + cupcake's TWRP 3.7.0 ramdisk**, repacked
with the ramdisk relocated below the kernel's reserved memory:

```sh
mkbootimg --kernel <our-kernel.bin> --ramdisk <cupcake-twrp-ramdisk> \
  --base 0x40000000 --kernel_offset 0x00080000 \
  --ramdisk_offset 0x03478000 --second_offset 0x00f00000 \
  --tags_offset 0x0e000000 --pagesize 2048 --header_version 0 \
  --cmdline 'bootopt=64S3,32N2,64N2 androidboot.selinux=permissive buildvariant=eng' \
  -o twrp-lidar.img
```

The key is `--ramdisk_offset 0x03478000` → ramdisk loads at `0x43478000`. The
default `0x44000000` put the ~14 MB ramdisk on top of the kernel's reserved
ramoops/ram_console at `0x444xxxxx` and TWRP reset at ~11 s. Moving it below the
reserved region (sister-device style) makes TWRP stable. Flash it with
[`../tools/flash_swdl_twrp.py`](../tools/flash_swdl_twrp.py).

Result: TWRP 3.7.0_9-0, root adb (uid 0), headless-aware, all lidar partitions
mountable, `twrp` CLI works. (It reports `product cupcake` from the borrowed
ramdisk — cosmetic.)

### BROM-free route (once the gate patch is live)

You do **not** need a second BootROM session to get TWRP on. With the lock-gate
removal (§1) already in the running Kaeru, flash it straight over fastboot:

```sh
fastboot flash recovery twrp-lidar.img     # writes swdl, OKAY
fastboot reboot recovery                   # §4 patch → boots TWRP first try
```

Two warnings here are **benign** — Kaeru's fastboot does not implement `fetch` /
`partition-size`, so the host's pre-flash probes no-op; it just writes the raw
image:

- `FAILED (remote: 'unknown command')` on `fetch:super` — ignored.
- `Skip writing AVB footer` (no `partition-size`) — expected; the image is raw.

Confirmed BROM-free end to end by a builder in
[issue #2](https://github.com/TRusselo/echo-plus-2-fastboot-twrp/issues/2) — much
smoother than the BootROM `swdl` route.

## 4. `fastboot reboot recovery` → recovery (permanent fix)

On lidar the stock LK `cmd_oem_reboot_recovery` (`0x41E1D601`) does **not**
persist a recovery request that Kaeru's `boot_mode_select` reads back, so
`fastboot reboot recovery` just normal-booted. (The sibling cupcake/donut use the
same Kaeru source but their stock LK works — it is device-specific.)

Fix (source, one commit): in the shared `cmd_reboot_wrapper`, the `-recovery`
branch now writes the `boot-recovery` BCB to `misc` itself via Kaeru's own
`write_reboot_recovery(true)`, then plain-reboots — instead of the broken stock
call. Kaeru reads the BCB on the next boot and enters recovery, then clears it
(one-shot, self-cleaning). The patch is
[`../tools/kaeru-reboot-recovery.patch`](../tools/kaeru-reboot-recovery.patch)
(against [`kaeru`](https://github.com/R0rt1z2/kaeru) + the lidar board port).

Hardware-verified: `fastboot reboot recovery` → TWRP 3.7.0 in one command, no
host-side `misc` write needed.

## Entering a boot mode by hand

If you need to set the mode without the reboot-recovery command (e.g. before the
fix, or over BootROM), write the `misc` BCB command field directly with
[`../tools/set_bcb.py`](../tools/set_bcb.py):

- `--command fastboot_please` → unlocked fastboot (sticky).
- `--command boot-recovery` → recovery / TWRP (one-shot).

From a running root shell you can do the same with a 15-byte `dd` to the `misc`
by-name block (sector 0, offset 0).

## Host tooling

Getting TWRP on needs only `fastboot`, but **using** it to flash a ROM needs
`adb` (`adb push <zip>` → `twrp install`). A fresh or headless flashing host often
ships `fastboot` without `adb` — grab Google's platform-tools and make sure both
are on `PATH` before you start the ROM install (noted by a builder in
[issue #2](https://github.com/TRusselo/echo-plus-2-fastboot-twrp/issues/2)).
