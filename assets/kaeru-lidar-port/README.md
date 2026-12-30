# Kaeru + Koboreru `lidar` board/device port

The exact source that produced the **proven** unlock binaries for the Echo Plus
2nd gen (`lidar`, L9D29R) — the ones that cold-boot to the white 1…9 LED markers
and the rainbow fastboot sweep on real hardware:

| Component | Binary | Size | SHA-256 |
| --- | --- | --- | --- |
| Kaeru (`expdb`) | `lidar-kaeru.bin` | 237,112 | `9f2b9148e732873a03d679de3d0e77bc9849ffd6619b8f93d63bc976a81af79a` |
| Koboreru (`tee1`) | `tee-payload-lidar.img` | 1,115,664 | `188d732d17f576558e0b57dac355df1f7b1d58d53838920db737dad72875fc08` |

These are shipped as **`git format-patch` series on top of upstream**, not loose
files, because each port also wires up `Makefile` / `Kconfig` / `board_ops.h` /
`main.c` — copying only the obvious `*.c`/`*.h`/`defconfig` would leave you
reconstructing that glue again. Applying the series on the named upstream base
reproduces the proven tree **byte-for-byte** (verified with `git am`).

Nothing here is Amazon firmware. The code is R0rt1z2's Kaeru / amonet-koboreru
(AGPL-3.0-or-later) plus a device port; the LK addresses are offsets reverse-
engineered from this unit's own `lk_a`, not Amazon binaries. Credit:
[R0rt1z2](https://github.com/R0rt1z2) (Kaeru, amonet-koboreru, kamakiri) and
[bengris32](https://github.com/bengris32) (co-author of the MT8516 board code).

## Kaeru (`expdb`)

- **Upstream:** `https://github.com/R0rt1z2/kaeru.git`
- **Base commit:** `14af1c2` — *"kaeru: Commonize MT8696 and add kara"* (this is
  on upstream `main`; the `g14af1c2` in `fastboot getvar kaeru-version →
  2.0.0-g14af1c2-dirty` is exactly this commit, with the board port as a dirty
  working tree at build time — **no private fork**).

```bash
git clone https://github.com/R0rt1z2/kaeru.git
cd kaeru
git checkout 14af1c2
git am /path/to/kaeru/*.patch
./build.sh lidar /path/to/your/lk_a.bin   # patches Kaeru onto YOUR stock LK
```

`build.sh <codename> <bootloader>` patches Kaeru onto the stock LK you pass, so
the second argument must be **your own unit's `lk_a` dump** — this is why the
address set has to match your LK (see the caveat below). Output: `lidar-kaeru.bin`.

`0001` is the board port (addresses, LED-ring console, volume keys). `0002` is a
later `fastboot reboot recovery → misc BCB` change that touches only
`board-mt8516-common.c`; it does **not** alter any stage-1 address, so it is
irrelevant to a no-LED/USBDL hand-off problem — you can drop it if you only want
the address set that first reached fastboot.

## Koboreru (`tee1`)

- **Upstream:** `https://github.com/R0rt1z2/amonet-koboreru.git`
- **Base commit:** `d51af73` (upstream `main`).

```bash
git clone https://github.com/R0rt1z2/amonet-koboreru.git
cd amonet-koboreru
git checkout d51af73
git am /path/to/amonet-koboreru/*.patch
./build.sh lidar             # make clean + make + create_tee_image.py
```

**`create_tee_image.py` / `--preloader`:** `build.sh` passes `--preloader` **only
for `mt8173` donors**. `lidar` is `mt8516`, so it is **not** passed. The exact
call is:

```bash
python3 create_tee_image.py tees/tee_lidar.img build/lidar/payload.bin \
        tee-payload-lidar.img -d lidar
```

(`tee_lidar.img` is a donor TEE from this unit's own `tee1`/`tee2` dump — supply
your own.) `LK_PART_NAME "expdb"` lives in `include/devices/lidar.h` (patch
`0002`); the cupcake preloader addresses are in `0003`.

### Donor caveat: some `tee1` dumps GFH-name the TEE sub-image `lk`, not `tee`

Reported by [kb0106xbox1-rgb](https://github.com/kb0106xbox1-rgb) on a 2019-preloader
unit (issue #2): `create_tee_image.py` can abort with
`ValueError: Donor TEE image must contain both 'ATF' and 'TEE' partitions` even
with a correct donor from the unit's own `tee1`. The donor is valid — it just
labels its two GFH sub-images `atf` + **`lk`** rather than `atf` + `tee`, so
`find_partition(img, "tee")` returns `None`. The GFH name is only a build-time
lookup key; it does not change what the preloader loads, so either fix is safe:

- **Patch the lookup** (run upstream otherwise unmodified):
  `tee = find_partition(img, "tee") or find_partition(img, "lk")`.
- **Or rename the donor's GFH name field** to `tee\0` (locate the second GFH's
  name field — magic `88 16 88 58` — in *your own* donor; do **not** hardcode an
  offset, it is unit-specific).

Sanity check after either fix (unchanged crafted-TEE size, minimal sector delta
overlaid on stock `tee1`):

```python
import create_tee_image as c
img = c.MtkImage("tees/tee_lidar.img")
print(c.find_partition(img, "atf") is not None, c.find_partition(img, "tee") is not None)
```

(The `atf` sub-image size can vary by a sector between units — genuine per-unit ATF
variance; `create_tee_image` passes ATF through unchanged, so that is not a build
problem.)

## ⚠️ Addresses are revision-specific — verify against *your* `lk_a`

Every `0x41Exxxxx` in `mt8516-lidar.h` **and** `lidar_defconfig`, and every
`0x00xxxxxx` in the koboreru `lidar.h`/`lidar.c`, was derived by disassembling
**this unit's** `lk_a`. `lidar` shipped at least three preloader/LK revisions
(2019 `ab0869c0`, 2023-06 `254c9372`, 2023-11 `d5c5192e`). A borrowed
Kaeru is not portable across revisions — a parallel lidar port (davidwatters',
`g8d24a1a`) is uniformly offset from this one by **+12 bytes** in several LK
regions and produced **no lights** on this unit. If your 2019 preloader hash and
your verified prologues match, you are very likely on the same cupcake LK and
these will work — but confirm the whole set, not a sample.

## Diagnosing cold-boot → USBDL (`0e8d:2000`), no LEDs

1. **"No LEDs" is not proof Kaeru failed to load.** The LED console itself runs
   through `ISSI_INIT/WRITE/SET_STATE`, GPIO and thread addresses. If any of
   those is wrong (e.g. carried from `mt8516-cupcake.h`), Kaeru can be running
   and still show nothing.
2. **`device_early_init()` is the prime suspect.** It runs
   `FORCE_RETURN(ISSI_SET_STATE_FUNC_ADDR, 0)` very early. A wrong
   `ISSI_SET_STATE_FUNC_ADDR` patches the *wrong* instruction and can crash LK
   outright → straight to USBDL with no lights.
3. **Diff `lidar_defconfig`, not just the header.** The ~20 `CONFIG_*_ADDRESS`
   hook points there (`PLATFORM_INIT`, `APP_ADDRESS`, `INIT_STORAGE_*`,
   `THREAD_CREATE/RESUME`, `FASTBOOT_*`) are *in addition to* the ~20 in
   `mt8516-lidar.h`, and are exactly the ones easy to miss when porting. A wrong
   hook address installs Kaeru at the wrong place and crashes stage-1 before
   marker 1 ever fires. This is the single most likely cause of your symptom.
4. **Then diff the koboreru side** (`0001`/`0003`): `PART_GET`/`PART_LOAD`/
   `BLDR_CMD_HANDLER`/`MTEE_VERIFY_DECRYPT` in `lidar.h` and the four patch
   targets in `lidar.c` (`0x218578`, `0x217B94`, `0x20192C`, `0x20DF88`).
