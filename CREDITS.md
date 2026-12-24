# Credits

This project stands on a great deal of other people's work. None of the unlock
would exist without the upstream tools and research below. Please credit them if
you build on this.

## R0rt1z2 — Roger Ortiz  ⭐

**The single biggest reason any of this works.** Roger Ortiz
([@R0rt1z2](https://github.com/R0rt1z2)) wrote and maintains the two tools the
entire lidar unlock is built from:

- **[kaeru](https://github.com/R0rt1z2/kaeru)** — the ARMv7 MediaTek LK
  bootloader-hook framework that becomes our `expdb` payload. Every unlock
  capability here (reaching fastboot, opening `fastboot flash`, booting unsigned
  images, `fastboot reboot recovery`) is a hook *in Kaeru*. Our only source
  change is a one-commit lidar patch on top of his framework and board model.
- **[kamakiri](https://github.com/R0rt1z2/kamakiri)** — the MediaTek BootROM
  exploit and host transport that loads the download agent and gives us raw eMMC
  access. Our flash scripts are thin wrappers around it.

Kaeru and kamakiri are clean, well-structured, genuinely reusable, and the
reason a device like this could be unlocked at all. **Enormous thanks.** His
work is AGPL-3.0-or-later; please honour that license and credit him loudly.

## Ben Grisdale — bengris32

[@bengris32](https://github.com/bengris32) co-authored the preloader-payload /
board work in the Kaeru + Koboreru lineage used here (the lidar board model in
Kaeru carries his authorship). Thank you.

## amonet / Koboreru lineage

The `tee1` stage is **Koboreru**, from the `amonet-koboreru` line of MediaTek
TEE/BootROM exploitation work (the broader **amonet** project and its
contributors, including chaosmaster and the MediaTek reverse-engineering
community). The preloader-overlap exploit technique originates there.

## davidwatters — parallel unlock

[davidwatters/echo-plus-2-unlock](https://github.com/davidwatters/echo-plus-2-unlock)
is an independent, lidar-specific unlock kit with the **same architecture**
(Koboreru in `tee1` + Kaeru in `expdb` + 2019 preloader). It independently
corroborated two of our key findings — that lidar's preloader is the `cupcake`
build and that the 2019 `20190926_195940` preloader is the vulnerable target.
A useful cross-check; thank you. (Our chain was self-built and is the one that
booted on our unit; see
[`archive/DAVIDWATTERS-UNLOCK-ANALYSIS.md`](archive/DAVIDWATTERS-UNLOCK-ANALYSIS.md).)

## Tripton — hardware access

[Tripton/echo-plus-2-root](https://github.com/Tripton/echo-plus-2-root)
(Apache-2.0) documents the physical USB test-pad wiring (`TM4`/`TM5`/`TM37`) that
is the only way onto this device, and is the base of the test harness used to
bring up the kernel. Reused with credit.

## jxlarrea — OS template (downstream)

[jxlarrea/lineageos-echo-kiosk-satellite](https://github.com/jxlarrea/lineageos-echo-kiosk-satellite)
and [kiosk-satellite](https://github.com/jxlarrea/kiosk-satellite) are the
template for the LineageOS + Home Assistant build this unlock is groundwork for.

## Tools and projects

- **[mtkclient](https://github.com/bkerler/mtkclient)** (bkerler) — the MediaTek
  BootROM/DA client used for identity checks and eMMC access.
- **[TWRP / TeamWin](https://twrp.me/)** — the recovery (TWRP 3.7.0_9-0, cupcake
  ramdisk).
- **[LineageOS](https://lineageos.org/)** — the OS this targets.
- **Android platform-tools**, **PyUSB**, **libusb** — host prerequisites.

Stock Amazon/MediaTek firmware (the 2019 preloader, stock LK, DTBs, ramdisks) is
**not** redistributed here. Those remain the property of their owners; you supply
your own device's dumps.
