#!/usr/bin/env python3
"""Flash a recovery image (TWRP) to the `swdl` partition over BootROM/kamakiri.

swdl is lidar's recovery home (LK's "recovery" name maps to it). It is NOT in
the normal boot path, so writing it cannot brick the unit; the stock swdl is in
your verified full-device backup and is also backed up to a session file here.

Reuses flash_unlock.py's proven kamakiri loader + write_verified (per-sector
write, read-back, then full-partition verify). Writes nothing until it has
backed up the live swdl.

Usage:
  .venv/bin/python flash_swdl_twrp.py --image /path/to/lidar-twrp.img [--dry-run] [--reboot]
"""

import argparse
import hashlib
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'third_party/kamakiri/modules'))

import load_payload
from device import Device
from functions import parse_gpt, switch_user

# reuse the exact verified-write helpers from the unlock installer
from flash_unlock import (AutoContinue, SECTOR, sha256, read_range,
                          write_verified)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--image", type=Path, required=True, help="recovery image to flash to swdl")
    ap.add_argument("--dry-run", action="store_true", help="backup + verify geometry only, no writes")
    ap.add_argument("--no-backup", action="store_true", help="skip writing the live-swdl backup file (stock swdl is already in your full-device backup)")
    ap.add_argument("--yolo", action="store_true", help="no seatbelts: skip pre-read, backup, per-sector read-back AND the full verify; blast only the image's sectors in. Fastest; use only with good backups.")
    ap.add_argument("--verify-image", action="store_true", help="read back ONLY the image's sectors and compare to the file (no tail read, no writes); reports matching/mismatched sectors")
    ap.add_argument("--region", action="store_true", help="verified write confined to the image's sectors only (reads/verifies just the image region, never the partition tail — avoids the flaky tail stall)")
    ap.add_argument("--reboot", action="store_true", help="reboot after flashing (returns to fastboot; misc unchanged)")
    args = ap.parse_args()

    image = args.image.read_bytes()
    print(f"Recovery image: {args.image} ({len(image)} bytes, sha256 {sha256(image)})")

    # kamakiri payload loader (same stages as the unlock installer)
    load_payload.UserInputThread = AutoContinue
    stage1 = (ROOT / "brom-payload/stage1/stage1.bin").read_bytes()
    stage2 = (ROOT / "brom-payload/stage2/stage2.bin").read_bytes()

    def loader(path):
        n = Path(path).name
        if "stage1" in n:
            return stage1
        if "stage2" in n:
            return stage2
        raise RuntimeError(f"Unknown payload requested: {path}")
    load_payload.load_payload_file = loader

    print("\nWaiting for MediaTek BootROM device (0e8d:0003)...")
    dev = Device().find()
    print("Found BootROM device! Infiltrating with Kamakiri...")
    load_payload.load_payload(dev)
    dev.timeout = 5
    time.sleep(1)

    print("Kamakiri active! Accessing eMMC storage...")
    switch_user(dev)
    gpt = parse_gpt(dev)
    if 'swdl' not in gpt:
        raise RuntimeError("swdl not found in GPT!")
    start, count = gpt['swdl']
    part_bytes = count * SECTOR
    print(f"  swdl: LBA {start}, count {count} sectors ({part_bytes} bytes)")
    if len(image) > part_bytes:
        raise RuntimeError(f"image {len(image)} exceeds swdl {part_bytes}")

    if args.verify_image:
        padded = (len(image) + SECTOR - 1) // SECTOR * SECTOR
        img = image.ljust(padded, b'\x00')
        nsec = padded // SECTOR
        dev.emmc_switch(0)
        print(f"\n--- VERIFY: reading {nsec} image sectors from swdl (tail skipped) ---")
        rb = bytearray()
        for i in range(nsec):
            if i % 256 == 0:
                dev.kick_watchdog()
            rb.extend(dev.emmc_read(start + i))
            if (i + 1) % 4000 == 0 or i == nsec - 1:
                print(f"  read {i+1}/{nsec}")
        mism = [i for i in range(nsec) if rb[i*SECTOR:(i+1)*SECTOR] != img[i*SECTOR:(i+1)*SECTOR]]
        if not mism:
            print(f"\n=== VERIFY OK: all {nsec} image sectors on swdl match the file (sha {sha256(bytes(rb))[:16]}…) ===")
        else:
            print(f"\n=== VERIFY MISMATCH: {len(mism)}/{nsec} sectors differ; first LBAs: "
                  f"{[start+m for m in mism[:10]]} ===")
        dev.close()
        return

    if args.region:
        padded = (len(image) + SECTOR - 1) // SECTOR * SECTOR
        target = image.ljust(padded, b'\x00')
        nsec = padded // SECTOR
        dev.emmc_switch(0)
        print(f"\n--- REGION: reading {nsec} image sectors (tail skipped) ---")
        region = read_range(dev, start, nsec, "swdl region")
        assert len(target) == len(region)
        print("\n--- FLASHING TWRP to swdl (region-confined verified write) ---")
        write_verified(dev, 0, start, region, target, "swdl (TWRP region)")
        print("\n=== SUCCESS: TWRP region written to swdl and read-back verified ===")
        if args.reboot:
            print("Rebooting (misc=boot-recovery -> recovery)...")
            dev.reboot()
        else:
            print("Done. Power-cycle to cold-boot (misc=boot-recovery -> recovery).")
        dev.close()
        return

    if args.yolo:
        padded = (len(image) + SECTOR - 1) // SECTOR * SECTOR
        img = image.ljust(padded, b'\x00')
        nsec = padded // SECTOR
        dev.emmc_switch(0)
        print(f"\n--- YOLO: writing {nsec} sectors to swdl, no pre-read/verify ---")
        for i in range(nsec):
            if i % 256 == 0:
                dev.kick_watchdog()
            dev.emmc_write(start + i, img[i*SECTOR:(i+1)*SECTOR])
            if (i + 1) % 2000 == 0 or i == nsec - 1:
                print(f"  swdl: {i+1}/{nsec} sectors written")
        print("\n=== YOLO DONE: TWRP written to swdl (UNVERIFIED) ===")
        if args.reboot:
            print("Rebooting (misc unchanged -> returns to fastboot)...")
            dev.reboot()
        else:
            print("Done. Power-cycle to fastboot, then `fastboot reboot recovery`.")
        dev.close()
        return

    dev.emmc_switch(0)
    # The live read is always needed: write_verified uses it to find changed
    # sectors and to confirm nothing shifted under us before each write.
    orig = read_range(dev, start, count, "swdl")

    if args.no_backup:
        print(f"Skipping live-swdl backup (--no-backup); live sha256 {sha256(orig)}")
    else:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup_dir = ROOT / "backups" / f"swdl_{ts}"
        backup_dir.mkdir(parents=True, exist_ok=True)
        (backup_dir / "swdl-live.bin").write_bytes(orig)
        print(f"Live swdl backed up to {backup_dir/'swdl-live.bin'} (sha256 {sha256(orig)})")

    # overlay image at offset 0, keep the partition tail (same approach the
    # unlock installer uses for expdb/tee1); pad image up to a sector boundary.
    padded = (len(image) + SECTOR - 1) // SECTOR * SECTOR
    target = image.ljust(padded, b'\x00') + orig[padded:]
    assert len(target) == len(orig)

    if args.dry_run:
        changed = sum(1 for i in range(count)
                      if orig[i*SECTOR:(i+1)*SECTOR] != target[i*SECTOR:(i+1)*SECTOR])
        print(f"[DRY RUN] would change {changed}/{count} sectors. No writes.")
        dev.close()
        return

    print("\n--- FLASHING TWRP TO swdl ---")
    write_verified(dev, 0, start, orig, target, "swdl (TWRP)")
    print("\n=== SUCCESS: TWRP written to swdl and read-back verified ===")

    if args.reboot:
        print("Rebooting (misc unchanged → returns to fastboot)...")
        dev.reboot()
    else:
        print("Done. Power-cycle to fastboot, then `fastboot reboot recovery`.")
    dev.close()


if __name__ == "__main__":
    main()
