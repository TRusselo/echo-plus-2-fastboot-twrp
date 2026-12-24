#!/usr/bin/env python3
"""Set the misc BCB command over BootROM/kamakiri.

Kaeru reads misc sector 0's 32-byte `command` field to pick the boot mode:
  boot-recovery  -> BOOTMODE_RECOVERY (loads the recovery image = swdl/TWRP)
  fastboot_please-> BOOTMODE_FASTBOOT (sticky; what the unlock installer set)
This only rewrites that 32-byte command field (read-modify-write of one sector),
leaving the rest of the BCB intact. Tiny transfer, so no long-read stall risk.

  .venv/bin/python set_bcb.py --command boot-recovery [--reboot]
"""

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'third_party/kamakiri/modules'))

import load_payload
from device import Device
from functions import parse_gpt, switch_user
from flash_unlock import AutoContinue, SECTOR, sha256


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--command", default="boot-recovery",
                    help="BCB command to write (e.g. boot-recovery, fastboot_please)")
    ap.add_argument("--reboot", action="store_true", help="reboot after writing")
    args = ap.parse_args()

    cmd = args.command.encode()
    if len(cmd) > 31:
        raise ValueError("command too long for the 32-byte BCB field")

    load_payload.UserInputThread = AutoContinue
    stage1 = (ROOT / "brom-payload/stage1/stage1.bin").read_bytes()
    stage2 = (ROOT / "brom-payload/stage2/stage2.bin").read_bytes()
    load_payload.load_payload_file = lambda p: stage1 if "stage1" in Path(p).name else stage2

    print("\nWaiting for MediaTek BootROM device (0e8d:0003)...")
    dev = Device().find()
    print("Found BootROM device! Infiltrating with Kamakiri...")
    load_payload.load_payload(dev)
    dev.timeout = 5
    time.sleep(1)

    print("Kamakiri active! Reading misc...")
    switch_user(dev)
    gpt = parse_gpt(dev)
    if 'misc' not in gpt:
        raise RuntimeError("misc not in GPT!")
    start, count = gpt['misc']
    dev.emmc_switch(0)
    sec0 = bytes(dev.emmc_read(start))
    old = sec0[:32].split(b'\x00', 1)[0].decode('latin1')
    print(f"  misc sector {start}: current command = {old!r}")

    new = sec0[:0] + cmd.ljust(32, b'\x00') + sec0[32:]
    assert len(new) == SECTOR
    if new == sec0:
        print("  command already set; nothing to write.")
    else:
        dev.emmc_write(start, new)
        rb = bytes(dev.emmc_read(start))
        if rb != new:
            raise RuntimeError("readback mismatch on misc sector 0!")
        print(f"  misc command set to {args.command!r} (read-back verified)")

    if args.reboot:
        print("Rebooting...")
        dev.reboot()
    else:
        print("Done. Power-cycle the device normally (no Action button).")
    dev.close()


if __name__ == "__main__":
    main()
