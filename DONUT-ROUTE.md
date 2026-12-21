# Unlock for lidar — the patched-LK route (retrospective)

> Status (2026-12-20): **persistent unlock achieved** — but by the TEE-stage
> route, **not** the in-place patched-LK route this document describes. A cold
> boot now reaches unlocked fastboot (rainbow), `kaeru-version 2.0.0`,
> `product LIDAR`. See **[STATUS.md](STATUS.md)** and
> **[UNLOCK-PLAN.md](UNLOCK-PLAN.md)** for the chain that works and how it was
> built. This file is kept as the record of the route we tried first and why we
> abandoned it.
>
> **Bottom line up front:** patching LK (or the preloader) **in place** is a
> dead end on lidar — the preloader RSA-verifies ATF/TEE/LK (`VERIFY_LK`) and
> the BootROM verifies the preloader's own signature, so nothing in that chain
> can be modified and still boot, and we have no Amazon key to re-sign with. The
> unlock that worked is a **TEE-stage exploit**, self-built from R0rt1z2's
> upstream: a **Koboreru** payload in `tee1` (from
> [amonet-koboreru](https://github.com/R0rt1z2/amonet-koboreru)) hijacks the
> preloader in SRAM and swaps **Kaeru** (in `expdb`, from
> [kaeru](https://github.com/R0rt1z2/kaeru)) into DRAM over the stock LK, under
> a **2019 Amazon-signed preloader** (`boot0`). The 2019 preloader is used
> because its `check_part_overlapped` is **exploitable**, not because it skips
> any verification — it verifies LK just like the 2023 one. The real upstream is
> **R0rt1z2** (amonet-koboreru, kaeru,
> [kamakiri](https://github.com/R0rt1z2/kamakiri)), not davidwatters.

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

## Why we pivoted to the TEE-stage route

The missing piece the patched-LK route lacked was a **preserved 2019 lidar
preloader**. [davidwatters/echo-plus-2-unlock](https://github.com/davidwatters/echo-plus-2-unlock)
(v0.2.1) pointed at the right parts — that 2019 `boot0`, a Koboreru `tee1`, a
Kaeru `expdb` — but its two load-bearing binaries ship **with no source**, and
on our unit its prebuilt chain never reached fastboot. So we **built the chain
ourselves** from R0rt1z2's upstream (amonet-koboreru + kaeru) and used it as the
reference for the parts, not the parts themselves.

How the working route actually unlocks (full detail in [STATUS.md](STATUS.md)):

- The **2019 preloader** (`boot0`) is **still Amazon-signed**, so the BootROM
  accepts it — and it **still verifies LK**. It is used because its
  `check_part_overlapped` is **exploitable** by Koboreru, not because it skips
  any check. (Earlier drafts of this file claimed it "predates `VERIFY_LK`" —
  that was wrong.)
- Fastboot comes from the **Koboreru loader (in `tee1`) → Kaeru (in `expdb`)**
  chain: Koboreru runs with preloader privilege, patches the preloader in SRAM
  to allow unsigned DAs, and `bldr_load_part("expdb", …, 0x41E00000)` overwrites
  stock LK in DRAM with Kaeru. Nothing the BootROM or preloader *verifies on
  disk* is modified; the swap happens in RAM after verification.

Two bugs in our own build stood between "installs cleanly" and "reaches
fastboot", both found and fixed on 2026-12-19/20: `LK_PART_NAME` was set to a
diagnostic `"nonexistent_diag"` (must be `"expdb"`), and the preloader/Kaeru
function addresses were anchored off-prologue — the lidar preloader is the
**cupcake** MT8516 build, not donut. With both fixed, the corrected `tee1`
cold-boots to rainbow fastboot (verified on hardware 2026-12-20).

## What survived the pivot

- The **boot-chain reverse-engineering** (verification split, patch locations,
  partition map, IDME preservation rule) — still accurate and used throughout.
- The **harness tooling** `dump_full.py` / `restore_full.py` / `capture.py` —
  the read/write/verify path over BootROM, reused to flash the unlock chain and
  as the stock-restore recovery path if a flash ever goes wrong.
- The **full eMMC backup** and the **restore procedure** — the recovery path
  (the device is currently unlocked, not restored; stock boot0/tee1/expdb are
  all preserved in the backup).
- The **rule set**: never write boot_a / LK / preloader on the new unit except
  the deliberate unlock, with per-write go-ahead; mount stock system read-only;
  keep private data (ME_ID, serials, `/proc/cmdline`) out of any repo.

## Related

- [`UNLOCK-PLAN.md`](UNLOCK-PLAN.md) and [`STATUS.md`](STATUS.md) — the full
  unlock findings and the chain that works (the source for most of the
  reverse-engineering above).
- `src/kernel-test/README.md` in the `echo-plus-2-root` worktree — the hardware
  bring-up and unlock-tooling notes.
- `echo-dot-assist/devices/donut/README.md` — the donut/amonet unlock and TWRP
  procedure we modeled against.
