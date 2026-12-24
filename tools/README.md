# tools/ — flash scripts

Guarded BootROM flashing scripts for the lidar unlock. They are thin wrappers
around [R0rt1z2's kamakiri](https://github.com/R0rt1z2/kamakiri): they load the
download agent, get raw eMMC access, and do **backup → per-sector write →
read-back → full verify**. Nothing here redistributes Amazon firmware — you
supply your own device's dumps.

## Prerequisites

1. **kamakiri** — the scripts import `load_payload`, `device`, `functions` from
   `third_party/kamakiri/modules` (relative to each script), and the BootROM DA
   stages from `brom-payload/stage1`, `brom-payload/stage2`. Put R0rt1z2's
   kamakiri there (e.g. clone it into `tools/third_party/kamakiri`; davidwatters'
   kit pins commit `77122812`). These stages are **not** shipped here.
2. **Python** with `pyusb` + `libusb` (a venv is fine). Run the scripts with that
   interpreter. Needs USB BootROM access (plug the device into BootROM first, or
   run with the right udev/permissions).
3. **Your artifacts**, built from source (see [../docs/UNLOCK.md](../docs/UNLOCK.md)):
   `lidar-kaeru…bin` (expdb), `tee-payload-lidar.img` (tee1), your 2019 preloader
   (`boot0`). The scripts pin expected SHA-256s — set them to your builds.

> Entering BootROM: hold the **Action** button (dot) while applying power,
> release once detection starts. Host should enumerate `0e8d:0003`.

## The scripts

| Script | Does | Touches |
| --- | --- | --- |
| `flash_unlock.py` | Install the whole unlock | `boot0`, `tee1`, `expdb`, `misc` |
| `flash_expdb_kaeru.py` | Reflash just the Kaeru payload | `expdb` only |
| `flash_swdl_twrp.py` | Flash a recovery image (TWRP) | `swdl` only |
| `set_bcb.py` | Set the misc BCB boot mode | `misc` command field only |

All default to safe behaviour (backup + verify). `--dry-run` reads and verifies
geometry without writing. Examples (use your Python + artifact paths):

```sh
# Install the unlock (verifies SHAs, backs up, read-back verified)
python flash_unlock.py --backup --reboot

# Swap in a rebuilt Kaeru, region-only (fast, skips the 10 MB expdb tail),
# gated on the currently-live payload so you can't flash the wrong unit
python flash_expdb_kaeru.py --image lidar-kaeru-NEW.bin \
    --expect lidar-kaeru-OLD.bin --region-only --reboot

# Put TWRP on swdl (cannot brick: swdl is off the normal boot path)
python flash_swdl_twrp.py --image twrp-lidar.img --region --reboot

# Select a boot mode by writing the misc BCB directly (over BootROM)
python set_bcb.py --command fastboot_please   # unlocked fastboot (sticky)
python set_bcb.py --command boot-recovery     # recovery / TWRP (one-shot)
```

## kaeru-reboot-recovery.patch

Our one-commit source change to [kaeru](https://github.com/R0rt1z2/kaeru):
`cmd_reboot_wrapper` writes the `boot-recovery` BCB to `misc` itself so
`fastboot reboot recovery` enters recovery on lidar (the stock LK call doesn't).
Apply it on top of the lidar board port before building the `expdb` payload.
See [../docs/TWRP.md](../docs/TWRP.md) §4.

## Safety

- `boot0`/`tee1`/`expdb` are bootloader-chain partitions — a bad write can stop
  the device booting, but it is **BootROM-recoverable** (reflash the backup or a
  known-good payload). `swdl`/`misc` are safe.
- Keep an independent full-device backup. An "unknown firmware" warning is not
  proof of compatibility. Use stable power and a data-capable USB cable.
