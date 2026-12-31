# Unlock reference — Echo Plus 2nd gen (`lidar`)

What the persistent unlock is, how it is built, and the exact facts that made it
work. This is the distilled "what worked" version; the full blow-by-blow is in
[`../archive/`](../archive/) (`STATUS.md`, `UNLOCK-PLAN.md`, `TEE1-AUDIT.md`).

## What "unlocked" means here

A plain **cold boot reaches unlocked Kaeru fastboot** (the LED ring runs a
rainbow sweep). `getvar` then reports `product: LIDAR`, `kaeru-version 2.0.0…`.
This is a signature **bypass**, not an official unlock-bit flip, so
`unlock_status` stays `false` and `secure: yes` — expected and fine.

The unlock is a **self-built, open-source chain** from
[R0rt1z2](https://github.com/R0rt1z2)'s upstream `amonet-koboreru` (the `tee1`
stage) and `kaeru` (the `expdb` stage), running under a **2019 Amazon-signed
preloader**. Nothing proprietary is redistributed — you build it from source and
flash it alongside your own device's stock dumps.

## The boot chain

```
Cold boot
  → BootROM            RSA-verifies the preloader (passes: 2019 preloader is Amazon-signed)
  → 2019 preloader     loads+verifies stock LK into DRAM @ 0x41E00000, then loads tee1
  → Koboreru (tee1)    exploits the preloader, patches it in SRAM (allow unsigned DAs),
                       calls bldr_load_part("expdb", …, 0x41E00000) → overwrites LK in DRAM
                       with our Kaeru, returns -1 so the preloader falls back to stock tee2
  → stock tee2/ATF     jumps to DRAM @ 0x41E00000  (= our Kaeru, masquerading as LK)
  → Kaeru (expdb)      hooks LK: forces unlock predicate, reads misc for boot mode,
                       skips amzn_image_verify so unsigned kernels/recovery boot
  → unlocked fastboot (or the selected boot mode)
```

Three partitions hold the chain; `misc` selects the boot mode:

| Partition | Contents | Notes |
| --- | --- | --- |
| `boot0` | 2019 Amazon preloader (`ab0869c0…`, build `20190926_195940`) | Your own dump — BootROM-signed, the vulnerable target. **Not shipped.** |
| `tee1`  | Koboreru loader (`tee-payload-lidar.img`) | Built from `amonet-koboreru`. |
| `expdb` | Kaeru (`lidar-kaeru…bin`) | Built from `kaeru` + the lidar board port + our patches. |
| `misc`  | `fastboot_please` / `boot-recovery` | BCB command field, sector 0, first 32 bytes. |

## The two facts that cracked it

Both were the **same bug class**: wrong function addresses copied from a sibling
device. Fix = anchor every address at the function **prologue**, disassembled
against this unit's own stock images.

1. **lidar's preloader is the `cupcake` build, not `donut`.** The 2019 lidar
   preloader (`20190926_195940`) matches `amonet-koboreru`'s `cupcake.h`
   byte-for-byte (`PART_GET_ADDR 0x00213b28`, `PART_LOAD_ADDR 0x00213d24`,
   `MTEE_VERIFY_DECRYPT_ADDR 0x0021aebc`). The `lidar.h` addresses had been
   copied from `donut` and were wrong. Full corrected table:
   [`../archive/TEE1-AUDIT.md`](../archive/TEE1-AUDIT.md).

2. **`LK_PART_NAME` must be `"expdb"`.** A diagnostic `amonet-koboreru` build
   left `LK_PART_NAME "nonexistent_diag"`, so Koboreru failed to load Kaeru and
   dropped to USBDL (`0e8d:2000`, no lights) every time. Every working sibling
   uses `"expdb"`.

Kaeru's own `mt8516-lidar.h` had the same wrong-address problem (10 entries,
incl. a crash in `mdelay` from a 4-byte-past-prologue address); all were
re-derived against `lk_a.bin` (loads at `0x41E00000`, code at file `0x200`). The
corrected tables are in [`../archive/STATUS.md`](../archive/STATUS.md).

## Connecting the Echo (USB test pads)

The Echo has **no external USB data port**. Its USB lines come out on six
contacts on the board, reachable without opening the case (check **model
L9D29R** on the underside first):

- `TM4` = USB **D+**
- `TM5` = USB **D−**
- `TM37` = **ground**

Solder thin wires to these pads for a stable link, or hold pogo pins against them
from outside. **Use solder paste so each joint stays balled on its own pad and
does not bridge to the neighbouring contacts.** The pads sit close together —
`TM4`/`TM5`/`TM37` are mixed in with `TM45`/`TM35`/`TM33` — so a solder bridge to
the wrong pad is easy to make by accident; the paste keeps each blob surface-
tensioned on its pad. **Power the Echo from its own supply and leave the USB +5 V
(red) wire disconnected** — power it only from the wall, never over the USB wire.

![Echo board test pads — TM4, TM5 and TM37 marked](physical-access.png)

*The marked pads: green = `TM4` (D+), white = `TM5` (D−), black = `TM37` (ground).
Wiring reference: [Tripton/echo-plus-2-root](https://github.com/Tripton/echo-plus-2-root#connect-the-echo)
(Apache-2.0). A community
[printable pogo-pin dock](https://makerworld.com/en/models/3614602-echo-plus-gen-2-programming-dock#profileId-4142861)
also exists — a builder in [issue #2](https://github.com/TRusselo/echo-plus-2-fastboot-twrp/issues/2)
field-confirmed it makes catching the BROM window much easier. Still verify the
contact mapping before connecting USB, and keep the USB +5 V (red) wire out.*

## Flashing (summary — see [`../tools/README.md`](../tools/README.md))

One BootROM session writes `boot0` (if not already the 2019 preloader), `tee1`,
`expdb`, and `misc`. Use [`../tools/flash_unlock.py`](../tools/flash_unlock.py)
— it verifies every artifact's SHA-256, backs up live partitions, and does
per-sector write + read-back + full verify. The 2019 preloader (`boot0`) is
**your own dump**, not shipped.

## Safety / rollback

- `boot0`, `tee1`, `expdb` are bootloader-chain partitions. A bad write can stop
  the device booting, but it is **BootROM-recoverable** (hold Action while
  powering → `0e8d:0003` → reflash). Keep a full-device backup first.
- The LED ring is the console: white LEDs count **1…9** through the stages, then
  a **rainbow sweep** = fastboot reached. No UART needed.
- USB id `0e8d:0003` = BootROM, `0e8d:2000` = preloader/USBDL, `0bb4:0c01` =
  Kaeru fastboot (rainbow), `18d1:d001` = adb (kernel/recovery).
