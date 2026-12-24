#!/usr/bin/env python3
"""Reflash ONLY the Kaeru payload in `expdb` over BootROM/kamakiri.

Touches expdb and nothing else (tee1/Koboreru, boot0/preloader, misc are left
exactly as they are). Used to deploy a rebuilt Kaeru (e.g. the UNLOCK_CHECK
address fix that makes amzn_image_verify skip for boot/recovery images).

Safety:
  - reads live expdb and refuses unless it currently begins with the known-good
    payload (--expect, default lidar-kaeru.bin) -> confirms the expected unit/state;
  - backs up live expdb to a session file by default;
  - zero-clears the whole region the old payload occupied, so no stale bytes
    survive after a shorter new payload;
  - write_verified: per-sector write + read-back, then full-partition verify.

Reversible: reflash the known-good payload (lidar-kaeru.bin) the same way, or
restore stock expdb from your full-device backup.

Usage:
  .venv/bin/python flash_expdb_kaeru.py --image lidar-kaeru-vfix.bin \
      [--expect lidar-kaeru.bin] [--dry-run] [--no-backup] [--reboot]
"""

import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'third_party/kamakiri/modules'))

import load_payload
from device import Device
from functions import parse_gpt, switch_user

from flash_unlock import (AutoContinue, SECTOR, sha256, read_range,
                          write_verified)


def padded(n: int) -> int:
    return (n + SECTOR - 1) // SECTOR * SECTOR


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--image", type=Path, default=ROOT / "lidar-kaeru-vfix.bin",
                    help="new Kaeru payload to write to expdb")
    ap.add_argument("--expect", type=Path, default=ROOT / "lidar-kaeru.bin",
                    help="payload the live expdb is expected to currently hold (safety gate)")
    ap.add_argument("--no-expect", action="store_true", help="skip the live-expdb content safety check")
    ap.add_argument("--dry-run", action="store_true", help="read + verify geometry/state only, no writes")
    ap.add_argument("--no-backup", action="store_true", help="skip writing the live-expdb backup file")
    ap.add_argument("--reboot", action="store_true", help="reboot after flashing (cold-boots the new chain)")
    ap.add_argument("--region-only", action="store_true",
                    help="only read/write/verify the Kaeru region (first clear_len bytes); never touch the big exception-db tail (avoids the flaky full-partition read/stall)")
    args = ap.parse_args()

    new = args.image.read_bytes()
    print(f"New Kaeru payload: {args.image} ({len(new)} bytes, sha256 {sha256(new)})")
    expect = None
    if not args.no_expect:
        expect = args.expect.read_bytes()
        print(f"Expecting live expdb to hold: {args.expect} ({len(expect)} bytes, sha256 {sha256(expect)})")

    # kamakiri loader (same stages as the unlock installer)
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
    if 'expdb' not in gpt:
        raise RuntimeError("expdb not found in GPT!")
    start, count = gpt['expdb']
    part_bytes = count * SECTOR
    print(f"  expdb: LBA {start}, count {count} sectors ({part_bytes} bytes)")

    # clear region = cover both the new payload and the old payload length
    clear_len = padded(max(len(new), len(expect) if expect is not None else 0))
    if clear_len > part_bytes or len(new) > part_bytes:
        raise RuntimeError(f"payload/clear region exceeds expdb ({part_bytes} bytes)")

    dev.emmc_switch(0)

    if args.region_only:
        nreg = clear_len // SECTOR
        print(f"\n--- REGION-ONLY: reading {nreg} sectors (Kaeru region, 10MB tail skipped) ---")
        region = read_range(dev, start, nreg, "expdb region")
        if expect is not None:
            if region[:len(expect)] != expect:
                print("Live expdb region prefix sha256:", sha256(region[:len(expect)]))
                raise RuntimeError(
                    "SAFETY ABORT: live expdb region does not start with the expected payload "
                    "(--expect). Wrong unit/state. Use --no-expect only if certain.")
            print("Safety check OK: region holds the expected known-good payload.")
        if not args.no_backup:
            ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            backup_dir = ROOT / "backups" / f"expdb_region_{ts}"
            backup_dir.mkdir(parents=True, exist_ok=True)
            (backup_dir / "expdb-region-live.bin").write_bytes(region)
            print(f"Live expdb region backed up to {backup_dir/'expdb-region-live.bin'} (sha256 {sha256(region)})")
        else:
            print(f"Skipping region backup (--no-backup); region sha256 {sha256(region)}")
        target = new.ljust(clear_len, b'\x00')
        assert len(target) == len(region)
        changed = sum(1 for i in range(nreg)
                      if region[i*SECTOR:(i+1)*SECTOR] != target[i*SECTOR:(i+1)*SECTOR])
        print(f"Would change {changed}/{nreg} region sectors.")
        if args.dry_run:
            print("[DRY RUN] No writes.")
            dev.close()
            return
        print("\n--- REFLASHING Kaeru region to expdb ---")
        write_verified(dev, 0, start, region, target, "expdb (Kaeru vfix, region)")
        print("\n=== SUCCESS: new Kaeru written to expdb region and read-back verified ===")
        if args.reboot:
            print("Rebooting -> cold-boots the new chain (misc=boot-recovery -> recovery)...")
            dev.reboot()
        else:
            print("Done. Power-cycle to cold-boot the new chain.")
        dev.close()
        return

    orig = read_range(dev, start, count, "expdb")

    # safety gate: live expdb must currently begin with the expected payload
    if expect is not None:
        if orig[:len(expect)] != expect:
            print("Live expdb prefix sha256:", sha256(orig[:len(expect)]))
            raise RuntimeError(
                "SAFETY ABORT: live expdb does not start with the expected payload "
                "(--expect). Wrong unit/state, or expdb already changed. Use --no-expect "
                "only if you are certain.")
        print("Safety check OK: live expdb currently holds the expected known-good payload.")

    if not args.no_backup:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup_dir = ROOT / "backups" / f"expdb_{ts}"
        backup_dir.mkdir(parents=True, exist_ok=True)
        (backup_dir / "expdb-live.bin").write_bytes(orig)
        print(f"Live expdb backed up to {backup_dir/'expdb-live.bin'} (sha256 {sha256(orig)})")
    else:
        print(f"Skipping live-expdb backup (--no-backup); live sha256 {sha256(orig)}")

    # new payload at offset 0, zero-fill the rest of the old payload region, keep the true tail
    target = new.ljust(clear_len, b'\x00') + orig[clear_len:]
    assert len(target) == len(orig)

    changed = sum(1 for i in range(count)
                  if orig[i*SECTOR:(i+1)*SECTOR] != target[i*SECTOR:(i+1)*SECTOR])
    print(f"Would change {changed}/{count} sectors (clear region {clear_len//SECTOR} sectors).")

    if args.dry_run:
        print("[DRY RUN] No writes.")
        dev.close()
        return

    print("\n--- REFLASHING Kaeru TO expdb ---")
    write_verified(dev, 0, start, orig, target, "expdb (Kaeru vfix)")
    print("\n=== SUCCESS: new Kaeru written to expdb and read-back verified ===")

    if args.reboot:
        print("Rebooting -> cold-boots the new chain (misc=boot-recovery -> recovery)...")
        dev.reboot()
    else:
        print("Done. Power-cycle to cold-boot the new chain.")
    dev.close()


if __name__ == "__main__":
    main()
