# Wire-free upgrade — `lidar` (half-rooted stock → unlocked → LineageOS)

For a second/third Echo Plus 2 (`lidar`) that is already set up with the
**[echo-plus-2-root](https://github.com/Tripton/echo-plus-2-root)** half-root
(persistent `binderprobe` gate, CVE-2019-2215) and reachable over adb-Wi-Fi: you
can install the full unlock **without opening the unit or soldering**, by writing
the whole unlock chain from a root shell. The primary device still needs the
wired [BootROM procedure](UNLOCK.md) once (to build and prove the generic
artifacts); after that, these artifacts are **generic to all `lidar` units** and
no per-unit rebuild is needed.

> **This is riskier than the wired path.** If anything is written wrong, or the
> unit is rebooted mid-sequence, recovery needs wires + BootROM. Read the whole
> page first. Keep a full backup. If you are not comfortable with a possible
> re-wire to recover, use the wired [UNLOCK.md](UNLOCK.md) path instead.

## The one rule that bricked a unit

The NEW Amazon preloader (`20231103…`, what these units ship with) loads `tee1`
at boot. **Koboreru in `tee1` is built to exploit the 2019 preloader, not the
NEW one** — so if the NEW preloader ever boots with a Koboreru `tee1`, it chokes
and the unit hangs at the preloader (no ring, no adb, no USB → wires only).

Therefore:

- **Write every partition in ONE root session and reboot EXACTLY ONCE.**
- **Never power-cycle or unplug between writing `tee1` and the activation
  reboot.** (This is precisely how a unit was bricked — it was unplugged to move
  it mid-sequence.)
- **Write `tee1` (Koboreru) LAST.** It is the "arming" write. Every state before
  it still boots stock Fire OS (2019 boot0 + stock `tee1` is a valid Amazon
  chain), so a crash before the `tee1` write is recoverable wire-free by simply
  finishing the sequence in the next root window.

## What you write (generic `lidar` artifacts)

| Target | Artifact | Note |
|---|---|---|
| `boot0` (`mmcblk0boot0`, 4 MiB) | 2019 Amazon preloader (`ab0869c0…`) | header sector 0 written **last** |
| `expdb` | Kaeru (reboot-recovery build, `9719c68a…`) | overlay at offset 0, tail preserved |
| `tee1` | Koboreru (`188d732d…`) | overlay at offset 0, tail preserved — **written last** |
| `misc` sector 0 | all-zero (normal boot) | **NORMAL, not fastboot** — see below |

`misc` must be **normal**, not `FASTBOOT_PLEASE`: wire-free there is no USB, and
unlocked fastboot is USB-only — arming fastboot would strand the unit. Normal
boot returns to Fire OS, where the gate re-roots so you can continue.

## Procedure

1. **Back up first.** From the root gate, read `boot0`, `tee1`, `tee2`, `expdb`,
   `misc`, `lk_a`, `lk_b` to files and copy them off-device. Read-back-verify
   everything you later write.
2. **Open a root window.** The reliable trigger is the Kiosk Satellite web UI
   **"Restart device"** button (root opens ~2 s after boot). A plain
   `adb reboot` did **not** open the window.
3. **Stage** the three artifacts + the atomic writer script + `lidar-root-client`
   to `/data/local/tmp` over adb-Wi-Fi (the unit is still on Fire OS).
4. **Run the atomic writer once**, in this order, each write read-back-verified,
   aborting with `DO NOT REBOOT` on any mismatch:
   `boot0 (2019)` → `expdb (Kaeru)` → `misc (normal)` → **`tee1 (Koboreru)` last**.
   - `boot0`: `echo 0 > /sys/block/mmcblk0boot0/force_ro`; write body sectors
     `1..8191` first, then header sector `0`; `echo 1 > …/force_ro` after.
   - eMMC quirks: this `toybox dd` rejects `conv=notrunc`; `busybox dd` lacks
     `iflag=direct`. Use plain `dd` (no `conv`) and `sync; echo 3 >
     /proc/sys/vm/drop_caches` before each read-back.
5. **Activation reboot — ONCE** (KS "Restart device" or `reboot`). **Watch the
   light ring:**
   - white count-up **1→9 (+stages)** then Fire OS returns = Kaeru engaged, unlock
     in place; the gate re-roots.
   - **stall on a number** and Fire OS never returns = Kaeru hung at that stage →
     **wires/BootROM to recover** (the number is the diagnostic).
   - no count-up, Fire OS returns normally = chain fell back to stock (unlock
     didn't engage) — investigate; unit is fine and reachable.
6. **Confirm:** `getprop ro.boot.pl_build_desc` now shows `…20190926…` (2019
   preloader) instead of `…20231103…`.

## Finishing the install (unlocked, still wire-free)

With the unit unlocked but still on Fire OS (gate root), continue without wires.
**Hardware-proven on `lidar` (den, 2026-12-24)** — but read the Wi-Fi catch below
before you start.

1. Write **TWRP 3.7.0** (`twrp-t14k-sgeo.img`) to `swdl` with a root `dd` (swdl is
   off the boot path — cannot brick). Read-back-verify (`sha256sum` the image vs
   `dd` of `swdl` for the image's sector count).
2. `adb push` the signed LineageOS release `.zip` to **`/data/local/tmp`**, not
   `/data/media/0`: a shell `adb push` to `/data/media/0` reports success but the
   file does not land there (Fire OS sdcard namespacing). `/data` is unencrypted,
   so TWRP mounts it and reads `/data/local/tmp/…` fine. Verify the on-device
   sha256.
3. Write a TWRP **OpenRecoveryScript** to `/cache/recovery/openrecoveryscript`
   (the unit has a real `/cache` partition):
   ```
   install /data/local/tmp/lineage-lidar.zip
   wipe cache
   wipe dalvik
   wipe data
   ```
4. Arm `misc` with a 512-byte BCB whose command field is `boot-recovery` (`dd` a
   buffer of `boot-recovery\0`-padded to 512 to `misc` sector 0; read it back).
   This is one-shot. Then `reboot` → Kaeru → TWRP runs the script → installs slot
   a → reboots to LineageOS. (TWRP has no Wi-Fi, so if the script does not fire it
   sits idle off-network — a power-cycle clears the one-shot `misc` and returns to
   Fire OS to retry. Nothing is written until the script runs.)
5. **Second slot** (do it from a USB wire once attached, see below — needs
   `amzn_bcbtool`, which exists only in TWRP's `/sbin`, not on LineageOS):
   `adb reboot recovery` → TWRP → `amzn_bcbtool set_active b` → `adb reboot
   recovery` again so `current-system` resolves to `p14` → `twrp install …`
   (no wipe) → `amzn_bcbtool set_active a` → `reboot`. Both slots on LineageOS
   stops Fire OS ever falling back and re-flashing peripheral firmware.

> **THE WI-FI CATCH — a wiped unit comes up with no network, and that is a wall.**
> `wipe data` clears the saved Wi-Fi, and the build bakes no network
> (`configs/wifi/wpa_supplicant.conf` is daemon-only). So the fresh LineageOS
> boots fine but **off-network**, and since recovery has no Wi-Fi either, a
> **headless unit with no USB data port is then unreachable** — you cannot get
> Wi-Fi onto it without getting data onto it first. On `lidar` this means a brief
> **USB wire is still required after a wiping install**, purely to seed Wi-Fi:
> `adb root` (the build is userdebug), then
> `cmd wifi connect-network "<SSID>" wpa2 "<psk>"` (saves + joins; persists across
> reboots). KS then self-provisions (device owner + web UI) — its first-boot
> installer waits up to an hour for the network and completes the moment Wi-Fi is
> up. **To make the install truly wire-free, bake the user's network into the
> image's `WifiConfigStore` (or inject it in the ORS after `install`)** so a wiped
> unit auto-joins; until then, budget one short wire for Wi-Fi.
>
> Also: the `binderprobe` gate exploit (CVE-2019-2215) is roughly 50/50 per boot
> and loses the race under boot load — expect to power-cycle a few times to catch
> a root window.

## If it hangs (recovery)

A preloader/Kaeru hang gives no adb/USB. Wire `TM4`=D+, `TM5`=D−, `TM37`=GND,
enter BootROM (hold **Action** while applying power → `0e8d:0003`), and either
flash `boot0`=2019 to complete the unlock (if `tee1`/`expdb` are already correct)
or restore the stock `tee1`/`expdb` from your backup. Every failure here is
BootROM-recoverable.
