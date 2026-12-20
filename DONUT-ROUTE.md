# Unlock attempts for lidar — two paths, both stalled (retrospective)

> Status (2026-12-17): **no working persistent unlock yet.** Two paths were
> tried — our own **donut/amonet-style patched-chain route** (this document's
> original subject), and **[davidwatters/echo-plus-2-unlock](https://github.com/davidwatters/echo-plus-2-unlock)**.
> Neither reaches a usable fastboot on this unit. The device has been **restored
> to stock**. This file records what each path was, exactly where each stalled,
> and the corrected technical findings, so the next attempt starts from facts.
>
> **Bottom line up front:** the lidar preloader (both the stock 2023 one and the
> 2019 one davidwatters ships) **verifies LK**, so no patched-LK route works.
> The only viable avenue is a **TEE-stage exploit** (amonet/Koboreru hijacking
> the `tee1`/ATF stage). davidwatters' kit does exactly that but its TEE→Kaeru
> "stage 2" hand-off does not complete on our unit, and its two load-bearing
> binaries have **no published source**. The real upstream is **R0rt1z2**
> ([kaeru](https://github.com/R0rt1z2/kaeru), [kamakiri](https://github.com/R0rt1z2/kamakiri),
> amonet/Koboreru), who is active and reachable — not davidwatters, who is not.

## Context

The goal is a LineageOS 18.1 image for the Amazon Echo Plus 2nd gen (`lidar`,
model L9D29R, MT8167B), built like
[jxlarrea/lineageos-echo-kiosk-satellite](https://github.com/jxlarrea/lineageos-echo-kiosk-satellite).
The closest sibling in that template is the **Echo Dot 3rd gen (`donut`)** — same
MT8167 SoC, same MT7668 Wi-Fi/BT, same kernel source — and donut gets its
persistent unlock and TWRP from R0rt1z2's **amonet/kamakiri** unlock.

Lidar has no persistent unlock. Every kernel boot so far went through BootROM
over USB (a patched LK run from DRAM skips `amzn_image_verify` for one boot).
The "donut route" was the plan to **port the donut/amonet unlock to lidar** by
patching the bootloader chain in place.

## What the donut route was

The amonet/kamakiri recipe for this SoC family (from `kamakiri/modules/main.py`,
cloned to `/mnt/nvme1/git2/work/unlock-ref/`):

1. BootROM exploit → sanity-check GPT/boot0.
2. Clear the preloader header (so a stalled flash leaves BootROM reachable).
3. Zero RPMB (resets anti-rollback).
4. Flash `lk_a`/`lk_b` ← a patched LK.
5. Flash `expdb` ← kaeru payload, `tee1` ← tee-with-payload.
6. Flash a **downgraded preloader** last.
7. Force fastboot (`FASTBOOT_PLEASE` in `misc`) → `fastboot flash recovery twrp.img` → TWRP.

The lidar translation of this was **two byte patches**:

- **Preloader:** patch `sec_img_auth` (the LK verifier behind `VERIFY_LK`) to
  always return success. Located at runtime `0x201db0` (file offset `0x10b0` in
  `preloader-from-sram.bin`); replace `push.w {r4,r5,r6,r7,sb,sl,lr}`
  (`2d e9 f0 46`) with `movs r0,#0; bx lr` (`00 20 70 47`).
- **LK:** skip the `cbnz` after the boot-image verify, so an unsigned boot image
  cold-boots (the patch already proven in `lk_bridge_other_slot.S`).

## Progress we made (what worked)

Substantial reverse-engineering and tooling landed before the dead end:

- **Full boot-chain map:** preloader → ATF → TEE → LK → boot image, with the
  verification split confirmed:
  - BootROM RSA-verifies the **preloader**;
  - the preloader RSA2048-verifies **ATF, TEE and LK** (`VERIFY_LK`, `ATF verify
    fail`, `TEE verify fail`), and enforces anti-rollback in RPMB;
  - LK verifies the **boot image** (`amzn_image_verify`).
- **Secure boot confirmed ON** from a sibling UART boot log (`sbc_enabled = 1`,
  `prod_dev = 1`, `[VERIFY_LK] Succeed`, `Image AUTHENTICATED with PRODUCTION
  certificate`) — so this is a production device, not an engineering one.
- **Exact patch locations found** (preloader `sec_img_auth`, LK verify branch),
  including the preloader's image→address mapping (`0x200d00 + offset`, Thumb-2
  main body) and the partition layout (preloader in eMMC `boot1` @ `0x800`;
  `boot2` is Amazon's IDME identity block and must be preserved).
- **No `seccfg` partition** on lidar's GPT — so the phone-style "flash seccfg to
  set `sbc_enabled=0`" unlock does not apply.
- **lkpatcher's cert2 bypass ruled out** — it needs seccfg/SBC-off, which lidar
  does not have.
- **Full read-only eMMC backup** (`src/kernel-test/dump_full.py`, verified
  SHA256SUMS) and a **tested BootROM restore** (`restore_full.py`).
- **TDD-tested harness tools**, all on the `lidar-kernel-boot` branch of the
  `echo-plus-2-root` worktree:
  - `667baab` `unlock_patch.py` — byte patches + `restore_full.py`
  - `072e7b5` `unlock_write.py` — apply the unlock over BootROM
  - `8df13ee` — documents the unlock tools and procedure
  - `2528547` `dump_full.py` — read-only full eMMC backup
  - `897c4b0` / `eb67103` — restore hardening (used again later)

## What didn't work (the blocker)

**The patched-preloader write is non-viable.**

`unlock_write.py` wrote the patched preloader to `boot1` successfully (read back
twice, verified). But on a normal cold boot the device came straight back to
**`0e8d:0003`** — BootROM download mode. The reason:

- The **BootROM RSA-verifies the preloader**, and a patched preloader fails that
  signature check, so the BootROM refuses to run it and falls back to download
  mode.
- We **cannot re-sign** the patched preloader without Amazon's private key.
- There is **no `seccfg` partition** to flip `sbc_enabled` off the phone way.
- There is **no early Fire OS preloader to downgrade to**: FTVDB records only
  three lidar firmwares, all 2026, all carrying the `VERIFY_LK` check.

In short: patching the preloader *in place* is impossible because the BootROM
checks its signature; and the amonet-style escape hatch (downgrade to an old,
unpatched-but-unsigned-checking preloader) had no source image on lidar.

## Why we pivoted to davidwatters

[davidwatters/echo-plus-2-unlock](https://github.com/davidwatters/echo-plus-2-unlock)
(v0.2.1) solves exactly the blocker the donut route hit, by supplying the missing
piece — a **preserved 2019 lidar preloader**:

- It is **still Amazon-signed**, so the BootROM accepts it.
- Being from 2019, it **predates the `VERIFY_LK` check**, so it does not reject
  the rest of the chain.
- Fastboot comes from the **Koboreru loader (in `tee1`) → Kaeru (in `expdb`)**
  chain, not from patching LK — so nothing is modified that the BootROM or the
  preloader verifies.

Decision (2026-12-17): use the v0.2.1 kit instead of the patched-preloader write.
That is the path we are on now; it installs cleanly (`ALL THREE TARGETS
VERIFIED`) and reaches unlocked Kaeru fastboot.

## What survived the pivot

- The **boot-chain reverse-engineering** (verification split, patch locations,
  partition map, IDME preservation rule) — still accurate and used throughout.
- The **harness tooling** `dump_full.py` / `restore_full.py` / `capture.py` —
  used to restore the unit to stock before the kit install.
- The **full eMMC backup** and the **restore procedure** — the recovery path.
- The **rule set**: never write boot_a / LK / preloader on the new unit except
  the deliberate unlock, with per-write go-ahead; mount stock system read-only;
  keep private data (ME_ID, serials, `/proc/cmdline`) out of any repo.

## Related

- [`PLAN.md`](PLAN.md) §1 — the full unlock findings (the source for most of the
  reverse-engineering above).
- `src/kernel-test/README.md` in the `echo-plus-2-root` worktree — the hardware
  bring-up and unlock-tooling notes.
- `echo-dot-assist/devices/donut/README.md` — the donut/amonet unlock and TWRP
  procedure we modeled against.
