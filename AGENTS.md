# AGENTS.md — Echo Plus 2nd gen (lidar): unlock / fastboot / TWRP

Context for an agent taking over the **unlock, fastboot and TWRP** work for the
Amazon Echo Plus 2nd gen with no prior conversation. Start with
[STATUS.md](STATUS.md) (current state) and [UNLOCK-PLAN.md](UNLOCK-PLAN.md) (the
unlock chain that works and how it was built).

## Scope

This repo is the **fastboot / TWRP support repo**: the persistent unlock
(Koboreru in `tee1` + Kaeru in `expdb` under a 2019 Amazon-signed preloader),
reaching and keeping unlocked fastboot, and the recovery/TWRP work on `swdl`.
It is the groundwork for a LineageOS 18.1 (Android 11) port that runs
[Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite) for Home
Assistant, built the way
[jxlarrea/lineageos-echo-kiosk-satellite](https://github.com/jxlarrea/lineageos-echo-kiosk-satellite)
builds its Echo images.

Related GitHub repos:
1. **Kernel**, done: [TRusselo/echo-plus-2-lineageos-kernel](https://github.com/TRusselo/echo-plus-2-lineageos-kernel),
   released at `v0.1.0`. Builds the kernel in CI and publishes it.
2. **OS** (`echo-plus-2-lineageos`, **not yet created**): the LineageOS build,
   which will **download** the built kernel from the kernel repo's releases.
   The OS tree does not exist yet; it will most likely be a fork of jxlarrea's
   repo.

The unlock/fastboot/TWRP docs here: [STATUS.md](STATUS.md),
[UNLOCK-PLAN.md](UNLOCK-PLAN.md), [RECOVERY-FINDINGS.md](RECOVERY-FINDINGS.md),
[TEE1-AUDIT.md](TEE1-AUDIT.md), [DONUT-ROUTE.md](DONUT-ROUTE.md),
[DAVIDWATTERS-UNLOCK-ANALYSIS.md](DAVIDWATTERS-UNLOCK-ANALYSIS.md).

## The device

- Amazon Echo Plus (2nd gen), **model L9D29R**, codename **`lidar`**.
- SoC MediaTek **MT8167B**, arm64, 4x Cortex-A35. Kernel Linux **4.4.22**.
- Wi-Fi/Bluetooth: MediaTek **MT7668** over SDIO (kernel modules + Amazon
  firmware). Bluetooth reaches Android through `/dev/stpbt`.
- Zigbee: **EFR32** (Silicon Labs, Series 1) on UART `ttyMT2`, reset/clock as
  rfkill lines. We flashed it with our own standalone Zigbee **router**
  firmware; it joins Zigbee2MQTT. See the Zigbee memory note below.
- Audio: TLV320AIC3204 codec + amp (speaker and 3.5 mm line out), 4x
  TLV320AIC3101 for 7 microphones (TDM). Light ring IS31FL3236 (36 ch). Light
  sensor ams **TSL2540**. Buttons: Vol+, Vol−, Action, mute (hardware privacy
  switch).
- The closest device in the template is the **Echo Dot 3rd gen (`donut`)**:
  same SoC, same MT7668, same kernel source. lidar is donut plus 3 more mics,
  the Zigbee radio, line out, a different ring and light sensor.

Nearly everything about lidar hardware verified so far is in the kernel test
harness README and the Zigbee memory note (paths below).

## USB access to the Echo

The Echo has **no external USB data port**. Access is through wires soldered
(or pogo-pinned) to test pads inside the case: `TM4` = USB D+, `TM5` = USB D−,
`TM37` = ground. Power the Echo from its own supply; leave the USB +5V wire
disconnected. (This is the same wiring Tripton documents in
[echo-plus-2-root](https://github.com/Tripton/echo-plus-2-root#connect-the-echo);
its image is `physical-access.png` in that repo, Apache-2.0, reuse with credit.)

The link on this workstation is several USB hubs deep and **slow and flaky**:
about 0.6 MB/s over the BootROM DA, and it can drop after a PC reboot. The Echo
shows up as USB id **`0e8d:0003`** (`lsusb | grep 0e8d`) when in BootROM/DA.

## Boot modes

The Echo is **A/B** (slots `boot_a`/`boot_b`, `system_a`/`system_b`). Amazon's
LK (little kernel, the bootloader) verifies the boot image signature
(`amzn_image_verify`) on a normal cold boot, so only Amazon-signed kernels boot
on their own. **Persistent unlock is now done** (2026-12-20): a self-built
TEE-stage exploit chain — Koboreru in `tee1` + Kaeru in `expdb` under a 2019
Amazon-signed preloader — makes a cold boot reach unlocked fastboot (rainbow).
See [STATUS.md](STATUS.md) and [UNLOCK-PLAN.md](UNLOCK-PLAN.md). The next
critical-path step is TWRP on `swdl` (see [RECOVERY-FINDINGS.md](RECOVERY-FINDINGS.md)).

How a kernel is tested today, all from the `echo-plus-2-root` worktree (paths
below), never touching the active slot:

1. **BootROM** — the MediaTek boot ROM, entered over USB. Hold the **Action**
   button (the one marked with a dot) while connecting power; release once
   detection starts. MTKClient's Kamakiri2 path loads a Download Agent (DA)
   into RAM. On Linux use `kamakiri2` (the older `kamakiri` request fails under
   usbfs). Everything checks the unit's identity (ME_ID hash, GPT, preloader)
   before any eMMC access.
2. **Write a test kernel** — `write_test_boot.py` writes a test boot image to
   the **inactive** slot only, backing up the original first and reading back
   twice. One eMMC write.
3. **Boot it once** — `run_test_boot.py` re-enters BootROM and installs a
   patched LK bridge (`lk_bridge_other_slot.S`) in DRAM only: it swaps LK's
   `{"boot_a","boot_b"}` name table so LK loads the *other* slot's boot
   partition, and takes the verified branch past `amzn_image_verify`. A normal
   power cycle boots the stock slot again — the patch is never written to eMMC.
4. The test kernel carries a **built-in test ramdisk** (the boot image's own
   ramdisk is ignored on a normal A/B boot). It gives:
   - `adb` as a **uid 2000** shell (adbd always drops privileges on a user
     build), device shows as a `recovery` device;
   - a **root shell** over TCP: init runs toybox `nc` serving `sh` as root on
     `127.0.0.1:4444`. Reach it with `adb forward tcp:14444 tcp:4444`, then
     `python3 local/tools/rsh.py '<command>'` (a tiny client in the worktree).
   - Root-shell background jobs must be detached as
     `( setsid CMD </dev/null >LOG 2>&1 & )` — a plain `setsid CMD &` once
     looped output to 500 MB and hung the shell.
   - Light-ring boot markers: white LEDs count up (3/6/9/10/12) as the kernel
     reaches each init stage, so you can read boot progress with no screen.

## Repository / filesystem map

Nothing below except this repo and the kernel repo is on GitHub. These are
local working trees on this workstation.

| Path | What it is |
| --- | --- |
| `~/git/echo-plus-2-lineageos/` | **This repo** — unlock / fastboot / TWRP docs. Pushed to GitHub as `echo-plus-2-fastboot-twrp` (the local dir keeps the older name). |
| `~/git/echo-plus-2-lineageos-kernel/` | **Kernel repo**, local clone. `build.sh` fetches GCC 4.9 and builds; `main` branch; released `v0.1.0`. |
| `/mnt/nvme1/git2/work/lidar-kernel/kernel/` | Older kernel work tree (branch `lidar`); the kernel repo was cloned from it. Has `out-lidar-t13/` etc. build dirs and `gcc49/` toolchain. |
| `/mnt/nvme1/git2/work/eplus2-newunit/` | **`echo-plus-2-root` worktree**, branch `lidar-kernel-boot`. The BootROM test harness. See its `src/kernel-test/README.md`. |
| `~/git/echo-plus-2-root/` | Main checkout of the root repo (Tripton's, fork `TRusselo`). Holds `local/tools/` (mtkclient, llvm-23.1.3). |

Key files in the `echo-plus-2-root` worktree (`/mnt/nvme1/git2/work/eplus2-newunit`):

- `src/kernel-test/README.md` — **read this**: how the test boot works, the
  kernel config, and every hardware result so far.
- `src/kernel-test/` — `mkboot.py` (pack a test boot image), `write_test_boot.py`,
  `run_test_boot.py`, `dump_full.py` (read-only full eMMC backup), the BT tools
  (`btbridge.c`, `btpair.c`, `hcitest.c`), `logsink.c`, `wpactl.c`, and unit
  tests (`test_*.py`, `test_*.c`; run `python3 -m unittest discover src/kernel-test`).
- `src/bootstrap/capture.py` — the checked BootROM→DA2 path, shared by the
  capture, write and dump tools. `local_inputs()` points at mtkclient; identity
  pins are constants here.
- `local/device/` — this unit's saved bootloader-chain partitions
  (`preloader-from-sram.bin`, `lk_a/b.bin`, `boot_a-live.bin`,
  `boot_b-before-test.bin`, GPT windows, `misc-window.bin`, `hwparam.json`).
  **git-ignored.** Contains the ME_ID — keep it out of commits and the repos.
- `local/kbuild/` — built test images and modules (`boot-test14.img` = the
  current good kernel, test 14).
- `local/full-dump/` — the full read-only eMMC backup (see below).
- `local/tools/rsh.py` — root-shell client; `local/tools/{mtkclient,llvm-23.1.3}`
  symlink into `~/git/echo-plus-2-root/local/tools/`.
- `local/zigbee-fw/` — our router GBLs and Amazon's stock RCP firmware.

Toolchains: Android GCC 4.9 (`aarch64-linux-android-4.9`) for the kernel;
LLVM 23.1.3 at `~/git/echo-plus-2-root/local/tools/llvm-23.1.3/bin` (use
absolute paths) for the LK bridge; MTKClient pinned at a fixed commit in
`~/git/echo-plus-2-root/local/tools/mtkclient` (run with its `.venv/bin/python`).

## Backups

- **Full read-only eMMC backup of this unit** (2026-12-16):
  `/mnt/unraid/Backups/devices/echo-plus-2/new-unit-2026-12-15/full-dump-2026-12-16/`.
  Every partition except userdata, plus GPT areas and eMMC boot1/boot2
  (preloader). `SHA256SUMS` verified there. `boot_b` in it holds test kernel 14
  (original stock `boot_b` is `../boot_b-before-test.bin`). Made with
  `src/kernel-test/dump_full.py`.
- `/mnt/unraid/Backups/devices/echo-plus-2/` also has `WG` and `VK` — the two
  **other** Plus 2 units, not this one.
- There is a copy of the bootloader-chain partials at `new-unit-2026-12-15/`
  (parent of the full dump), identical to the worktree's `local/device/`.

## Current state (2026-12-16)

- **Kernel: done and released** (`v0.1.0`). On a BootROM test boot, verified
  working on real hardware: speaker (48 and 44.1 kHz), line out, 7 mics,
  buttons, Wi-Fi (connects WPA2), Bluetooth (`/dev/stpbt`, HCI answers), Zigbee
  router (joins Z2M), TSL2540 light sensor.
- Known kernel follow-up for `v0.1.1`: the template's sensor HAL reads
  `in_illuminance0_input`; our TSL2540 driver names it `in_illuminance_input`
  (make the channel indexed).
- **Persistent unlock: DONE and hardware-verified (2026-12-20).** On this (new)
  unit, after the full backup above, a self-built Koboreru(`tee1`) + Kaeru
  (`expdb`) + 2019-preloader(`boot0`) chain was flashed over BootROM
  (read-back verified) and cold-boots to unlocked fastboot (rainbow,
  `kaeru-version 2.0.0`, `product LIDAR`). Stock `boot0`/`tee1`/`expdb` are
  preserved in the backup; the BootROM restore path is verified. Details in
  [STATUS.md](STATUS.md) / [UNLOCK-PLAN.md](UNLOCK-PLAN.md).
- **OS: not started.** No tree, no device port yet. TWRP on `swdl` is the next
  step now that fastboot is reachable — see [RECOVERY-FINDINGS.md](RECOVERY-FINDINGS.md)
  for the recovery hand-off boot-loop still to resolve. The LineageOS OS build
  will live in the separate `echo-plus-2-lineageos` GitHub repo (not yet created).

## Rules and cautions (carry these forward)

- **Never** write `boot_a`, LK, or the preloader on the units during testing;
  only the inactive slot's boot partition, with the backup-protection the tools
  enforce. (The unlock — now done — was the deliberate exception; any re-flash
  of `boot0`/`tee1`/`expdb` needs the user's go-ahead for each write.)
- Mount the stock system **read-only** (`ro,noload`) from a test kernel; write
  nothing else to eMMC.
- Avoid letting stock Fire OS boot: it reflashes the Zigbee RCP, undoing our
  router firmware.
- **Private data stays out of the GitHub repos and their history:** the
  ME_ID, serials, LAN IPs, `/proc/cmdline`. Do not commit Amazon firmware,
  stock ramdisks or DTBs. Wi-Fi credentials live in `~/Desktop/wifi.txt`
  (line 1 SSID, line 2 password) — never print the password; delete any device
  copy after use.
- Commits use the no-reply identity:
  `git -c user.name="Tristyn Russelo" -c user.email=1154815+TRusselo@users.noreply.github.com`,
  with the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Ask before pushing, posting or publishing (including tagging a release — a
  tag on the kernel repo publishes a GitHub release).
- Use TDD for the harness/build tooling (the `src/kernel-test` tests are the
  model).

## Memory notes (on this workstation, outside the repo)

`~/.claude/projects/-home-user-git-echo-plus-2-lineageos/memory/`:
- `echo-plus2-repo-layout.md` — the two-repo decision.
- `echo-plus2-os-plan.md` — this project's plan and findings.
- `echo-plus2-zigbee-router-plan.md` — the Zigbee radio: part, bootloader,
  router firmware, how to reflash, and the hardware bring-up log.
- `echo-plus2-volume-buttons.md` — volume-key behaviour on Fire OS / KS.

`~/.claude/projects/-home-user-git-echo-plus-2-lineageos-kernel/memory/`:
- `echo-plus2-kernel-repo.md` — how the kernel repo builds and releases.
