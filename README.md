# Echo Plus 2 — bootloader unlock, fastboot & TWRP (`lidar`)

Persistent bootloader unlock, unlocked `fastboot`, and **TWRP** for the **Amazon
Echo Plus 2nd generation** (model **L9D29R**, codename **`lidar`**, MediaTek
**MT8167B**). This is the groundwork for the LineageOS 18.1 (Android 11) port,
which is released:
**[lineageos-echo-plus-2-kiosk-satellite](https://github.com/TRusselo/lineageos-echo-plus-2-kiosk-satellite)**.
The [kernel](https://github.com/TRusselo/echo-plus-2-lineageos-kernel) is a
separate repo, and so is the
[Zigbee router plugin and radio firmware](https://github.com/TRusselo/echo-zigbee-router).

> ⚠️ **This modifies bootloader-chain partitions and requires soldering to
> internal test pads.** It can brick the device (recoverably, via BootROM). It is
> for this exact model only. Read [Safety](#safety) before you start.

All of this is built from open-source upstream work — above all
[R0rt1z2](https://github.com/R0rt1z2)'s **[kaeru](https://github.com/R0rt1z2/kaeru)**
and **[kamakiri](https://github.com/R0rt1z2/kamakiri)**. See [CREDITS.md](CREDITS.md).

## What works (hardware-verified)

| Capability | State |
| --- | --- |
| Persistent unlock — cold boot → unlocked Kaeru fastboot | ✅ |
| `fastboot flash` (lock gate removed) | ✅ |
| Boot unsigned (custom) kernels through the chain | ✅ |
| **TWRP 3.7.0** on `swdl` (root adb, all partitions mountable) | ✅ |
| `fastboot reboot recovery` → TWRP (one command, permanent) | ✅ |
| Custom kernel ([separate repo](https://github.com/TRusselo/echo-plus-2-lineageos-kernel), `v0.1.0`) | ✅ |
| LineageOS 18.1 ([separate repo](https://github.com/TRusselo/lineageos-echo-plus-2-kiosk-satellite), [latest release](https://github.com/TRusselo/lineageos-echo-plus-2-kiosk-satellite/releases/latest)) | ✅ |
| Zigbee radio as a router ([separate repo](https://github.com/TRusselo/echo-zigbee-router): plugin, firmware source and build script) | ✅ |

Details: [docs/UNLOCK.md](docs/UNLOCK.md) and [docs/TWRP.md](docs/TWRP.md).

## How it works, in one paragraph

A **2019 Amazon-signed preloader** (vulnerable, your own dump) boots a
**Koboreru** exploit in `tee1`, which loads **Kaeru** (a MediaTek LK hook
framework) from `expdb` in place of the stock bootloader. Kaeru bypasses image
verification and gives unlocked fastboot and recovery. Nothing proprietary is
redistributed — you build the chain from source and flash it next to your own
device's stock dumps. Full chain diagram: [docs/UNLOCK.md](docs/UNLOCK.md).

## What you need

- An **Echo Plus 2nd gen (`lidar`)**. Not a regular Echo 2, not an Echo Plus 1.
- **Soldering access to internal USB test pads** — the Echo has no external USB
  data port. Wire `TM4`=D+, `TM5`=D−, `TM37`=GND; power the Echo from its own
  supply (leave USB +5 V disconnected). Wiring photos:
  [Tripton/echo-plus-2-root](https://github.com/Tripton/echo-plus-2-root#connect-the-echo).
- A Linux host with `python3`, `adb`/`fastboot` (Android platform-tools),
  `mkbootimg`, PyUSB + libusb.
- **R0rt1z2's tools:** [kaeru](https://github.com/R0rt1z2/kaeru) (build the
  `expdb` payload) and [kamakiri](https://github.com/R0rt1z2/kamakiri) (BootROM
  transport the flash scripts call) — and `amonet-koboreru` for the `tee1` stage.
- **Your own device's stock dumps** (preloader/`boot0`, `lk`, GPT). Capture these
  over BootROM *before* flashing anything.

## Install

A full turnkey script is impossible: flashing is per-unit (each device needs its
own dumps and identity), and Amazon firmware cannot be redistributed. So this is
a guided procedure using the scripts in [`tools/`](tools/). Read
[tools/README.md](tools/README.md) for the exact invocations and safety flags.

1. **Wire up and enter BootROM.** Hold the **Action** button (dot) while
   applying power; release once detection starts. The host should see
   `0e8d:0003`.
2. **Back up first.** Dump the full eMMC (read-only) so you can always recover.
3. **Build the chain.**
   - Build **Kaeru** for lidar from [kaeru](https://github.com/R0rt1z2/kaeru):
     apply the lidar board port and **[tools/kaeru-reboot-recovery.patch](tools/kaeru-reboot-recovery.patch)**,
     then inject it into your own stock LK. (Optionally apply the fastboot-flash
     and verify-skip binary patches — [docs/TWRP.md](docs/TWRP.md) §1–2.)
   - Build **Koboreru** (`tee-payload-lidar.img`) from `amonet-koboreru` with
     `LK_PART_NAME "expdb"` and the cupcake-verified preloader addresses
     ([docs/UNLOCK.md](docs/UNLOCK.md), [archive/TEE1-AUDIT.md](archive/TEE1-AUDIT.md)).
   - Obtain the **2019 preloader** from your own device (or downgrade to it).
4. **Flash the unlock** over BootROM with
   [tools/flash_unlock.py](tools/flash_unlock.py) (`boot0`+`tee1`+`expdb`+`misc`;
   SHA-verified, backed up, read-back verified).
5. **Cold boot** → white LEDs 1…9 → rainbow = unlocked fastboot.
6. **Flash TWRP** to `swdl`: build the recovery image
   ([docs/TWRP.md](docs/TWRP.md) §3), then
   [tools/flash_swdl_twrp.py](tools/flash_swdl_twrp.py). Enter it with
   `fastboot reboot recovery`.
7. **Install LineageOS** from TWRP with the
   [install steps](https://github.com/TRusselo/lineageos-echo-plus-2-kiosk-satellite/blob/main/docs/echo-plus-2nd-gen.md#installing).

## Repository map

```
README.md          — you are here
CREDITS.md         — upstream credits (read this)
AGENTS.md          — context & house rules for AI agents / new contributors
docs/
  UNLOCK.md        — the unlock chain: how it's built, the facts that made it work
  TWRP.md          — fastboot-flash gate, verify-skip, TWRP on swdl, recovery fix
tools/
  README.md        — how to run the flash scripts (prereqs, flow, safety)
  flash_unlock.py          — install the unlock (boot0/tee1/expdb/misc)
  flash_expdb_kaeru.py     — reflash just the Kaeru payload in expdb
  flash_swdl_twrp.py       — flash a recovery image to swdl
  set_bcb.py               — set the misc BCB boot mode by hand
  kaeru-reboot-recovery.patch — our one-commit Kaeru source change
archive/           — full research logs / session history (the long trail)
```

## Safety

- Only `swdl` (recovery) is outside the normal boot path — writing it cannot
  brick the device. `boot0`/`tee1`/`expdb` **can** stop it booting, but every
  failure here is **BootROM-recoverable**: re-enter BootROM and reflash.
- Always keep a full-device backup before touching the bootloader chain. The
  scripts also back up each partition they change and read-back-verify writes.
- Don't let stock Fire OS boot if you've flashed custom firmware for peripherals
  — it may re-flash them.

## For AI agents / new contributors

Start with **[AGENTS.md](AGENTS.md)** (device facts, filesystem map, house
rules), then [docs/UNLOCK.md](docs/UNLOCK.md) and [docs/TWRP.md](docs/TWRP.md).
The `archive/` folder has the full reverse-engineering trail (addresses, every
dead end and fix) if you need the "why" behind a specific value. Private data
(ME_ID, serials, LAN IPs, `/proc/cmdline`) and Amazon firmware are kept out of
this repo and its history — keep it that way.

## License & provenance

Our original code (flash scripts, the Kaeru patch, docs) is provided as-is for
interoperability and repair. Upstream components keep their own licenses — Kaeru
and kamakiri are **AGPL-3.0-or-later**; honour them. Stock Amazon/MediaTek
firmware is not included. See [CREDITS.md](CREDITS.md).
