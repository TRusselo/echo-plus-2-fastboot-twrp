#!/usr/bin/env python3
"""Automated and guarded BootROM unlock installer for Echo Plus 2nd Gen (Lidar).

Flashes:
  - expdb: custom Lidar Kaeru payload (open-source)
  - tee1: custom Lidar Koboreru TEE exploit payload (open-source)
  - boot0: 2019 Amazon-signed vulnerable preloader (if not already installed)
  - misc: FASTBOOT_PLEASE to force boot into unlocked fastboot
"""

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODULES_DIR = ROOT / 'third_party/kamakiri/modules'
sys.path.insert(0, str(MODULES_DIR))

import load_payload
from device import Device
from functions import parse_gpt, switch_user, switch_boot0

SECTOR = 512
BOOT_SIZE = 4 * 1024 * 1024
OLD_PRELOADER_SHA = 'ab0869c0820131920bbbc9a4a74d754ac222e7ca232e76cc21a81b3fe4a70cd1'
KAERU_SHA = "9f2b9148e732873a03d679de3d0e77bc9849ffd6619b8f93d63bc976a81af79a"
TEE1_SHA = '188d732d17f576558e0b57dac355df1f7b1d58d53838920db737dad72875fc08'


class AutoContinue:
    def __init__(self, *args, **kwargs):
        self.done = False

    def start(self):
        self.done = True


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_range(dev, start: int, count: int, label: str) -> bytes:
    print(f"Reading {label} ({count} sectors from LBA {start})...")
    buf = bytearray()
    for i in range(count):
        buf.extend(dev.emmc_read(start + i))
        if i % 256 == 0:
            dev.kick_watchdog()
    return bytes(buf)


def write_verified(dev, part_idx: int, start: int, before: bytes, after: bytes, label: str):
    if len(before) != len(after) or len(after) % SECTOR != 0:
        raise ValueError(f"Invalid write geometry for {label}")
    dev.emmc_switch(part_idx)
    sectors = len(after) // SECTOR
    changed = [i for i in range(sectors) if before[i * SECTOR:(i + 1) * SECTOR] != after[i * SECTOR:(i + 1) * SECTOR]]
    print(f"Writing {label} to part {part_idx}, LBA {start}: {len(changed)}/{sectors} sectors changed")

    # If writing boot0, write header sector 0 last for safety
    if part_idx == 1 and 0 in changed:
        changed.remove(0)
        changed.append(0)

    for idx, i in enumerate(changed):
        dev.kick_watchdog()
        blk = after[i * SECTOR:(i + 1) * SECTOR]
        current = bytes(dev.emmc_read(start + i))
        expected_prev = before[i * SECTOR:(i + 1) * SECTOR]
        if current != expected_prev:
            raise RuntimeError(f"Sector {start + i} changed unexpectedly prior to write")
        dev.emmc_write(start + i, blk)
        readback = bytes(dev.emmc_read(start + i))
        if readback != blk:
            raise RuntimeError(f"FATAL: Readback mismatch at LBA {start + i} for {label}! DO NOT REBOOT.")
        if (idx + 1) % 100 == 0 or idx == len(changed) - 1:
            print(f"  {label}: {idx + 1}/{len(changed)} sectors written and verified")

    print(f"Performing full verification of {label}...")
    full_readback = read_range(dev, start, sectors, f"{label} readback")
    if full_readback != after:
        raise RuntimeError(f"FATAL: Full verification failed for {label}! DO NOT REBOOT.")
    print(f"Verification of {label} SUCCEEDED.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Backup and verify only, no flash writes")
    parser.add_argument("--reboot", action="store_true", help="Reboot device to fastboot after flashing")
    parser.add_argument("--backup", action="store_true", help="Write a session backup of live partitions (only needed when flashing a stock device)")
    args = parser.parse_args()

    # Verify input artifacts
    kaeru_path = ROOT / "lidar-kaeru.bin"
    tee1_path = ROOT / "tee-payload-lidar.img"
    boot0_path = ROOT / "lidar_2019_preloader_downgrade_boot0.bin"

    kaeru_bin = kaeru_path.read_bytes()
    tee1_bin = tee1_path.read_bytes()
    boot0_bin = boot0_path.read_bytes()

    assert sha256(kaeru_bin) == KAERU_SHA, "kaeru sha256 mismatch"
    assert sha256(tee1_bin) == TEE1_SHA, "tee1 sha256 mismatch"
    assert sha256(boot0_bin) == OLD_PRELOADER_SHA, "boot0 sha256 mismatch"

    print("All unlock artifacts verified against expected SHA-256 digests.")

    # Configure kamakiri payload loader
    load_payload.UserInputThread = AutoContinue
    stage1_file = ROOT / "brom-payload/stage1/stage1.bin"
    stage2_file = ROOT / "brom-payload/stage2/stage2.bin"

    def custom_loader(path):
        name = Path(path).name
        if "stage1" in name:
            return stage1_file.read_bytes()
        elif "stage2" in name:
            return stage2_file.read_bytes()
        raise RuntimeError(f"Unknown payload requested: {path}")

    load_payload.load_payload_file = custom_loader

    print("\nWaiting for MediaTek BootROM device (0e8d:0003)...")
    dev = Device().find()
    print("Found BootROM device! Infiltrating with Kamakiri...")
    load_payload.load_payload(dev)
    dev.timeout = 5
    time.sleep(1)

    print("Kamakiri active! Accessing eMMC storage...")
    switch_user(dev)
    gpt = parse_gpt(dev)

    for p in ['expdb', 'tee1', 'misc']:
        if p not in gpt:
            raise RuntimeError(f"Partition {p} not found in GPT!")
        print(f"  {p}: LBA {gpt[p][0]}, count {gpt[p][1]} sectors")

    # Create session backup dir (optional: only when flashing a stock device)
    if args.backup:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup_dir = ROOT / "backups" / f"session_{ts}"
        backup_dir.mkdir(parents=True, exist_ok=False)
        print(f"Backups will be saved to: {backup_dir}")
    else:
        print("Skipping session backup (--backup not set; stock already backed up).")

    # Read current state (always done, for write-verification safety)
    dev.emmc_switch(0)
    expdb_start, expdb_count = gpt['expdb']
    tee1_start, tee1_count = gpt['tee1']
    misc_start, misc_count = gpt['misc']

    orig_expdb = read_range(dev, expdb_start, expdb_count, "expdb")
    orig_tee1 = read_range(dev, tee1_start, tee1_count, "tee1")
    orig_misc = read_range(dev, misc_start, min(misc_count, 8), "misc")

    dev.emmc_switch(1)
    orig_boot0 = read_range(dev, 0, BOOT_SIZE // SECTOR, "boot0")

    if args.backup:
        (backup_dir / "expdb.bin").write_bytes(orig_expdb)
        (backup_dir / "tee1.bin").write_bytes(orig_tee1)
        (backup_dir / "misc.bin").write_bytes(orig_misc)
        (backup_dir / "boot0.bin").write_bytes(orig_boot0)
        print("All live partition backups captured.")

    # Prepare target buffers
    # 1. expdb: overlay kaeru payload
    kaeru_padded_len = (len(kaeru_bin) + SECTOR - 1) // SECTOR * SECTOR
    target_expdb = kaeru_bin.ljust(kaeru_padded_len, b'\x00') + orig_expdb[kaeru_padded_len:]

    # 2. tee1: overlay koboreru tee payload
    tee1_padded_len = (len(tee1_bin) + SECTOR - 1) // SECTOR * SECTOR
    target_tee1 = tee1_bin.ljust(tee1_padded_len, b'\x00') + orig_tee1[tee1_padded_len:]

    # 3. misc: FASTBOOT_PLEASE in sector 0
    fastboot_please = b"FASTBOOT_PLEASE\x00".ljust(SECTOR, b'\x00')
    target_misc = fastboot_please + orig_misc[SECTOR:]

    # 4. boot0
    target_boot0 = boot0_bin

    if args.dry_run:
        print("\n[DRY RUN] Verification complete. No data written to eMMC.")
        dev.close()
        return

    print("\n--- FLASHING UNLOCK CHAIN ---")
    # Flash order:
    # 1. expdb
    write_verified(dev, 0, expdb_start, orig_expdb, target_expdb, "expdb (Kaeru)")
    # 2. tee1
    write_verified(dev, 0, tee1_start, orig_tee1, target_tee1, "tee1 (Koboreru)")
    # 3. misc
    write_verified(dev, 0, misc_start, orig_misc, target_misc, "misc (FASTBOOT_PLEASE)")
    # 4. boot0 (if needed)
    if sha256(orig_boot0) == OLD_PRELOADER_SHA:
        print("boot0 already contains the 2019 preloader. Skipping boot0 write.")
    else:
        write_verified(dev, 1, 0, orig_boot0, target_boot0, "boot0 (2019 Preloader)")

    print("\n=======================================================")
    print("SUCCESS: Echo Plus 2 (Lidar) unlock chain successfully flashed!")
    print("=======================================================")

    if args.reboot:
        print("Rebooting device into unlocked Kaeru fastboot...")
        dev.reboot()
    else:
        print("Flashing finished. Power cycle device to boot into fastboot.")
    dev.close()


if __name__ == "__main__":
    main()
