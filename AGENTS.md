# AGENTS.md — Echo Plus 2nd gen (`lidar`): unlock / fastboot / TWRP

Context for an agent or new contributor taking over the **unlock, fastboot and
TWRP** work for the Amazon Echo Plus 2nd gen. Start with the
[README](README.md), then [docs/UNLOCK.md](docs/UNLOCK.md) and
[docs/TWRP.md](docs/TWRP.md) (the distilled "what worked"). The full
reverse-engineering trail is in [archive/](archive/).

## Scope

This repo is the **unlock / fastboot / TWRP** support repo: the persistent
unlock (Koboreru in `tee1` + Kaeru in `expdb` under a 2019 Amazon-signed
preloader), reaching and keeping unlocked fastboot, and recovery/TWRP on `swdl`.
It is groundwork for a LineageOS 18.1 (Android 11) port that runs
[Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite) for Home
Assistant, built the way
[jxlarrea/lineageos-echo-kiosk-satellite](https://github.com/jxlarrea/lineageos-echo-kiosk-satellite)
builds its Echo images.

Related repos:
1. **Kernel** (done, `v0.1.0`):
   [TRusselo/echo-plus-2-lineageos-kernel](https://github.com/TRusselo/echo-plus-2-lineageos-kernel)
   — builds the kernel in CI and publishes it.
2. **OS** (released):
   [TRusselo/lineageos-echo-plus-2-kiosk-satellite](https://github.com/TRusselo/lineageos-echo-plus-2-kiosk-satellite)
   — the LineageOS build, which downloads the kernel from the kernel repo's
   releases.
3. **Zigbee router** (released):
   [TRusselo/echo-zigbee-router](https://github.com/TRusselo/echo-zigbee-router)
   — the Kiosk Satellite plugin that pairs the radio, and the source and build
   script of the radio's firmware in `firmware/`.

## The device

- Amazon Echo Plus (2nd gen), **model L9D29R**, codename **`lidar`**.
- SoC MediaTek **MT8167B**, arm64, 4× Cortex-A35. Kernel Linux **4.4.22**.
- Wi-Fi/Bluetooth: MediaTek **MT7668** over SDIO (kernel modules + Amazon
  firmware). Bluetooth reaches Android through `/dev/stpbt`.
- Zigbee: **EFR32** (Silicon Labs, Series 1) on UART `ttyMT2`, reset/clock as
  rfkill lines. Can be reflashed with standalone Zigbee router firmware (joins
  Zigbee2MQTT), see the Zigbee router repo.
- Audio: TLV320AIC3204 codec + amp (speaker and 3.5 mm line out), 4×
  TLV320AIC3101 for 7 microphones (TDM). Light ring IS31FL3236 (36 ch). Light
  sensor ams **TSL2540**. Buttons: Vol+, Vol−, Action, mute (hardware privacy
  switch).
- Closest sibling is the **Echo Dot 3rd gen (`donut`)**: same SoC, same MT7668,
  same kernel source. `lidar` is `donut` plus 3 more mics, the Zigbee radio,
  line out, a different ring and light sensor. The 2019 preloader is the
  **`cupcake`** build (see [docs/UNLOCK.md](docs/UNLOCK.md)).

## USB access to the Echo

The Echo has **no external USB data port**. Access is through wires soldered
(or pogo-pinned) to internal test pads: `TM4` = USB D+, `TM5` = USB D−,
`TM37` = ground. Power the Echo from its own supply; leave the USB +5 V wire
disconnected. Wiring photos:
[Tripton/echo-plus-2-root](https://github.com/Tripton/echo-plus-2-root#connect-the-echo)
(Apache-2.0, reuse with credit).

The BootROM link is slow (~0.6 MB/s over the DA) — not a problem, just budget
time for reads/writes. USB ids: `0e8d:0003` = BootROM, `0e8d:2000` =
preloader/USBDL, `0bb4:0c01` = Kaeru fastboot (rainbow), `18d1:d001` = adb.

## Boot modes

The Echo is **A/B** (slots `boot_a`/`boot_b`, `system_a`/`system_b`). Stock LK
verifies the boot image signature (`amzn_image_verify`) on a normal cold boot,
so only Amazon-signed kernels boot on their own. The unlock chain (Koboreru +
Kaeru + 2019 preloader) replaces that behaviour — see
[docs/UNLOCK.md](docs/UNLOCK.md). With the unlock in place a cold boot reaches
unlocked fastboot, unsigned kernels boot, and `fastboot reboot recovery` enters
TWRP on `swdl`.

**Light-ring = console:** white LEDs count up (1…9, then stages) as boot
progresses; a rainbow sweep means fastboot was reached. This is the only
progress readout without UART.

**Kernel bring-up (BootROM test boot):** a kernel can be tested without flashing
the active slot — write a test boot image to the inactive slot (backed up first,
read-back verified), then install a DRAM-only patched LK bridge over BootROM that
loads the other slot and takes the verified branch. A normal power cycle restores
the stock slot; nothing persistent is written. The test ramdisk gives adb (uid
2000) and a root shell over TCP (toybox `nc` on `127.0.0.1:4444`, reached via
`adb forward tcp:14444 tcp:4444`). This harness lives in the
[echo-plus-2-root](https://github.com/Tripton/echo-plus-2-root) line.

## Current state

- **Unlock:** ✅ done + hardware-verified. Cold boot → unlocked fastboot.
- **`fastboot flash` / unsigned kernels / TWRP on `swdl` / `fastboot reboot
  recovery`:** ✅ done + hardware-verified ([docs/TWRP.md](docs/TWRP.md)).
- **Kernel:** ✅ `v0.1.0` (speaker, line out, 7 mics, buttons, Wi-Fi, Bluetooth,
  Zigbee router, TSL2540). Known follow-up: the sensor HAL expects
  `in_illuminance0_input`; the TSL2540 driver names it `in_illuminance_input`.
- **OS:** ✅ released, see the OS repo.

## Rules and cautions

- Only `swdl` (recovery) is safe to write freely — it is off the normal boot
  path. `boot0`/`tee1`/`expdb`/LK/preloader can stop the device booting; every
  failure is **BootROM-recoverable**, but keep a full backup and read-back-verify
  every write. Treat any bootloader-chain write as deliberate and reversible.
- Mount a stock partition **read-only** when inspecting from a test kernel.
- If you flashed custom firmware for a peripheral (e.g. the Zigbee radio), avoid
  letting stock Fire OS boot — it may re-flash it.
- **Keep private data out of this repo and its history:** ME_ID, serials, LAN
  IPs, `/proc/cmdline`, Wi-Fi credentials. Do not commit Amazon/MediaTek firmware
  (preloader, stock LK, DTBs, stock ramdisks). You supply your own device's dumps
  locally.
- Ask before pushing, posting or publishing (including tagging a release).
- Credit upstream — above all [R0rt1z2](https://github.com/R0rt1z2) (Kaeru,
  kamakiri). See [CREDITS.md](CREDITS.md).
