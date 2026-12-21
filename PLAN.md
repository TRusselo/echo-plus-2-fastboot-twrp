# Echo Plus 2nd gen (lidar): LineageOS for Kiosk Satellite, remaining steps

Goal: a LineageOS 18.1 image for the Echo Plus 2nd gen (`lidar`, model L9D29R)
built the way [jxlarrea/lineageos-echo-kiosk-satellite](https://github.com/jxlarrea/lineageos-echo-kiosk-satellite)
builds its Echo images, documented the same way, and updated the same way:
Home Assistant's **Firmware** entity and Kiosk Satellite's remote admin offer
each new release, and one click downloads and installs it from **our**
repository's releases.

Status, 2026-12-20: the kernel is done and released
([echo-plus-2-lineageos-kernel v0.1.0](https://github.com/TRusselo/echo-plus-2-lineageos-kernel/releases/tag/v0.1.0)).
Speaker, line out, 7 mics, buttons, Wi-Fi, Bluetooth (`/dev/stpbt`), Zigbee
router, light sensor all work on it from a BootROM test boot. **The persistent
unlock (step 1) is done and verified — a cold boot reaches unlocked fastboot.**

## What the template actually does

Findings from reading the template, which change two assumptions:

1. **Its releases are not built automatically.** jxlarrea builds each image
   by hand in Docker (`make <codename>`, 100+ GB tree), checks it
   (`make check`), signs the zip with a private key that never leaves their
   machine (`scripts/sign-release.sh`), and publishes a GitHub release tagged
   `<codename>-<version>`, e.g. `donut-2026.12.2`. The frequent updates you see
   are frequent hand releases.
2. **The updater is built into the image.** On the Echo Dots it is
   BiscuitService (`common/dot/biscuit-service`). It reads
   `https://api.github.com/repos/jxlarrea/lineageos-echo-kiosk-satellite/releases`,
   picks the newest release whose tag starts with its own codename, downloads
   the zip, checks the checksum and the signature against the public key in
   the image, then has **TWRP** install it into slot A and later slot B.
   Kiosk Satellite and Home Assistant only show and trigger what BiscuitService
   reports. So "point to our repo" means: our image ships BiscuitService with
   our releases URL and our public key, and we publish signed `lidar-*`
   releases.

The closest device in the template is the Echo Dot 3rd gen (`donut`): same
MT8167 SoC, same MT7668 Wi-Fi/BT, same kernel source we built on, its own
device tree in `sources/device/amazon/donut`, its own audio HAL. Lidar is
donut plus 3 more mics, the Zigbee radio, a different light ring and light
sensor, and line out.

## The blocker: lidar has no persistent unlock

> ✅ **RESOLVED (2026-12-20) — see [STATUS.md](STATUS.md).** A persistent unlock
> is flashed and hardware-verified: cold boot → unlocked fastboot (rainbow),
> `kaeru-version 2.0.0`. It is **not** the patched-LK/"downgraded preloader
> without the LK check" recipe sketched below — that premise is wrong (the 2019
> preloader still verifies LK). The working route is a TEE-stage exploit:
> Koboreru in `tee1` hijacks the 2019 preloader in SRAM (via an exploitable
> `check_part_overlapped`) and swaps Kaeru (`expdb`) into DRAM over stock LK.
> The section below is kept as the original planning record. Next step: TWRP
> (step 2).
>
> **Update 2026-12-20:** a swdl recovery image loads via the Kaeru recovery
> hand-off but boot-loops (~66 s WDT reset) because that hand-off leaves the
> watchdog armed; a userspace watchdogd fix did not hold.
>
> **Correction (2026-12-20):** an earlier version of this note said TWRP is not
> needed because "A/B OTA uses `update_engine`". That is **wrong for this
> template.** jxlarrea's updater
> (`common/dot/biscuit-service/SystemUpdate.java` + `twrp-update.sh`) block-flashes
> `system` **inside TWRP 3.7.0_9-0** and offers no update without it — it does not
> use `update_engine`. So **TWRP in `swdl` is required for a template-faithful
> OTA**, which puts this WDT boot-loop back on the path for OTA (not for the first
> install — that can use fastboot or the bridge). Preferred fix: the **kernel**
> `mtk_wdt` probe (we own the kernel; a v0.1.1 change avoids any expdb write); the
> Kaeru/expdb patch is the fallback. Full diagnosis + LK RE are in
> [RECOVERY-FINDINGS.md](RECOVERY-FINDINGS.md).

Every boot of our kernel so far went through BootROM over USB: a patched LK
runs from DRAM and skips Amazon's boot image check (`amzn_image_verify`) for
that one boot. On a normal cold boot, LK checks the signature and only
Amazon's kernel boots. Tripton's root keeps Amazon's kernel and regains root
with CVE-2019-2215; it does not install a custom OS.

The template's update flow also needs TWRP on the device. Donut gets both
from R0rt1z2's unlock (amonet-style), which patches the bootloader chain and
installs TWRP. Lidar has neither.

So step 1 below has to be done before any image can boot on its own, and it
means writing LK/preloader-area partitions, which our rule so far forbids on
the new unit. **This needs your decision** (see Decisions).

## Steps

### 1. Persistent unlock for lidar ✅ DONE (2026-12-20)

> **Resolved.** The unlock shipped via R0rt1z2's `amonet-koboreru` (tee1) +
> `kaeru` (expdb) + a 2019 Amazon-signed preloader (boot0). `tee1` was
> reflashed with the corrected payload (cupcake-verified addresses) and a cold
> boot reaches unlocked fastboot. See `STATUS.md` and `TEE1-AUDIT.md` for the
> detail. The findings below are kept as the record of the analysis.

Study findings 2026-12-16, from the saved bootloader-chain dumps in the
`echo-plus-2-root` worktree (`local/device/preloader-from-sram.bin`,
`lk_a/b.bin`) and R0rt1z2's amonet/kamakiri for the same MediaTek chain:

- **The boot chain is preloader → ATF → TEE → LK → boot image.** The preloader
  RSA2048-verifies ATF, TEE and LK (`VERIFY_LK`, "RSA2048 signature of LK",
  "ATF verify fail", "TEE verify fail") and enforces anti-rollback in RPMB.
  LK then verifies the boot image (`amzn_image_verify`) — the check our
  `lk_bridge_other_slot.S` already bypasses in DRAM. **So patching LK alone
  cannot survive a cold boot: the preloader would reject the patched LK.**
- **Amazon's temp-unlock already lives in LK.** `amzn_image_verify` →
  `amzn_verify_unlock` → `amzn_verify_temp_unlock_code` (IDME cert/code).
  A valid signed code gives "Device is temporarily unlocked, N reboots
  remaining" / "Device is unlocked kernel verification skipped!" and
  `androidboot.unlocked_kernel=1`. We cannot produce Amazon's code, but this is
  the branch to force (patch `amzn_verify_unlock` to always-unlocked). The
  preloader has the mirror (`[TEMP_UNLOCK]` RPMB `boot_count`).
- **The preloader's secure-boot master switch** is `sbc_enabled`
  (`sec params sbc_enabled`, `prod_dev`, `rpmb_state`), read from the `seccfg`
  partition + efuses (`SECCFG AC`, `AND_SECCTRL`, `seclib_boot.c`). On a
  production unit efuse forces it on, so in-place patching of the preloader's
  verify path (or a downgrade after zeroing RPMB, as amonet does) is the route.
- **LK already has fastboot and recovery.** `=> FASTBOOT mode...`,
  `flash:unlock`, `oem reboot-recovery`, `fastboot keys triggered`, and A/B
  boot control (BCB) in `misc` — so once unlocked, TWRP is reachable with
  `adb reboot recovery` or fastboot, exactly as the template's flow expects.
- **Where the unlock writes:** the preloader is the eMMC **boot1** raw area
  (its image starts at boot1 offset `0x800`, ~143 KB, `EMMC_BOOT` header);
  **boot2 is not a preloader** — it holds Amazon's IDME identity block
  (`beefdeed2.1`, `board_id`/`serial`/`mac_addr`), so it must be preserved.
  The full dump already has both (`boot1.bin`, `boot2.bin`).
- **How R0rt1z2's tools do an MTK unlock** (cloned to
  `/mnt/nvme1/git2/work/unlock-ref/`): `lkpatcher` patches LK with byte
  needles → `00207047` (`movs r0,#0; bx lr`, i.e. force the verify/unlock
  functions to return 0) and re-signs with a cert2 `override`/`wrap` bypass;
  its README's key line is *"to boot patched images, unlock **seccfg** using
  mtkclient"* — on a phone, flashing a modified `seccfg` sets `sbc_enabled=0`
  and makes the preloader skip the whole chain check. `kaeru` is the ARMv7
  payload that gives code exec in the bootloader (flashed to `expdb`);
  `kamakiri` is the bootrom exploit we already use via mtkclient.
- **But lidar has no `seccfg` partition** (its GPT is kb, dkb, lk_a/b, tee1/2,
  expdb, misc, boot_a/b, persist, swdl, cache, system_a/b — no seccfg,
  proinfo or secro). So the phone-style "seccfg unlock" does not apply.
- **The confirmed recipe** is R0rt1z2's `kamakiri`/`amonet` flow (the donut
  and cupcake unlocks are MT8516/MT8167 — the same A35 family as lidar, with
  the same A/B GPT: `lk_a`/`lk_b`, `tee1`/`tee2`, `boot_a`/`boot_b`). From
  `kamakiri/modules/main.py`: BootROM payload → sanity-check GPT/boot0 →
  **clear the preloader header** (so a stall leaves BootROM reachable) →
  **zero RPMB** (resets anti-rollback) → reset BCB → flash tee2 ← stock tee →
  **flash lk_a and lk_b ← a patched LK** → flash expdb ← kaeru payload →
  flash tee1 ← tee-with-payload → **flash a downgraded preloader last** →
  force fastboot → `fastboot flash recovery twrp.img` → TWRP. The preloader
  is downgraded precisely because the stock one verifies LK (`VERIFY_LK`), so
  the unlock *does* need the preloader too — the open question above is
  answered. So a lidar unlock needs, in order: a **downgraded lidar
  preloader** (an early Fire OS `preloader_lidar.bin` without the LK check),
  a **patched LK**, and a **lidar TWRP**, plus kaeru/tee payloads. Reuse
  lkpatcher's cert-bypass to re-sign the patched LK.
- **The donut unlock's "root" half is `boot-root`** (R0rt1z2; the
  `boot-root (dot 3).zip` in echo-dot-assist). It runs from TWRP and documents
  the Fire OS mechanics for this SoC family: the boot image is a standard
  `ANDROID!` header (cmdline at +64, 512 bytes) with `buildvariant=user` and
  `veritykeyid=id:…` (lidar's stock boot_a cmdline is `bootopt=… buildvariant=user
  veritykeyid=id:f3530e18…`); dm-verity is disabled by writing `VOFF` over the
  ext4 verity superblock magic `01b001b0`; root adb = `amazon.fos_flags.noadbauth 1`
  + `ro.adb.secure 0` + an adbd autoroot patch + permissive sepolicy; and the
  stock `recovery-from-boot.p` / `vendor_flash_recovery.rc` / `install-recovery.sh`
  must be removed or the stock recovery overwrites TWRP.
- **Downgrade caveat:** FTVDB records only three lidar firmwares, all 2026
  (6574.1/8149, 6.5.7.5/8338, 6575.1/8888) — no early Fire OS, so there may be
  no "old preloader" to downgrade to. If none exists, patch lidar's current
  preloader (`boot1` @ `0x800`, runs at `0x201000`) in place to
  skip `VERIFY_LK`/ATF/TEE — the same class of patch lkpatcher does for LK.
  Disassembly is unblocked: the preloader image maps file offset → address
  `0x200d00 + offset`, so the code (GFH `m_content_offset` `0x300`) sits at
  `0x201000`. **The reset vector at 0x201000 is ARM (A32), but the whole main
  body is Thumb-2**: the reset vector ends with `ldr pc,[pc,#-4]` loading
  `0x20e1f9` (odd → Thumb). Strings are reached PIC-style
  (`ldr rX,[pc,#off]; add rX,pc` — the literal pool holds a PC-relative
  offset, not an absolute address, which is why a naive literal-pool xref
  finds nothing). Disassemble the body with
  `llvm-objdump -D --triple=thumbv7-none-eabi`, or the capstone venv at
  `/tmp/opencode/venv` (`CS_MODE_THUMB`).
- **The exact preloader patch is located.** The LK verifier is `sec_img_auth`
  at **`0x201db0`** (file offset `0x10b0` in `preloader-from-sram.bin`; it
  references `RSA2048 signature of LK`/`Decoded RSA2048`/`[%s] Error: fail to
  do rsa2048 public key decryption.` and is reached by `bl` from **`0x2142d8`**,
  the LK-verify call site, gated above by the `sbc_enabled`/`sej_enabled`
  getter `0x201d98` → table at `0x223fb2`). Its first instruction is
  `push.w {r4,r5,r6,r7,sb,sl,lr}` (`2d e9 f0 46`). **Patch: replace with
  `movs r0,#0; bx lr` = `00 20 70 47`** so it always returns success. This
  skips only the LK check; the stock ATF/TEE verify and the anti-rollback
  (fuse version 1 = our LK's version 1) are unaffected, so they pass on their
  own. The LK-side patch (skip `amzn_image_verify`, so an unsigned boot image
  boots) is already known from `lk_bridge_other_slot.S`. **Both patches
  together are the unlock's core**; the tee/kaeru payloads are only needed to
  *force* fastboot, which we can instead do by writing `FASTBOOT_PLEASE` to
  `misc` (as `kamakiri/modules/functions.py` does).
- **The verify is standard MTK seclib, gated by `sbc_enabled`.** The
  `VERIFY_LK` tag, `RSA2048 signature of LK: (lk_size %d, lk_img_size %d)`,
  `Decoded RSA2048 signature of LK`, `part. ATF/TEE verify fail`, and
  `sec params sbc_enabled/rpmb_state/prod_dev` strings are all present; the
  partition-name table (`lk_a`/`lk_b`/`boot_a`/`boot_b`) and format strings sit
  in the rodata and are reached via a pointer table (`0x223b9c`), not simple
  literal pools.
- **CONFIRMED from a real sibling UART boot log** (jvandewiel/no-alexa wiki,
  the donut/"crumpet" MT8167B unit — same `veritykeyid=id:f3530e18…` as
  lidar's boot cmdline, same `leds-is31fl3236` ring): `sec params sbc_enabled
  = 1`, `sec params prod_dev = 1`; `[PART] Verifying LK … [VERIFY_LK] Succeed
  to pass the LK verification, version of LK is 0x1` → `[PART] LK
  authenticated with prod key`; `[ANTI-ROLLBACK] PL, TEE and LK fuse version:
  1`; `amzn_verify_onetime_unlock_code: Verify one time unlock cert fail, ret
  = -5`; `Image AUTHENTICATED with PRODUCTION certificate`. **So lidar's
  preloader *will* reject a patched LK** — secure boot is on and it is a
  production device; the unlock must break the preloader's `VERIFY_LK`/ATF/TEE
  (one patch on the `sbc_enabled` gate is the smallest form) *and* LK's boot
  image check.
- **The unlock is Amazon's one-time/temp-unlock code path**, confirmed by
  Amazon's own `ufbl-features` source (`Pro-me3us/raven_bootloader_builder`):
  `amzn_fastboot_lockdown.c` says *"ABC/ABC has not implemented the UFBL
  unlock, they do unlock code verification on Preloader, and pass the unlock
  status to LK by the shared variable `g_boot_arg->unlock`"* — i.e. on the MTK
  ("ABC") Echos the preloader verifies the unlock code and hands
  `g_boot_arg->unlocked` to LK, which then gates fastboot (`flash`/`erase`/
  `boot` blacklisted on a locked device) via `is_locked_production_device()`.
  LK's mirror is `amzn_verify_onetime_unlock_code` (`UFBL_FEATURE_ONETIME_UNLOCK`;
  `flash:otucert`/`flash:otucode`). We can't produce Amazon's signed code, so
  the patch is to force the unlocked branch, not to supply a code.
- **lkpatcher's cert2 bypass is NOT enough here.** Its README: *"to boot
  patched images, unlock seccfg using mtkclient"* and *"if your device doesn't
  boot after unlocking with mtkclient, it likely uses SBC and is not
  supported."* lidar is SBC-on and has no `seccfg` partition, so the cert2
  bypass (re-sign LK so the preloader's `VERIFY_LK` passes) cannot be relied on
  — the preloader itself must be patched/downgraded.

- Study R0rt1z2's donut unlock (kamakiri-donut, same MT8167/MT8516 family) and
  our `lk_bridge_other_slot.S`: what it writes, where its payload lives, how it
  survives a cold boot, how it starts TWRP. Reference: `echo-dot-assist`
  (`devices/donut/README.md`, `firmware/crown/amonet/` — the amonet structure
  for the Shows: preloader flashed last, RPMB zeroed, LK + kaeru-in-expdb +
  tee-payload + GPT repartition + `FASTBOOT_PLEASE` in misc).
- Port it to lidar's preloader (`cd2d76ef...`, `preloader-from-sram.bin`) and
  LK (`e1f541d1...`): skip the preloader's `VERIFY_LK`/ATF/TEE checks and
  force LK's `amzn_verify_unlock` unlocked. Prove it first as a DRAM-only
  BootROM boot that behaves exactly like the persistent version would.
- Plan the recovery path before writing anything: full eMMC backup of the
  unit (done, 2026-12-16), a tested BootROM restore of preloader/LK/boot (not
  done yet — next), and do it on one of the other two Plus 2s first if you
  prefer to keep the new unit untouched.
- Done when: a cold boot (no USB, no button) starts an unsigned boot image,
  and the unit can always be brought back over BootROM.

### 2. TWRP (or a minimal recovery) for lidar

- Build TWRP 3.7 for lidar from the donut TWRP device tree: fstab, A/B
  slots, `bcbtool`, adb over USB, no screen. Our test ramdisk already proves
  USB adb in recovery mode on this kernel.
- It must support what BiscuitService's `twrp-update.sh` uses:
  `twrp install`, `twrp wipe`, the slot switch, the log at
  `/data/biscuit-ota/twrp.log`.
- **TWRP is headless** on these screenless devices — no touch GUI. It is driven
  by `adb shell` (a root shell over USB), OpenRecoveryScript
  (`/cache/recovery/openrecoveryscript`, auto-executed on boot), and the `twrp`
  CLI (`twrp install`/`wipe`/`backup`). BiscuitService writes the script and
  reboots to recovery; TWRP installs into the inactive A/B slot and reboots.
  The reference `re-cupcake.md` calls the installer mode `twrp-ab`.
- **TWRP lives in `swdl`, not a `recovery` partition.** Neither lidar nor
  cupcake has a GPT entry named `recovery` (their GPT is kb, dkb, lk_a, tee1,
  lk_b, tee2, expdb, misc, persist, boot_a, boot_b, swdl, system_a, system_b,
  cache, userdata). The unlock's `fastboot flash recovery twrp.img` targets
  the LK's `recovery` name, which maps to the 32 MB `swdl` partition — the one
  partition the LineageOS image never writes, so TWRP survives every OTA.
- Done when: `adb reboot recovery` reaches TWRP and `twrp install` of a test
  zip works into either slot.

### 3. Create the OS repo `TRusselo/echo-plus-2-lineageos`

- Recommended: **fork** jxlarrea's repo (GitHub allows a fork under a new
  name). Upstream fixes then arrive with a merge, which is how we "build from
  upstream". A weekly GitHub Action can open a PR when upstream changes.
- Our changes stay small and in their own places, so merges stay easy:
  `sources/device/amazon/lidar/`, `device/lidar/`, `patches/lidar/`,
  `CHANGELOG-lidar.md`, `docs/echo-plus-2nd-gen.md`, plus `lidar` in the
  device lists of `Makefile`, `scripts/stage-tree.sh`, `scripts/build.sh`,
  `scripts/check-image.sh`, `scripts/sign-release.sh`.
- The README is rewritten for lidar only, in the template's style.
- Local folder: `~/git/echo-plus-2-lineageos`.

### 4. Kernel from the kernel repo, not built in the tree

- The device tree uses a prebuilt kernel: a stage script downloads
  `Image.gz` and `modules.tar.gz` from a pinned kernel release (version and
  sha256 in the repo), instead of donut's `TARGET_KERNEL_SOURCE`.
- DTBs: lidar has no device-tree source; the boot image needs Amazon's DTBs
  appended. Like the template does for athena's vendor image: a script takes
  them from the user's own boot partition dump, checks a sha256 kept in the
  repo, and stops the build without them. Nothing of Amazon's is committed.
- Kernel follow-up (v0.1.1): the template's sensors HAL reads
  `in_illuminance0_input`; our TSL2540 driver exposes `in_illuminance_input`.
  Make the channel indexed in the driver.

### 5. Device tree `sources/device/amazon/lidar` (from donut)

Port donut's tree, then change what lidar has differently:

- **Partitions and fstab:** from lidar's partition table (sizes from the
  dump; A/B system and boot; data and cache).
- **Proprietary files:** Wi-Fi/BT firmware and calibration from the user's
  own Fire OS system dump, by manifest with sha256 (`extract-lidar-blobs.sh`,
  like `extract-donut-blobs.sh`). Zigbee firmware: our router GBL only, built
  from our sources.
- **Audio HAL:** donut's `audio_hw.c` adapted to the lidar card: speaker path
  with the amp switch and `MFP Gpio Mute`, line out on `h2w` with
  `Audio_DacMux_Setting` 0, capture from the 7-mic TDM card with one raw mic
  for Kiosk Satellite (`persist.lidar.mic`), 44.1 and 48 kHz.
- **Init:** load `wlan_mt76x8_sdio_prealloc`, `wlan_mt76x8_sdio`,
  `btmtksdio` after the firmware path is set; at boot set `zigbee_swclk`
  high and pulse `zigbee_reset` (what our `zbstart` does).
- **Light ring:** IS31FL3236 (36 channels) instead of donut's ring; adapt
  `biscuit-ledd` so Kiosk Satellite's animations play.
- **Light sensor:** TSL2540 via the shared sensors HAL.
- **Buttons:** Vol+, Vol-, Action, privacy (`gpio-keys`, `gpio-privacy`)
  keylayouts; privacy follows the hardware switch as on donut.
- **Bluetooth:** Android's stack on `/dev/stpbt`, as donut does with the same
  chip.
- `PRODUCT_MODEL := Echo Plus 2nd Gen (KS)`.
- Done when: `make lidar` builds, `make check DEVICE=lidar` passes, and the
  image boots and Kiosk Satellite installs on first boot.

### 6. Updates from our repo

- BiscuitService's releases URL: change the default to
  `https://api.github.com/repos/TRusselo/echo-plus-2-lineageos/releases?per_page=100`
  (best as a build property, so the change is one line and could go
  upstream). `persist.biscuit.ota.releases` still overrides it.
- Our own signing key pair: the private key outside the repo (e.g.
  `~/.config/lidar-ota/release-key.pem`), the public half in the image.
- Release tags `lidar-YYYY.MM.N`, titles `Echo Plus (2nd gen) YYYY.MM.N`,
  version from `CHANGELOG-lidar.md`, as the template does.
- Check that Kiosk Satellite and Home Assistant show the **Firmware** entity
  for a lidar (they talk to BiscuitService; confirm KS does not filter by
  known codenames).
- Done when: a device on release N shows release N+1 in HA and KS, and one
  click installs it into both slots with Kiosk Satellite's settings kept.

### 7. Build automation

- A LineageOS tree with ccache and output needs well over 100 GB and hours of
  build time, more than GitHub's hosted runners give. Options:
  - **self-hosted runner** on this PC or the Unraid server: a workflow,
    started by hand or weekly after an upstream merge, runs `make lidar`,
    `make check`, signs, and publishes the release;
  - or the template's way: build and release by hand with `make`.
- Signing on a self-hosted runner keeps the private key on our own machine.
- Done when: one command or one click produces a signed `lidar-*` release.

### 8. Docs, in the template's style

- `README.md`: lidar only; what the image does; Installing; Updating;
  Building; Credits (jxlarrea, R0rt1z2, Tripton/Söhnke Fischedick, the
  donut port); License.
- `docs/echo-plus-2nd-gen.md`, following `docs/echo-dot-3rd-gen.md`: what the
  image does, before you start, installing, after installing (Wi-Fi, Kiosk
  Satellite), updating, settings (volume, voice, privacy, line out, Zigbee
  router), device commands, what the image leaves out.
- `docs/unlocking.md` gets a **Connect the Echo** section: the text and the
  image `physical-access.png` from
  [Tripton/echo-plus-2-root](https://github.com/Tripton/echo-plus-2-root#connect-the-echo)
  (model L9D29R check; `TM4` USB D+ green, `TM5` USB D- white, `TM37` ground
  blue; solder wires or pogo pins; power from the Echo's own supply, red USB
  power wire left off; the printable programming dock link). That repo is
  Apache-2.0: keep the copyright notice, credit Tripton, and say we adapted
  the text.
- `docs/offline-updates.md` adapted to `lidar` and our repo.
- `docs/zigbee.md`: the Zigbee router, flashing and joining Z2M.

### 9. Test on hardware, then migrate the other two

- Full install from TWRP on the test unit, both slots; Wi-Fi, KS setup, voice,
  intercom, music, line out, ring, buttons, light sensor, Zigbee router in
  Z2M; one OTA from release N to N+1 through HA.
- Then the other two Plus 2s: unlock, TWRP, install (the router comes with
  the image).

## Decisions for you

1. **Unlock writes the bootloader chain.** Decided 2026-12-16: on the new
   unit. Before that: a full partition backup (none exists yet;
   only preloader, LK a/b, boot a/b, GPT and misc were saved) and a tested
   BootROM restore.
2. **Fork or fresh repo** for `echo-plus-2-lineageos` (fork recommended for
   upstream merges).
3. **Where builds run:** self-hosted runner on this PC, on Unraid, or by hand.

## Order

~~1~~ is done (unlock verified, 2026-12-20). 2 is now the critical path. 3, 4
and 8's unlock/connect docs can start now in parallel. 5 needs 2 to test on
the device, but can be written and built before. 6 and 7 after the first
image boots. 9 last.
