# Prebuilt TWRP + verify-skip Kaeru — `lidar` (Echo Plus 2nd gen)

The two hardware-verified images needed to go from unlocked rainbow fastboot to
**TWRP 3.7.0 booting on `swdl`** and **unsigned kernels booting through the
chain** on `lidar` (L9D29R).

**Download — attached to the [`lidar-twrp-3.7.0`](https://github.com/TRusselo/echo-plus-2-fastboot-twrp/releases/tag/lidar-twrp-3.7.0) release** (kept out of the git tree to avoid bloating history):

| File | Size | SHA-256 |
| --- | --- | --- |
| [`twrp-lidar.img`](https://github.com/TRusselo/echo-plus-2-fastboot-twrp/releases/download/lidar-twrp-3.7.0/twrp-lidar.img) | 25,167,872 | `0f302c1649c27e446b708fbfdab0227a0041be6ebfdebc5882e54a1dba1f5164` |
| [`lidar-kaeru-vskip-rebootfix.bin`](https://github.com/TRusselo/echo-plus-2-fastboot-twrp/releases/download/lidar-twrp-3.7.0/lidar-kaeru-vskip-rebootfix.bin) | 236,792 | `9719c68a5659c9e1476d242ba9e24711630d931e04a16c8631ac98ce57e0b1b9` |

Verify after download: `sha256sum twrp-lidar.img lidar-kaeru-vskip-rebootfix.bin`.

Both are **built from open source** (no Amazon firmware redistributed here): TWRP
3.7.0 + our LineageOS kernel, and R0rt1z2's AGPL Kaeru + the `lidar` board port.
The full recipe for each is public in [`../../docs/TWRP.md`](../../docs/TWRP.md)
and the source series in [`../kaeru-lidar-port/`](../kaeru-lidar-port/) — these
binaries are a convenience, not a new disclosure.

> **The prebuilt Kaeru is a convenience; the per-unit from-source build is the
> safe path.** A Kaeru image *is the LK that runs from `expdb`* — it is this
> reference unit's own `lk_a` with the four patches baked in. The patch addresses
> are reverse-engineered from a **2019-preloader cupcake `lk_a`** (`ab0869c0…`);
> on a different revision (2023-06 `254c9372`, 2023-11 `d5c5192e`) they land on the
> wrong instructions entirely.
>
> Even **between two same-revision 2019 `ab0869c0` units**, the LK body differs:
> a builder in [issue #2](https://github.com/TRusselo/echo-plus-2-fastboot-twrp/issues/2)
> diffed this binary against their own `lk_a` and found the four patch sites matched
> exactly but there were **3 extra 2-byte deltas in the LK header** (vaddr
> `0x41E00078`, `0x128`, `0x12C`) — genuine unit-to-unit `lk_a` differences, not
> patch bytes. Flashing this image to their `expdb` would therefore run *this*
> unit's LK on *their* hardware. The safe path is to **rebuild the vskip Kaeru from
> your own rainbow-proven `lk_a`** + the same four patches (source:
> `../kaeru-lidar-port/`; offsets: `docs/TWRP.md` §1–§4). Use the prebuilt only to
> smoke-test, and keep a stock-verify rollback ready.

## `lidar-kaeru-vskip-rebootfix.bin` — the `expdb` Kaeru

This is the **proven verify-skip build** (what you actually want — see the note on
`vfix` below). It is the board-port Kaeru with the four documented LK binary
patches applied ([`docs/TWRP.md`](../../docs/TWRP.md) §1–§4):

1. **Lock-gate removal** (`0x0e020`) — `fastboot flash` works on locked hw.
2. **Verify-skip, normal boot** (`0x106b8`) — unsigned kernels pass verify.
3. **Verify-skip, recovery boot** (`0x11f0`) — recovery call site too.
4. **`fastboot reboot recovery` fix** — Kaeru writes the `boot-recovery` BCB to
   `misc` itself (source: patch `0002` in `../kaeru-lidar-port/kaeru/`), so
   `fastboot reboot recovery` → TWRP in one command, self-cleaning (one-shot).

Flash to `expdb`, region-only, read-back verified, with
[`../../tools/flash_expdb_kaeru.py`](../../tools/flash_expdb_kaeru.py).
**Rollback is always: reflash the proven stock-verify Kaeru `lidar-kaeru.bin`
(`9f2b9148…`)** the same way, or restore `expdb` over BootROM. `expdb` is not in
the normal boot path the way `boot0`/`tee1` are, but treat every write as
deliberate + reversible: back up first, read-back-verify.

> ⚠️ **Not `lidar-kaeru-vfix.bin`.** The early `vfix` iteration (`ec4c6495…`) had a
> slot/recovery-handling bug and should not be left in `expdb`. The binary here
> (`9719c68a…`) supersedes it and is the one hardware-verified for cold-boot
> unsigned kernel + `fastboot reboot recovery → TWRP`.

## `twrp-lidar.img` — TWRP 3.7.0 for `swdl`

Our LineageOS/test kernel + cupcake's TWRP 3.7.0 ramdisk, repacked with the
ramdisk relocated to `0x43478000` (below the kernel's reserved
ramoops/ram_console at `0x444xxxxx`; the default `0x44000000` put the ~14 MB
ramdisk on top of it and TWRP reset at ~11 s). Exact `mkbootimg` invocation is in
[`docs/TWRP.md`](../../docs/TWRP.md) §3.

`swdl` is lidar's recovery partition and is **not** in the normal boot path, so
writing it **cannot brick the unit**. Two ways on:

- `fastboot flash recovery twrp-lidar.img` (the lock-gate removal above makes this
  write to `swdl` with `OKAY`), or
- [`../../tools/flash_swdl_twrp.py`](../../tools/flash_swdl_twrp.py).

Result: TWRP 3.7.0_9-0, root adb (uid 0), headless-aware, all `lidar` partitions
mountable, `twrp` CLI. (It self-reports `product cupcake` from the borrowed
ramdisk — cosmetic.) To repack against your own kernel instead, grab the cupcake
TWRP 3.7.0 ramdisk and use the `mkbootimg` line in `docs/TWRP.md` §3.

## Credit

R0rt1z2 ([github.com/R0rt1z2](https://github.com/R0rt1z2)) — Kaeru,
amonet-koboreru, kamakiri. bengris32
([github.com/bengris32](https://github.com/bengris32)) — MT8516 board code.
TWRP by TeamWin. LineageOS kernel per the device tree.
